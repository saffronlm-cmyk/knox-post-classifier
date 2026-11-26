"""
clean.py - turns the two Knox files into one clean table, posts_clean.csv.

Every rule here matches a decision in the data profile doc. Each step prints
how many rows it touched, and the same lines go into clean_log.txt, so the
method note can quote the numbers.

Run:  python3 clean.py trump_tweets.csv trump_posts_full.csv
"""
import html
import re
import sys

import pandas as pd
from ftfy import TextFixerConfig, fix_text

# Repair garbled characters only; leave curly quotes and other punctuation as written
FTFY = TextFixerConfig(uncurl_quotes=False, fix_latin_ligatures=False, fix_character_width=False)

LINK = re.compile(r"https?://\S+")
LINK_ONLY = re.compile(r"^\s*https?://\S+\s*$")
# A Truth Social quote post: "RT: <link to someone's post>" then, often, Trump's comment
QUOTE_LINK = re.compile(r"^RT: (https?://\S+?/statuses/\d+)")

log_lines = []


def log(msg):
    print(msg)
    log_lines.append(msg)


def text_features(df, col):
    """Simple counts worked out from the text. No model involved."""
    s = df[col].fillna("")
    letters = s.str.count(r"[A-Za-z]")
    df["word_count"] = s.str.split().str.len().fillna(0).astype(int)
    df["caps_ratio"] = (s.str.count(r"[A-Z]") / letters.where(letters > 0)).round(3)
    df["allcaps_words"] = s.str.count(r"\b[A-Z]{2,}\b")
    df["exclamations"] = s.str.count("!")
    df["questions"] = s.str.count(r"\?")
    df["links"] = s.str.count(r"https?://")
    df["hashtags"] = s.str.count(r"#\w+")
    df["mentions"] = s.str.count(r"@\w+")
    return df


def unwrap_quotes(x):
    """Some tweets were exported wrapped in an extra pair of quotes, with every
    quote inside doubled: '"Miss USA ... ""I've always been..."" says ..."'.
    This undoes that export artefact and leaves other text alone."""
    if isinstance(x, str) and x.startswith('"') and x.endswith('"') and '""' in x:
        return x[1:-1].replace('""', '"')
    return x


def load_twitter(path):
    t = pd.read_csv(path, low_memory=False)
    log(f"Twitter: {len(t):,} rows loaded")
    t["row"] = range(len(t))  # the id column was stored rounded, so never use it as a key
    before = len(t)
    t = t.drop_duplicates(subset=["text", "date"], keep="first")
    log(f"Twitter: dropped {before - len(t)} exact duplicate (same text, same timestamp)")
    out = pd.DataFrame({
        "post_id": "tw_" + t["row"].astype(str),
        "platform": "twitter",
        "created_at": pd.to_datetime(t["date"], format="%m/%d/%Y %H:%M"),  # US style, month first
        "text_raw": t["text"],
        "text": t["text"].map(unwrap_quotes).map(html.unescape),  # &amp; -> &
        "is_repost": t["isRetweet"].eq("t"),
        "is_quote": False,  # set below
        "is_deleted": t["isDeleted"].eq("t"),
        "is_flagged": t["isFlagged"].eq("t"),
        "likes": t["favorites"],
        "reposts": t["retweets"],
        "replies": pd.NA,
        "device": t["device"],
        "supplied_topic": pd.NA,
        "supplied_rhetoric": pd.NA,
    })
    # The isRetweet flag misses some retweets: tweets whose text starts "RT @" with the flag
    # false (found 26 Nov: 2019 to 2020, median 0 likes, nearly all later deleted). Count them
    # as retweets too, the same rule used for Truth Social reposts.
    missed = ~out["is_repost"] & out["text"].fillna("").str.startswith("RT @")
    out["is_repost"] = out["is_repost"] | missed
    log(f"Twitter: {missed.sum():,} more retweets found by 'RT @' text (isRetweet flag was false)")
    out["text_for_tagging"] = out["text"]
    # Old-style manual retweets: he posts '"@fan: their words' with isRetweet false.
    # They are his posts (the engagement is his) but the words are someone else's.
    out["is_quote"] = ~out["is_repost"] & out["text"].fillna("").str.match(r'^"?@\w+:')
    log(f"Twitter: {out['is_quote'].sum():,} manual retweets quoting another account ('\"@user: ...'), kept as his posts")
    unwrapped = (t["text"].map(unwrap_quotes) != t["text"]).sum()
    log(f"Twitter: undid the doubled-quote export artefact in {unwrapped:,} tweets")
    log(f"Twitter: {out['is_repost'].sum():,} retweets (kept as amplification, out of engagement)")
    return out


def load_truth(path):
    p = pd.read_csv(path, low_memory=False)
    log(f"Truth Social: {len(p):,} rows loaded")
    raw = p["text"]
    fixed = raw.fillna("").map(lambda x: fix_text(x, config=FTFY)).map(html.unescape)
    log(f"Truth Social: repaired garbled characters or HTML entities in {(fixed != raw.fillna('')).sum():,} posts")
    is_repost = fixed.str.startswith("RT @")
    is_quote = fixed.str.startswith("RT:")
    log(f"Truth Social: supplied is_retruth flag is True on {p['is_retruth'].sum()} rows (broken)")
    log(f"Truth Social: {is_repost.sum():,} reposts found by 'RT @' prefix (kept as amplification, out of engagement)")
    log(f"Truth Social: {is_quote.sum():,} quote posts found by 'RT:' prefix (his own posts, kept in engagement)")
    # For a quote post, tag only the words after the link: the comment he added
    tagging = fixed.where(~is_quote, fixed.str.replace(QUOTE_LINK, "", regex=True).str.strip())
    out = pd.DataFrame({
        "post_id": "ts_" + pd.Series(range(len(p))).astype(str),
        "platform": "truth_social",
        "created_at": pd.to_datetime(p["created_at"], utc=True, format="ISO8601").dt.tz_localize(None),
        "text_raw": raw,
        "text": fixed.where(p["has_text"], pd.NA),
        "is_repost": is_repost,
        "is_quote": is_quote,
        "is_deleted": False,
        "is_flagged": False,
        "likes": p["like_count"],
        "reposts": p["retruth_count"],
        "replies": p["reply_count"],
        "device": pd.NA,
        "supplied_topic": p["topic"],
        "supplied_rhetoric": p["rhetorical_device"],
    })
    out["text_for_tagging"] = tagging.where(p["has_text"], "")
    out["media_assumed"] = ~p["has_text"]
    log(f"Truth Social: {out['media_assumed'].sum():,} posts with no text (assumed media)")
    return out


def main(tw_path, ts_path):
    df = pd.concat([load_twitter(tw_path), load_truth(ts_path)], ignore_index=True)
    df["media_assumed"] = df["media_assumed"].fillna(False).astype(bool)

    tagging = df["text_for_tagging"].fillna("")
    df["is_link_only"] = tagging.str.match(LINK_ONLY)
    df["has_words"] = tagging.str.replace(LINK, "", regex=True).str.strip().ne("")
    # The classifier sees every post with words, reposts included (they get theme and target)
    df["to_tag"] = df["has_words"]
    log(f"Link-only posts (no theme tag): {df['is_link_only'].sum():,}")
    log(f"Posts with words to tag: {df['to_tag'].sum():,} "
        f"(own posts {(df['to_tag'] & ~df['is_repost']).sum():,}, reposts {(df['to_tag'] & df['is_repost']).sum():,})")

    # Engagement score: likes divided by the median likes of his own posts that month, per platform
    df["month"] = df["created_at"].dt.to_period("M").astype(str)
    own = ~df["is_repost"]
    med = df[own].groupby(["platform", "month"])["likes"].median().rename("month_median_likes")
    df = df.join(med, on=["platform", "month"])
    df["eng_score"] = (df["likes"] / df["month_median_likes"]).where(own).round(3)

    df = text_features(df, "text_for_tagging")
    df["hour"] = df["created_at"].dt.hour
    df["weekday"] = df["created_at"].dt.day_name()
    df["year"] = df["created_at"].dt.year

    df.to_csv("posts_clean.csv", index=False)
    log(f"Wrote posts_clean.csv: {len(df):,} rows")
    with open("clean_log.txt", "w") as f:
        f.write("\n".join(log_lines) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
