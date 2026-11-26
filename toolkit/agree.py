"""
agree.py - compares the model's tags with your hand labels.

For each tag it reports:
  - agreement: the share of posts where the model and you chose the same value;
  - kappa: agreement after allowing for the matches you would get by chance
    (1 = perfect, 0 = no better than chance; above about 0.6 is usually read as good).
Groups are compared as sets: a post counts as agreeing only if the model found
exactly the groups you did.

It also reports agreement on the oversampled "thank / congratulations" posts
separately, since those test sarcasm, and writes every disagreement to a CSV
for you to read.

Run:
  python3 agree.py hand_labels.xlsx tags_sonnet_200.jsonl --key sample_key.csv
  (hand_labels can be the .xlsx or .csv downloaded from the labelling Sheet)

Optional check against the topic column that came with the Truth Social file:
  python3 agree.py --supplied posts_clean.csv tags_full.jsonl
"""
import argparse
import json
from collections import Counter

import pandas as pd

TAGS = ["theme", "target_type", "stance", "register", "sarcasm", "call_to_action"]


def kappa(a, b):
    """Cohen's kappa for two lists of labels."""
    n = len(a)
    if n == 0:
        return float("nan")
    observed = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return (observed - expected) / (1 - expected) if expected < 1 else 1.0


def load_model(path):
    rows = [json.loads(line) for line in open(path) if line.strip()]
    df = pd.DataFrame([r for r in rows if not r.get("failed")])
    df["groups"] = df["groups"].map(lambda g: ",".join(sorted(x["group"] for x in g)) if isinstance(g, list) else "")
    return df, sum(1 for r in rows if r.get("failed"))


def load_hand(path):
    df = pd.read_excel(path, sheet_name="Labels") if path.endswith(".xlsx") else pd.read_csv(path)
    df["groups"] = df["groups"].fillna("").map(
        lambda s: ",".join(sorted(x.strip() for x in str(s).split(",") if x.strip())))
    return df


def compare(hand_path, model_path, key_path=None):
    hand, model = load_hand(hand_path), None
    model, failed = load_model(model_path)
    m = hand.merge(model, on="post_id", suffixes=("_hand", "_model"))
    labelled = m["theme_hand"].notna()
    print(f"{len(hand)} hand-labelled rows, {labelled.sum()} filled in, {len(m)} matched to model answers"
          f" ({failed} model failures)")
    m = m[labelled]
    if key_path:
        m = m.merge(pd.read_csv(key_path)[["post_id", "oversampled"]], on="post_id", how="left")

    rows, disagreements = [], []
    for tag in TAGS + ["groups"]:
        a = m[f"{tag}_hand"].fillna("").astype(str).str.strip()
        b = m[f"{tag}_model"].fillna("").astype(str).str.strip()
        same = a == b
        row = {"tag": tag, "posts": len(m), "agreement": round(same.mean(), 3), "kappa": round(kappa(list(a), list(b)), 3)}
        if key_path:
            over = m["oversampled"].fillna(False).astype(bool)
            row["agreement_thanks_posts"] = round(same[over].mean(), 3) if over.any() else None
        rows.append(row)
        for i in m.index[~same]:
            disagreements.append({"post_id": m.at[i, "post_id"], "platform": m.at[i, "platform"], "tag": tag,
                                  "hand": a[i], "model": b[i], "text": m.at[i, "text"]})
    report = pd.DataFrame(rows)
    print(report.to_string(index=False))
    out = model_path.replace(".jsonl", "_disagreements.csv")
    pd.DataFrame(disagreements).to_csv(out, index=False)
    report.to_csv(model_path.replace(".jsonl", "_agreement.csv"), index=False)
    print(f"Disagreements written to {out}")

    # which pairs of values get confused most, for the two main tags
    for tag in ["theme", "target_type"]:
        d = [(r["hand"], r["model"]) for r in disagreements if r["tag"] == tag]
        if d:
            print(f"\nMost common {tag} confusions (hand -> model):")
            for (h, mo), n in Counter(d).most_common(5):
                print(f"  {h} -> {mo}: {n}")


# The supplied Truth Social topics that have a clear match in the new theme list.
SUPPLIED_MAP = {"Economy": "economy_jobs", "Immigration": "immigration_border", "Elections": "elections_campaigning",
                "Legal": "legal_investigations", "Media": "media", "Foreign Policy": "foreign_military",
                "Military": "foreign_military", "Religion": "culture_faith", "Healthcare": "health"}


def compare_supplied(clean_path, model_path):
    model, _ = load_model(model_path)
    posts = pd.read_csv(clean_path, low_memory=False)[["post_id", "supplied_topic", "text_for_tagging"]]
    m = model.merge(posts, on="post_id")
    m = m[m["supplied_topic"].isin(SUPPLIED_MAP)]
    m["supplied_as_theme"] = m["supplied_topic"].map(SUPPLIED_MAP)
    same = (m["supplied_as_theme"] == m["theme"]) | (m["supplied_as_theme"] == m["theme_2"])
    print(f"{len(m):,} Truth Social posts whose supplied topic maps to a new theme")
    print(f"Agreement (primary or secondary theme): {same.mean():.3f}")
    print(pd.crosstab(m["supplied_topic"], same.map({True: "agree", False: "differ"})).to_string())
    out = model_path.replace(".jsonl", "_vs_supplied_sample.csv")
    m[~same].sample(min(100, (~same).sum()), random_state=3)[
        ["post_id", "supplied_topic", "theme", "theme_2", "text_for_tagging"]].to_csv(out, index=False)
    print(f"100 disagreements to read by hand written to {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("first", help="hand labels file, or posts_clean.csv with --supplied")
    ap.add_argument("model_jsonl")
    ap.add_argument("--key", help="sample_key.csv, to report the thanks posts separately")
    ap.add_argument("--supplied", action="store_true", help="compare with the supplied Truth Social topics instead")
    a = ap.parse_args()
    if a.supplied:
        compare_supplied(a.first, a.model_jsonl)
    else:
        compare(a.first, a.model_jsonl, a.key)
