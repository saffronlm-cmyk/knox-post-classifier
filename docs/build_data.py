"""
build_data.py - writes data.js, the numbers behind every chart in index.html.

Every figure is computed here from the raw files, so a chart can always be
traced back to rows. Figures from outside sources are typed in below, each
with its source, because they come from published tables, not our files.

Run from this folder:  python3 build_data.py
"""
import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLKIT = os.path.join(HERE, "..", "toolkit")  # the data files themselves are not in this repository

posts = pd.read_csv(os.path.join(TOOLKIT, "posts_clean.csv"), low_memory=False)
posts["created_at"] = pd.to_datetime(posts["created_at"], format="ISO8601")
own = posts[~posts["is_repost"]]  # his own posts; reposts are out of engagement

# 1. Median likes per month, per platform. Months with under 20 posts are left out (2009 to mid 2011, early 2022).
month = own.assign(ym=own["created_at"].dt.strftime("%Y-%m"))
monthly = month.groupby(["platform", "ym"])["likes"].agg(n="size", median="median").reset_index()
monthly = monthly[monthly["n"] >= 20]

# 1a. Median likes per own post, per platform and year (for the hero tiles and the line chart's explainer).
yearly = own.groupby(["platform", own["created_at"].dt.year])["likes"].agg(n="size", median="median").reset_index()
yearly = yearly.rename(columns={"created_at": "year"})

# 2. Quote tweets of fans ('"@fan: words') as a share of his own tweets, per year.
tw = own[own["platform"] == "twitter"]
fan = tw.groupby(tw["created_at"].dt.year)["is_quote"].agg(own="size", fan="sum").reset_index()
fan = fan[(fan["created_at"] >= 2011) & (fan["created_at"] <= 2020)]
fan["share"] = (fan["fan"] / fan["own"] * 100).round(1)

# 3. Trump against Congress, Jan 2019 to May 2020 (the window of Pew's file).
window = tw[(tw["created_at"] >= "2019-01-01") & (tw["created_at"] < "2020-06-01")]
pew = pd.read_csv(os.path.join(TOOLKIT, "appendix csvs", "Social media statistics for members of the 116th Congress.csv"))
pew_tw = pew[(pew["Platform"] == "twitter") & pew["Party"].isin(["D", "R"])]  # (D)/(R) are independents, left out
pew_tw = pew_tw.assign(per1k=pew_tw["Average Post Favorites/Reactions"] / pew_tw["Max Total Followers"] * 1000)
aoc = pew[(pew["Platform"] == "twitter") & (pew["Bioguide ID"] == "O000172")].iloc[0]
trump_mean = window["likes"].mean()
TRUMP_FOLLOWERS_LOW, TRUMP_FOLLOWERS_HIGH = 57.3e6, 88.7e6  # Fox Business, early 2019; CNBC, 8 Jan 2021
compare = {
    "trump_tweets": int(len(window)),
    "trump_mean_likes": round(trump_mean),
    "median_rep": float(pew_tw[pew_tw["Party"] == "R"]["Average Post Favorites/Reactions"].median()),
    "median_dem": float(pew_tw[pew_tw["Party"] == "D"]["Average Post Favorites/Reactions"].median()),
    "aoc_mean_likes": int(aoc["Average Post Favorites/Reactions"]),
    "aoc_followers": int(aoc["Max Total Followers"]),
    "per1k": {
        "aoc": round(aoc["Average Post Favorites/Reactions"] / aoc["Max Total Followers"] * 1000, 2),
        "median_rep": round(pew_tw[pew_tw["Party"] == "R"]["per1k"].median(), 2),
        "median_dem": round(pew_tw[pew_tw["Party"] == "D"]["per1k"].median(), 2),
        "trump_low": round(trump_mean / TRUMP_FOLLOWERS_HIGH * 1000, 2),
        "trump_high": round(trump_mean / TRUMP_FOLLOWERS_LOW * 1000, 2),
    },
}

# 3b. Senior leaders of the 116th Congress, by Bioguide ID (matched to names through the
# unitedstates/congress-legislators lists, 26 Nov). Likes per tweet only: Pew says follower counts
# for individual accounts "may be approximate" (methodology), and McConnell's (130,756) and
# McCarthy's (69,350) are far below their known audiences, so no per-follower figure for leaders.
LEADERS = [
    ("P000197", "Pelosi", "Speaker of the House", "D"),
    ("S000148", "Schumer", "Senate Democratic leader", "D"),
    ("M001165", "McCarthy", "House Republican leader", "R"),
    ("M000355", "McConnell", "Senate Majority Leader", "R"),
]
pew_tw = pew_tw.assign(rank=pew_tw["Average Post Favorites/Reactions"].rank(ascending=False, method="min").astype(int))
leaders = []
for bid, name, role, party in LEADERS:
    row = pew_tw[pew_tw["Bioguide ID"] == bid]
    assert len(row) == 1 and row.iloc[0]["Party"] == party, f"{name}: expected one {party} Twitter row for {bid}"
    r = row.iloc[0]
    leaders.append({"name": name, "role": role, "party": party, "likes": int(r["Average Post Favorites/Reactions"]),
                    "rank": int(r["rank"]), "tweets": int(r["Total Posts"]),
                    "trump_multiple": round(trump_mean / r["Average Post Favorites/Reactions"], 1)})
compare["leaders"] = leaders
compare["members"] = int(len(pew_tw))
compare["aoc_rank"] = int(pew_tw.loc[pew_tw["Bioguide ID"] == "O000172", "rank"].iloc[0])
# Known values, checked against the raw Pew rows on 26 Nov: a change in the file stops the build.
assert [l["likes"] for l in leaders] == [13579, 7921, 2965, 165], leaders
assert [l["rank"] for l in leaders] == [7, 16, 36, 205] and compare["aoc_rank"] == 1 and compare["members"] == 535

# 3c. Who reads Truth Social: Pew, "Demographic profiles of regular social media news consumers"
# (survey of US adults, 18 to 24 Aug 2025), % of each site's regular news consumers. Typed in from
# the published table; each figure checked against the page on 26 Nov.
truth_audience = {
    "rep_by_platform": [["Truth Social", 87], ["X", 56], ["Facebook", 50], ["YouTube", 46], ["Instagram", 39]],
    "truth_profile": {"white": 66, "hs_or_less": 54, "age_50_plus": 41 + 25, "men": 57},
    "survey": "18 to 24 Aug 2025",
    # Ages 18 to 29 as a share of each site's regular news consumers (same table).
    "young_share": [["TikTok", 42], ["Instagram", 39], ["Truth Social", 15]],
}

# 3d. Cleaning counts for the "what is in, what is out" card, read from clean.py's own log (not typed in).
import re
log_txt = open(os.path.join(TOOLKIT, "clean_log.txt")).read()
def from_log(pattern):
    m = re.search(pattern, log_txt)
    assert m, f"clean_log.txt has no line matching {pattern}"
    return int(m.group(1).replace(",", ""))
clean_counts = {
    "twitter_rows": from_log(r"Twitter: ([\d,]+) rows loaded"),
    "truth_rows": from_log(r"Truth Social: ([\d,]+) rows loaded"),
    "own_with_words": from_log(r"own posts ([\d,]+)"),
    "reposts": from_log(r"reposts ([\d,]+)\)"),
    "retweets": from_log(r"Twitter: ([\d,]+) retweets \(kept"),
    "retruths": from_log(r"Truth Social: ([\d,]+) reposts found"),
    "no_text": from_log(r"([\d,]+) posts with no text"),
    "link_only": from_log(r"Link-only posts \(no theme tag\): ([\d,]+)"),
    "quote_posts": from_log(r"([\d,]+) quote posts found"),
}
assert clean_counts["retweets"] + clean_counts["retruths"] == clean_counts["reposts"], clean_counts
assert clean_counts["own_with_words"] == 60435 and clean_counts["twitter_rows"] == 56571 and clean_counts["truth_rows"] == 32754

# 4. AP VoteCast 2024: share calling each issue "the single most important factor" in their vote.
# From the data file behind AP's VoteCast explorer (final results, 8 Jan 2025).
votecast = {
    "issues": ["Inflation", "Border", "Democracy", "Free speech", "Abortion", "His legal cases"],
    "rows": [
        {"group": "All Trump voters", "trump": None, "n": 52766, "values": [53, 47, 37, 33, 15, 8]},
        {"group": "White, no degree", "trump": 65, "n": 45675, "values": [46, 36, 47, 33, 23, 14]},
        {"group": "65 and over", "trump": 51, "n": 34554, "values": [39, 37, 58, 33, 25, 18]},
        {"group": "Rural", "trump": 63, "n": 42908, "values": [45, 34, 47, 33, 24, 15]},
        {"group": "Men 18 to 44", "trump": 53, "n": 20131, "values": [38, 24, 44, 31, 21, 15]},
        {"group": "Latino", "trump": 43, "n": 11701, "values": [47, 30, 51, 39, 33, 23]},
        {"group": "Suburban", "trump": 47, "n": 50625, "values": [37, 26, 49, 28, 24, 15]},
    ],
}

# 5. Where US adults are on social media in 2026 (Pew social media fact sheet, 2026).
platforms_2026 = [["YouTube", 84], ["Facebook", 70], ["Instagram", 51], ["TikTok", 37], ["X", 18], ["Truth Social", 4]]

# 6. Tag results. Every tag number comes from figures.json, written by analyse.py after its checks;
# nothing here recomputes or types in a tag figure.
figures = json.load(open(os.path.join(TOOLKIT, "figures.json")))
assert all(k.split("|")[0] in {"score", "group", "group_noendorse", "group_count", "group_count_noendorse", "suburb_mentions"}
           for k in figures), "unexpected figure key"

# 7. Example posts (typical posts nearest the median of the best and worst groups), from analyse.py step 2.
ex = pd.read_csv(os.path.join(TOOLKIT, "step2_examples.csv"))
examples = [{"period": r.period, "kind": r.kind, "group": "" if pd.isna(r.group) else r.group, "date": r.date,
             "likes": int(r.likes), "score": round(float(r.eng_score), 2), "theme": r.theme, "register": r.register,
             "text": str(r.text)} for r in ex.itertuples()]

# 8. Post explorer: every tagged own post in the analysis (Twitter from 16 Jun 2015, as in the analysis),
# written to posts.js, loaded after the page so the charts are not held up.
at = pd.read_csv(os.path.join(TOOLKIT, "analysis_table.csv"), low_memory=False)
at = at[(at["platform"] == "truth_social") | (at["created_at"] >= "2015-06-16")]
at = at[at["eng_score"].notna()]
explorer = [[0 if r.platform == "twitter" else 1, r.created_at[:10], int(r.likes), round(float(r.eng_score), 2),
             r.theme, r.register, r.call_to_action, (lambda t: t if len(t) <= 420 else t[:400].rsplit(' ', 1)[0] + ' …')(str(r.text_for_tagging))] for r in at.itertuples()]
with open(os.path.join(HERE, "posts.js"), "w") as f:
    f.write("// Written by build_data.py. Do not edit by hand. [platform 0=Twitter 1=Truth Social, date, likes, score, theme, register, call to action, text]\n"
            "window.POSTS = " + json.dumps(explorer, ensure_ascii=False, separators=(",", ":")) + ";\n")
print(f"posts.js written: {len(explorer):,} posts")

data = {
    "fig": figures,
    "examples": examples,
    "monthly": monthly.to_dict("records"),
    "yearly": yearly.to_dict("records"),
    "fan": fan.rename(columns={"created_at": "year"}).to_dict("records"),
    "compare": compare,
    "votecast": votecast,
    "truthAudience": truth_audience,
    "clean": clean_counts,
    "tagged": {"main": sum(1 for _ in open(os.path.join(TOOLKIT, "tags_main.jsonl"))),
               "second_term": sum(1 for _ in open(os.path.join(TOOLKIT, "tags_second_term.jsonl")))},
    "platforms2026": platforms_2026,
    "truthDailyUsers": {"from": 436000, "to": 261000, "fromLabel": "Jul 2025", "toLabel": "Jul 2026"},  # Similarweb, mobile
    "socialNews2026": 56,  # Reuters Institute Digital News Report 2026, US
}
with open(os.path.join(HERE, "data.js"), "w") as f:
    f.write("// Written by build_data.py. Do not edit by hand.\nwindow.REPORT_DATA = " + json.dumps(data, default=int) + ";\n")
print(f"data.js written: {len(data['monthly'])} months, {len(data['fan'])} years of fan quotes")
print(json.dumps(compare, indent=2))
