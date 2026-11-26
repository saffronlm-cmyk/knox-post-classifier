"""
sample.py - draws the posts for hand labelling.

100 posts per platform from his own posts with words to tag. 85 are fully
random; 15 are drawn from posts containing "thank", "congrat" or "great job",
so sarcasm and mixed register get tested on purpose. The order is shuffled so
the labeller cannot tell which posts were oversampled.

Writes:
  labelling_sample.csv  - what the labeller sees: id, platform, date, text
  sample_key.csv        - which posts were oversampled (kept apart, for analysis)

Run:  python3 sample.py posts_clean.csv [--size 100] [--seed 42]
"""
import argparse

import pandas as pd

HARD_CASES = r"\bthank|congrat|great job"


def draw(df, n, n_hard, seed):
    hard_pool = df[df["text_for_tagging"].str.contains(HARD_CASES, case=False, regex=True)]
    hard = hard_pool.sample(n_hard, random_state=seed)
    rest = df.drop(hard.index).sample(n - n_hard, random_state=seed)
    return pd.concat([hard.assign(oversampled=True), rest.assign(oversampled=False)])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clean_csv")
    ap.add_argument("--size", type=int, default=100, help="posts per platform")
    ap.add_argument("--hard", type=int, default=15, help="of those, drawn from hard cases")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--exclude", help="a previous sample_key.csv, to draw fresh posts")
    a = ap.parse_args()

    df = pd.read_csv(a.clean_csv, low_memory=False)
    pool = df[df["to_tag"] & ~df["is_repost"]].copy()
    if a.exclude:
        pool = pool[~pool["post_id"].isin(pd.read_csv(a.exclude)["post_id"])]

    parts = [draw(pool[pool["platform"] == p], a.size, a.hard, a.seed) for p in ["twitter", "truth_social"]]
    s = pd.concat(parts).sample(frac=1, random_state=a.seed)  # shuffle

    s["date"] = pd.to_datetime(s["created_at"], format="ISO8601").dt.strftime("%Y-%m-%d")
    s[["post_id", "platform", "date", "text_for_tagging"]].rename(
        columns={"text_for_tagging": "text"}).to_csv("labelling_sample.csv", index=False)
    s[["post_id", "platform", "oversampled"]].to_csv("sample_key.csv", index=False)
    print(f"Drew {len(s)} posts: {s['platform'].value_counts().to_dict()}, "
          f"{s['oversampled'].sum()} from hard cases")


if __name__ == "__main__":
    main()
