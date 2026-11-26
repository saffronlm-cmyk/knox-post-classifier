"""The analysis, one step at a time. Each step ends with checks; a failed check stops the run
before anything is written. Guard functions live in guards.py.

Run:  python3 analyse.py
Writes: analysis_table.csv (one row per tagged post), figures.json (numbers for the report),
        checks_log.txt (every check, pass or fail)
"""
import json

import pandas as pd

from classify import norm   # the same quote matching the tagger used
from guards import Figures, check, check_known, finish_run, start_run, summarise_by, summarise_groups

SECOND_TERM_START = "2025-01-20"


def read_jsonl(path):
    return pd.DataFrame([json.loads(line) for line in open(path) if line.strip()])


start_run("analyse.py")
fig = Figures()

# ============================================================================================
# STEP 1: build one table of every tagged post, with likes, engagement score and weight
# ============================================================================================
posts = pd.read_csv("posts_clean.csv", low_memory=False)
own = posts[posts["to_tag"] & ~posts["is_repost"]].copy()      # his own posts with words
check_known("own posts with words", len(own))

main = read_jsonl("tags_main.jsonl").merge(pd.read_csv("run_ids.csv")[["post_id", "part"]], on="post_id")
second = read_jsonl("tags_second_term.jsonl")
second["part"] = "second_term_topup"
check_known("main run posts", len(main))
check_known("second-term top-up posts", len(second))
check_known("cue_census posts", int((main["part"] == "cue_census").sum()))
check_known("random posts", int((main["part"] == "random").sum()))

tags = pd.concat([main, second], ignore_index=True)
check(tags["post_id"].is_unique, "no post is tagged twice")

# 15 tagged tweets turned out to be retweets the supplied flag missed ("RT @" text, found
# 26 Nov; clean.py now marks them). They are not his own posts, so they leave the analysis.
now_reposts = set(posts.loc[posts["is_repost"], "post_id"])
dropped = tags[tags["post_id"].isin(now_reposts)]
check(len(dropped) == 15 and dropped["part"].value_counts().to_dict() == {"random": 13, "cue_census": 2},
      f"exactly the 15 known missed retweets leave the tagged set (13 random, 2 cue): got {len(dropped)}")
tags = tags[~tags["post_id"].isin(now_reposts)].reset_index(drop=True)

# Every tag value must be one the codebook allows (catches typos or invented labels).
cb = json.load(open("codebook.json"))
for col, key in [("theme", "theme"), ("theme_2", "theme"), ("target_type", "target_type"),
                 ("stance", "stance"), ("register", "register"), ("register_2", "register"),
                 ("call_to_action", "call_to_action"), ("sarcasm", "sarcasm")]:
    bad = set(tags[col].dropna()) - set(cb[key]["values"])
    check(not bad, f"every {col} value is in the codebook (bad: {sorted(bad)})")
allowed_groups = {g for k in ("identity_groups", "role_groups")
                  for g in cb["groups_addressed"][k] if not g.startswith("_")}

# Join tags onto the posts. Inner join on a unique key; every tagged post must be found.
cols = ["post_id", "platform", "created_at", "year", "month", "text_for_tagging", "likes",
        "eng_score", "is_quote", "is_deleted", "is_flagged", "media_assumed"]
df = tags.merge(own[cols], on="post_id", how="left", validate="one_to_one")
check(df["platform"].notna().all(), "every tagged post is found in posts_clean (none dropped by the join)")
check(df["eng_score"].notna().all(), "every tagged post has an engagement score")

# Groups: a list of {group, quote}. Check each group is allowed and its quote is in the post,
# then keep a simple list of group names per post.
bad_groups, bad_quotes = set(), []
for pid, gs, text in zip(df["post_id"], df["groups"], df["text_for_tagging"].fillna("")):
    for g in gs:
        if g["group"] not in allowed_groups:
            bad_groups.add(g["group"])
        if norm(g["quote"]) not in norm(text):
            bad_quotes.append(pid)
check(not bad_groups, f"every group tag is in the codebook (bad: {sorted(bad_groups)})")
check(not bad_quotes, f"every group tag's quote appears in its post (failing posts: {bad_quotes[:5]})")
df["group_names"] = df["groups"].apply(lambda gs: sorted({g["group"] for g in gs}))

# Weights.
# w_sample (all years): cue posts weigh 1; each random post stands in for
# (non-cue posts) / (random posts drawn), about 11.12; the second-term top-up weighs 0 here
# because it is outside the sample design (counting it would double-count the second term).
cue_ids = set(main.loc[main["part"] == "cue_census", "post_id"])
# (random posts still in the analysis, after the 13 missed retweets left)
random_weight = (~own["post_id"].isin(cue_ids)).sum() / (tags["part"] == "random").sum()
df["w_sample"] = df["part"].map({"cue_census": 1.0, "random": random_weight, "second_term_topup": 0.0})
check(round(df["w_sample"].sum()) == len(own), "all-years weights add up to every own post with words")

# w_one (second term): every second-term post is tagged, so each weighs 1; others weigh 0.
df["second_term"] = (df["platform"] == "truth_social") & (df["created_at"] >= SECOND_TERM_START)
df["w_one"] = df["second_term"].astype(float)
st_exists = ((own["platform"] == "truth_social") & (own["created_at"] >= SECOND_TERM_START)).sum()
check_known("second-term posts with words", int(st_exists))
check(int(df["second_term"].sum()) == st_exists, "every second-term post with words is tagged")

# Known medians (these cover ALL his own posts, media-only and link-only included).
yearly = posts[~posts["is_repost"]].groupby(["platform", "year"])["likes"].median()
for p, y in [("twitter", 2016), ("twitter", 2020), ("truth_social", 2022), ("truth_social", 2025)]:
    check_known(f"median likes {p} {y}", float(yearly[(p, y)]))

df.to_csv("analysis_table.csv", index=False)
print(f"Step 1: table of {len(df):,} tagged posts written (random weight {random_weight:.4f})")


# ============================================================================================
# SECOND ROUTE: recompute one summary cell straight from the raw files, without the table
# ============================================================================================
def recheck(col, value, weight, keep):
    """Share and median score for one tag value, worked out from the raw files only
    (tags jsonl, run_ids.csv, posts_clean.csv), not from the joined table."""
    from guards import weighted_median
    raw = {json.loads(l)["post_id"]: json.loads(l)
           for f in ("tags_main.jsonl", "tags_second_term.jsonl") for l in open(f) if l.strip()}
    parts = dict(pd.read_csv("run_ids.csv")[["post_id", "part"]].values)
    info = posts.set_index("post_id")[["platform", "created_at", "eng_score", "is_repost"]]
    num = den = 0.0
    scores, weights = [], []
    for pid, r in raw.items():
        plat, when, score, repost = info.loc[pid]
        if repost:          # only his own posts count
            continue
        if not keep(plat, when):
            continue
        if weight == "w_one":
            w = 1.0 if plat == "truth_social" and when >= SECOND_TERM_START else 0.0
        else:
            w = {"cue_census": 1.0, "random": random_weight}.get(parts.get(pid), 0.0)
        den += w
        if r[col] == value:
            num += w
            scores.append(score)
            weights.append(w)
    return 100 * num / den, weighted_median(scores, weights)


# ============================================================================================
# STEP 1 OUTPUT: theme shares, all years against the second term
# ============================================================================================
themes_all = summarise_by(df, "theme", "w_sample", "themes, all years")
themes_st = summarise_by(df, "theme", "w_one", "themes, second term")
show = themes_all.set_index("theme")[["share_pct"]].join(
    themes_st.set_index("theme")[["share_pct"]], lsuffix="_all_years", rsuffix="_second_term")
print("\nTHEME SHARES, %")
print(show.round(1).sort_values("share_pct_all_years", ascending=False).to_string())

# ============================================================================================
# STEP 2: what content wins and what flops (engagement score by tag)
# ============================================================================================
# Scores compare only within a platform, so all-years tables are split by platform.
# The second term (Truth Social, every post tagged) gets theme, register and call to action;
# target and stance are left out there because the agents under-counted supporter targets.
TWITTER_START = "2015-06-16"   # campaign launch: the political account starts here
# Each period: a label, a filter on the joined table, the same filter for the raw-file route,
# and the weight to use.
PERIODS = {
    "twitter 2015-21": (lambda d: (d["platform"] == "twitter") & (d["created_at"] >= TWITTER_START),
                        lambda plat, when: plat == "twitter" and when >= TWITTER_START, "w_sample"),
    "truth social 2022-26": (lambda d: d["platform"] == "truth_social",
                             lambda plat, when: plat == "truth_social", "w_sample"),
    "second term": (lambda d: d["second_term"],
                    lambda plat, when: True, "w_one"),
    "second term 2025": (lambda d: d["second_term"] & (d["created_at"] < "2026-01-01"),
                         lambda plat, when: when < "2026-01-01", "w_one"),
    "second term 2026 (Jan-Apr)": (lambda d: d["second_term"] & (d["created_at"] >= "2026-01-01"),
                                   lambda plat, when: when >= "2026-01-01", "w_one"),
}
check(df.loc[df["second_term"], "created_at"].max() < "2026-04-24", "the data ends on 23 Apr 2026, as stated in the copy")

runs = []
for period in ("twitter 2015-21", "truth social 2022-26"):
    for col in ("theme", "target_type", "register", "call_to_action"):
        runs.append((col, period))
for period in ("second term", "second term 2025", "second term 2026 (Jan-Apr)"):
    for col in ("theme", "register", "call_to_action"):   # no target or stance (agent skew)
        runs.append((col, period))

tables = []
for col, period in runs:
    mask, keep, weight = PERIODS[period]
    label = f"{col}, {period}"
    t = summarise_by(df[mask(df)], col, weight, label)
    # Second route: recompute the top-scoring row from the raw files.
    top = t.iloc[0]
    share, med = recheck(col, top[col], weight, keep)
    check(abs(share - top["share_pct"]) < 1e-9 and med == top["median_score"],
          f"{label}: top row '{top[col]}' matches the raw-file route (share {share:.2f}%, median {med:.3f})")
    for _, r in t.iterrows():
        fig.add(f"score|{period}|{col}|{r[col]}", r["median_score"], r["posts"], period, weight,
                note=f"share {r['share_pct']:.1f}%, range {r['range_low']:.2f} to {r['range_high']:.2f}, {r['vs_all']}",
                extra={"share_pct": r["share_pct"], "low": r["range_low"], "high": r["range_high"], "vs_all": r["vs_all"],
                       "all_median": t.attrs["all_median"], "all_low": t.attrs["all_range"][0], "all_high": t.attrs["all_range"][1]})
    t.insert(0, "table", label)
    t = t.rename(columns={col: "value"})
    t["all_median"] = t.attrs["all_median"]
    tables.append(t)

step2 = pd.concat(tables, ignore_index=True)
step2.to_csv("step2_scores.csv", index=False)
pd.set_option("display.width", 200)
for label, t in step2.groupby("table", sort=False):
    print(f"\n{label.upper()}  (all posts: median {t['all_median'].iloc[0]:.2f})")
    print(t[["value", "posts", "share_pct", "median_score", "range_low", "range_high", "small", "vs_all"]]
          .round(2).to_string(index=False))

# ============================================================================================
# DOES THE 2025 PATTERN HOLD IN 2026? (second term split at 1 Jan 2026)
# ============================================================================================
# For each tag value in both years: do the two ranges overlap (no evidence of change), and is it
# on the same side of that year's typical post (vs_all)? Copy may only say "held into 2026"
# for values where vs_all agrees.
y25 = step2[step2["table"].str.endswith("second term 2025")].copy()
y26 = step2[step2["table"].str.endswith("second term 2026 (Jan-Apr)")].copy()
for t in (y25, y26):
    t["col"] = t["table"].str.split(",").str[0]
cmp = y25.merge(y26, on=["col", "value"], suffixes=("_2025", "_2026"))
cmp["ranges_overlap"] = (cmp["range_low_2025"] <= cmp["range_high_2026"]) & (cmp["range_low_2026"] <= cmp["range_high_2025"])
cmp["same_side"] = cmp["vs_all_2025"] == cmp["vs_all_2026"]
cmp.to_csv("step2_2025_vs_2026.csv", index=False)
print("\n2025 AGAINST JAN-APR 2026 (second term)")
print(cmp[["col", "value", "posts_2025", "median_score_2025", "vs_all_2025", "posts_2026",
           "median_score_2026", "vs_all_2026", "ranges_overlap", "same_side"]].round(2).to_string(index=False))

# ============================================================================================
# EXAMPLE POSTS: top and bottom three per period
# ============================================================================================
# Rules (agreed 26 Nov): Twitter from 16 Jun 2015 only; only months with 20+ of his own posts on
# that platform (the line chart's rule: a tiny month makes scores swing); zero-like posts left out
# as probably missing data (an inference), and the number left out is reported; skip quote posts
# (someone else's words), deleted posts and posts with no clear theme.
all_own_posts = posts[~posts["is_repost"]]
busy = all_own_posts.groupby(["platform", "month"]).size()
busy = set(busy[busy >= 20].index)
in_busy = pd.Series([(p, m) in busy for p, m in zip(df["platform"], df["month"])], index=df.index)
base = ~df["is_quote"] & ~df["is_deleted"] & (df["theme"] != "other_unclear") & in_busy
# Bottom extremes are almost all posts with a handful of likes (22 of 25,801 Truth Social posts
# have under 100), which is likely a capture-time artefact, not a real flop (an inference).
# So "what wins / what flops" uses TYPICAL posts: for the best and worst theme and register
# in each period (clear "above" / "below" only), the two posts nearest that group's median.
# The top three by score are kept separately as "standout" (real, but not typical).
examples = []
def add_example(r, period, kind, group=""):
    examples.append({"period": period, "kind": kind, "group": group, "post_id": r["post_id"],
                     "date": r["created_at"][:10], "likes": r["likes"], "eng_score": r["eng_score"],
                     "theme": r["theme"], "register": r["register"], "text": r["text_for_tagging"]})

for period in ("twitter 2015-21", "truth social 2022-26", "second term"):
    mask, _, _ = PERIODS[period]
    cand = df[base & mask(df) & (df["likes"] > 0)]
    print(f"  examples, {period}: {len(cand):,} candidates; "
          f"{int((df[base & mask(df)]['likes'] == 0).sum())} zero-like posts left out")
    for _, r in cand.sort_values("eng_score").tail(3).iloc[::-1].iterrows():
        add_example(r, period, "standout")
    for col in ("theme", "register"):
        t = step2[(step2["table"] == f"{col}, {period}") & (step2["value"] != "other_unclear")]
        for kind, side in (("typical of best", "above"), ("typical of worst", "below")):
            pick = t[(t["vs_all"] == side) & ~t["small"]]   # never illustrate a small group
            if pick.empty:
                continue
            row = pick.iloc[0] if side == "above" else pick.iloc[-1]   # table is sorted by score
            g = cand[cand[col] == row["value"]].copy()
            g["dist"] = (g["eng_score"] - row["median_score"]).abs()
            for _, r in g.sort_values("dist").head(2).iterrows():
                add_example(r, period, kind, f"{col}={row['value']} (median {row['median_score']:.2f})")
ex = pd.DataFrame(examples)
chk = ex.merge(posts[["post_id", "likes", "eng_score"]], on="post_id", suffixes=("", "_raw"))
check(len(chk) == len(ex) and (chk["likes"] == chk["likes_raw"]).all() and (chk["eng_score"] == chk["eng_score_raw"]).all(),
      "example posts' likes and scores match posts_clean")
check((ex["likes"] > 0).all(), "no example post has zero likes")
small_groups = {(r["table"].split(", ", 1)[1], f"{r['table'].split(',')[0]}={r['value']}")
                for _, r in step2[step2["small"]].iterrows()}
check(not any((p, g.split(" (")[0]) in small_groups for p, g in zip(ex["period"], ex["group"]) if g),
      "no typical example comes from a group marked small in its own period")
check((ex.loc[ex["period"] == "twitter 2015-21", "date"] >= TWITTER_START).all(), "no Twitter example is before 16 Jun 2015")
ex.to_csv("step2_examples.csv", index=False)
print("\nEXAMPLE POSTS")
for _, r in ex.iterrows():
    print(f"  {r['period']:20} {r['kind']:16} {r['group']:42} {r['date']} score {r['eng_score']:>6.2f} likes {r['likes']:>9,.0f} "
          f"[{r['theme']}/{r['register']}] {str(r['text'])[:80]}")

# ============================================================================================
# STEP 3: who he speaks to (groups addressed) and how those posts do
# ============================================================================================
# Group tags exist only on posts with a cue word (all of them tagged, weight 1), so group counts
# are exact. The coalition labels below are a display mapping (a judgement, agreed 26 Nov);
# the analysis runs per tag group. Likes come from all his followers: we cannot see whether
# the group itself liked a post, so scores describe posts ABOUT a group, not the group's reaction.
COALITION = {
    "workers": "the core", "farmers": "the core", "seniors": "the core", "faith": "the core",
    "gun_owners": "the core",
    "young_people": "2024 gains", "hispanic_latino": "2024 gains", "black_americans": "2024 gains",
    # Women sit outside the segments (decided 26 Nov): only 8 of 147 women-tagged posts mention
    # suburbs and 22 are about women's sport, so 'women' is not a stand-in for the suburban middle.
    "women": "outside the segments",
    "police": "across the coalition", "military_veterans": "across the coalition",
}
check(set(COALITION) == allowed_groups, "every codebook group has exactly one coalition label")
check("suburban middle" not in COALITION.values(), "no tag group stands in for the suburban middle")

# The suburban middle has no tag group, so it is reported as a finding about absence: how often
# his own words mention suburbs at all, by year. A word count over every own post with words
# (a census, weight 1; quote posts count only his comment).
sub_re = r"suburb"
own_sub = own[own["text_for_tagging"].fillna("").str.contains(sub_re, case=False, regex=True)]
# Second route: a plain Python loop over the same texts, without pandas string methods.
loop_n = sum("suburb" in str(t).lower() for t in own["text_for_tagging"] if isinstance(t, str))
check(loop_n == len(own_sub), f"suburb mentions: pandas count {len(own_sub)} matches the loop count ({loop_n})")
sub_by_year = own_sub["created_at"].str[:4].value_counts().sort_index()
check(sub_by_year.sum() == len(own_sub), "suburb mentions by year add up to the total")
n_2020 = int(sub_by_year.get("2020", 0))
fig.add("suburb_mentions|all years|share in 2020", 100 * n_2020 / len(own_sub), len(own_sub), "all years", "census, weight 1",
        note=f"{len(own_sub)} of {len(own):,} own posts with words mention suburbs; {n_2020} in 2020; "
             f"by year {sub_by_year.to_dict()}; no tag group stands in for the suburban middle")
print(f"\nSUBURB MENTIONS: {len(own_sub)} of {len(own):,} own posts with words; {n_2020} in 2020; by year {sub_by_year.to_dict()}")

# The one random post with a group tag (tw_38101 before the fix) was a missed retweet and has
# left; so no random or top-up post may carry a group now.
check((df.loc[df["part"] != "cue_census", "group_names"].str.len() == 0).all(),
      "only cue-word posts carry group tags (the census design holds)")

group_tables = []
for period in ("twitter 2015-21", "truth social 2022-26", "second term"):
    mask, keep, weight = PERIODS[period]
    t = summarise_groups(df[mask(df)], weight, f"groups, {period}", COALITION)
    # Second route: the top group's post count, straight from the raw tag files.
    top = t.sort_values("posts", ascending=False).iloc[0]
    raw_n = 0
    info = posts.set_index("post_id")[["platform", "created_at", "is_repost"]]
    for f in ("tags_main.jsonl", "tags_second_term.jsonl"):
        for line in open(f):
            r = json.loads(line)
            plat, when, rep = info.loc[r["post_id"]]
            in_period = keep(plat, when) and (weight == "w_sample" or (plat == "truth_social" and when >= SECOND_TERM_START))
            if not rep and in_period and any(g["group"] == top["group"] for g in r["groups"]):
                raw_n += 1
    check(raw_n == top["posts"], f"groups, {period}: '{top['group']}' count {top['posts']} matches the raw-file route ({raw_n})")
    for _, r in t.iterrows():
        fig.add(f"group|{period}|{r['group']}", r["median_score"], r["posts"], period, weight,
                note=f"{r['coalition']}; share {r['share_pct']:.1f}%; range {r['range_low']:.2f} to {r['range_high']:.2f}; "
                     f"{r['vs_all']}; mostly {r['top_theme']} ({r['top_theme_pct']:.0f}%), {r['top_register']} ({r['top_register_pct']:.0f}%)",
                extra={"coalition": r["coalition"], "share_pct": r["share_pct"], "low": r["range_low"], "high": r["range_high"],
                       "vs_all": r["vs_all"], "top_theme": r["top_theme"], "top_theme_pct": r["top_theme_pct"],
                       "top_register": r["top_register"], "top_register_pct": r["top_register_pct"]})
    # Exact counts for every codebook group in this period, including those refused a score:
    # how often a group is named is a finding in itself (weight 1: cue-word posts are a census).
    pdf = df[mask(df)]
    pdf = pdf[pdf[weight] > 0]
    for g in sorted(allowed_groups):
        n = int(pdf["group_names"].apply(lambda gs: g in gs).sum())
        fig.add_count(f"group_count|{period}|{g}", n, period, note=COALITION[g])
        if g in set(t["group"]):
            check(n == int(t.loc[t["group"] == g, "posts"].iloc[0]), f"groups, {period}: {g} count {n} matches its score table")
    t.insert(0, "period", period)
    t["refused"] = "; ".join(t.attrs["refused"])
    group_tables.append(t)
    print(f"\nGROUPS, {period.upper()}: {t.attrs['any_group_posts']:,} posts address any group "
          f"({t.attrs['any_group_share']:.1f}% of his posts with words)")
    print(t[["group", "coalition", "posts", "share_pct", "median_score", "range_low", "range_high", "vs_all",
             "top_theme", "top_theme_pct", "top_register"]].round(2).to_string(index=False))

# On Truth Social most group mentions sit inside endorsement templates ("will Defend our Second
# Amendment, Support our Veterans..."), so the same table without endorsement posts shows how
# direct appeals to each group do. (Endorsements stay in the "all posts" baseline for vs_all.)
for period in ("twitter 2015-21", "truth social 2022-26", "second term"):
    mask, keep, weight = PERIODS[period]
    d = df[mask(df)].copy()
    d["group_names"] = [[] if th == "endorsement" else gs for th, gs in zip(d["theme"], d["group_names"])]
    t = summarise_groups(d, weight, f"groups excl. endorsements, {period}", COALITION)
    for _, r in t.iterrows():
        fig.add(f"group_noendorse|{period}|{r['group']}", r["median_score"], r["posts"], period, weight,
                note=f"{r['coalition']}; endorsements excluded; range {r['range_low']:.2f} to {r['range_high']:.2f}; {r['vs_all']}; "
                     f"mostly {r['top_theme']} ({r['top_theme_pct']:.0f}%), {r['top_register']} ({r['top_register_pct']:.0f}%)",
                extra={"coalition": r["coalition"], "low": r["range_low"], "high": r["range_high"], "vs_all": r["vs_all"],
                       "top_theme": r["top_theme"], "top_theme_pct": r["top_theme_pct"]})
    for g in sorted(allowed_groups):
        n = int(d[d[weight] > 0]["group_names"].apply(lambda gs: g in gs).sum())
        fig.add_count(f"group_count_noendorse|{period}|{g}", n, period, note=COALITION[g] + "; endorsements excluded")
    t.insert(0, "period", period + " (excl. endorsements)")
    t["refused"] = "; ".join(t.attrs["refused"])
    group_tables.append(t)
    print(f"\nGROUPS EXCL. ENDORSEMENTS, {period.upper()}: {t.attrs['any_group_posts']:,} posts")
    print(t[["group", "coalition", "posts", "median_score", "range_low", "range_high", "vs_all",
             "top_theme", "top_theme_pct", "top_register"]].round(2).to_string(index=False))

pd.concat(group_tables, ignore_index=True).to_csv("step3_groups.csv", index=False)

fig.save()
finish_run()
