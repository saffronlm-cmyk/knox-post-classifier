"""Guardrails for the analysis. Every number passes through these before it can be used.

- check():          stop the run with a plain message if something is wrong
- KNOWN:            figures already verified by hand; the data must still match them
- weighted_median(): the middle score, counting each post by its sample weight
- summarise_by():   a table of share, post count and median score per tag value,
                    which refuses groups that are too small
- Figures:          the only route for a number into the report (figures.json)
"""
import json
import math
from datetime import datetime

import numpy as np
import pandas as pd

LOG_FILE = "checks_log.txt"
MIN_N = 30      # fewer tagged posts than this: the figure is refused
SMALL_N = 100   # fewer than this: allowed, but marked "small" so the copy can say so

# Verified in earlier sessions (HANDOFF.md, REPORT_PLAN.md, clean_log.txt).
KNOWN = {
    "own posts with words": 60_435,   # 60,567 before the 132 missed retweets left (26 Nov)
    "main run posts": 9_954,
    "cue_census posts": 4_954,
    "random posts": 5_000,
    "second-term top-up posts": 2_975,
    "second-term posts with words": 4_279,
    "median likes twitter 2016": 12_733.0,
    "median likes twitter 2020": 86_990.0,   # 86,969 before the missed retweets left
    "median likes truth_social 2022": 19_952.0,
    "median likes truth_social 2025": 12_496.5,
}

_passed = []


def log(line):
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")


def start_run(name):
    log(f"\n=== {name} run at {datetime.now():%Y-%m-%d %H:%M:%S} ===")


def check(ok, what):
    """Stop everything if `ok` is False. `what` says in plain words what should be true."""
    if not ok:
        log(f"FAIL  {what}")
        raise SystemExit(f"\nCHECK FAILED: {what}\nNothing was written after this point.")
    _passed.append(what)
    log(f"pass  {what}")


def check_known(name, value):
    check(value == KNOWN[name], f"{name} = {KNOWN[name]:,} (got {value:,})")


def finish_run():
    log(f"all {len(_passed)} checks passed")
    print(f"\nAll {len(_passed)} checks passed (log: {LOG_FILE})")


def weighted_median(values, weights):
    """Sort the scores, walk up them adding weights, and return the score where we pass halfway."""
    s = pd.DataFrame({"v": values, "w": weights}).dropna()
    s = s[s["w"] > 0].sort_values("v")
    if s.empty:
        return float("nan")
    cum = s["w"].cumsum()
    return float(s.loc[cum >= s["w"].sum() / 2, "v"].iloc[0])


def _wmedian_np(v, w):
    """Same rule as weighted_median, in numpy, for speed inside the resampling loop."""
    order = np.argsort(v)
    v, w = v[order], w[order]
    cum = np.cumsum(w)
    return v[np.searchsorted(cum, cum[-1] / 2)]


def median_range(values, weights, reps=200, seed=1):
    """How much the median score moves if we had drawn a slightly different set of posts.

    Resample the posts (with replacement) 200 times, take the weighted median each time, and
    return the 5th and 95th percentiles. Fixed seed, so every run gives the same range.
    If two tags' ranges overlap, the report must not say one does better than the other.
    """
    v, w = np.asarray(values, float), np.asarray(weights, float)
    rng = np.random.default_rng(seed)
    meds = [_wmedian_np(v[i], w[i]) for i in (rng.integers(0, len(v), len(v)) for _ in range(reps))]
    return float(np.percentile(meds, 5)), float(np.percentile(meds, 95))


def summarise_by(df, col, weight, label):
    """Share of posts, post count and median engagement score for each value of `col`.

    df:     the rows to use (e.g. all years, or the second term only)
    weight: the weight column ('w_sample' for all years, 'w_one' for the second term)
    Refuses (drops) values with fewer than MIN_N posts and lists them, so they can't slip
    into the report; marks values under SMALL_N as small.
    """
    d = df[df[weight] > 0]
    rows = []
    for value, g in d.groupby(col):
        low, high = median_range(g["eng_score"], g[weight])
        med = weighted_median(g["eng_score"], g[weight])
        rows.append({
            col: value,
            "posts": len(g),                                   # real tagged posts behind the figure
            "share_pct": 100 * g[weight].sum() / d[weight].sum(),
            "median_score": med,
            "range_low": low,                                  # 5th to 95th percentile on resampling
            "range_high": high,
        })
        check(low <= med <= high, f"{label}: {value} median {med:.2f} sits inside its range {low:.2f} to {high:.2f}")
    t = pd.DataFrame(rows).sort_values("median_score", ascending=False)
    # Compare each value with all posts in the table: "above" or "below" only when the ranges
    # don't overlap; otherwise "no clear difference". Copy must follow this column.
    all_low, all_high = median_range(d["eng_score"], d[weight])
    t["vs_all"] = np.where(t["range_low"] > all_high, "above",
                           np.where(t["range_high"] < all_low, "below", "no clear difference"))
    t.attrs["all_median"] = weighted_median(d["eng_score"], d[weight])
    t.attrs["all_range"] = (all_low, all_high)
    check(abs(t["share_pct"].sum() - 100) < 1e-6, f"{label}: shares add up to 100%")
    check(t["posts"].sum() == len(d), f"{label}: post counts add up to {len(d):,}")
    refused = t[t["posts"] < MIN_N]
    if len(refused):
        print(f"  {label}: refused (under {MIN_N} posts): " +
              ", ".join(f"{v} ({n})" for v, n in zip(refused[col], refused["posts"])))
    t = t[t["posts"] >= MIN_N].copy()
    t["small"] = t["posts"] < SMALL_N
    return t.reset_index(drop=True)


class Figures:
    """Collects every number meant for the report and writes figures.json.

    Each figure must say how many posts it rests on, which period and weighting it uses,
    and whether it is an inference. A figure on too few posts, or that isn't a real
    number, is refused.
    """

    def __init__(self):
        self.items = {}

    def add(self, key, value, posts, period, weighting, note="", inference=False, extra=None):
        check(key not in self.items, f"figure '{key}' is only set once")
        check(isinstance(value, (int, float)) and math.isfinite(value), f"figure '{key}' is a real number")
        check(posts >= MIN_N, f"figure '{key}' rests on at least {MIN_N} posts (has {posts})")
        self.items[key] = {"value": round(value, 3), "posts": int(posts), "period": period,
                           "weighting": weighting, "small": posts < SMALL_N,
                           "inference": inference, "note": note}
        # Structured detail for the report (range, share, comparison), so the page never parses notes.
        for k, v in (extra or {}).items():
            check(k not in self.items[key], f"figure '{key}': extra field '{k}' does not overwrite a main field")
            self.items[key][k] = round(v, 3) if isinstance(v, float) else v

    def add_count(self, key, n, period, note=""):
        """An exact count of posts (no score), allowed below MIN_N because a small count is itself
        the finding (for example, how rarely a group is named). Never used for a median or share."""
        check(key not in self.items, f"figure '{key}' is only set once")
        check(isinstance(n, int) and n >= 0, f"count '{key}' is a whole number of posts")
        self.items[key] = {"value": n, "posts": n, "period": period, "weighting": "count, weight 1",
                           "kind": "count", "small": n < SMALL_N, "inference": False, "note": note}

    def save(self, path="figures.json"):
        with open(path, "w") as f:
            json.dump(self.items, f, indent=2, ensure_ascii=False)
        log(f"wrote {len(self.items)} figures to {path}")


def summarise_groups(df, weight, label, coalition):
    """For each group addressed: posts, share of all posts, median score with range, and the
    theme and register that most often come with it.

    A post can address several groups, so shares do not add to 100; instead it checks that
    every group count is at most the posts that address any group, and that those are counted
    once each. Groups under MIN_N posts are refused and listed (that absence is itself a result).
    """
    d = df[df[weight] > 0]
    total_w = d[weight].sum()
    any_group = d["group_names"].str.len() > 0
    all_low, all_high = median_range(d["eng_score"], d[weight])
    rows, refused = [], []
    for g in sorted({x for gs in d["group_names"] for x in gs}):
        sub = d[d["group_names"].apply(lambda gs: g in gs)]
        check(len(sub) <= any_group.sum(), f"{label}: {g} count is within posts addressing any group")
        if len(sub) < MIN_N:
            refused.append(f"{g} ({len(sub)})")
            continue
        low, high = median_range(sub["eng_score"], sub[weight])
        th = sub.groupby("theme")[weight].sum().sort_values(ascending=False)
        rg = sub.groupby("register")[weight].sum().sort_values(ascending=False)
        rows.append({"group": g, "coalition": coalition.get(g, "?"), "posts": len(sub),
                     "share_pct": 100 * sub[weight].sum() / total_w,
                     "median_score": weighted_median(sub["eng_score"], sub[weight]),
                     "range_low": low, "range_high": high,
                     "top_theme": th.index[0], "top_theme_pct": 100 * th.iloc[0] / th.sum(),
                     "top_register": rg.index[0], "top_register_pct": 100 * rg.iloc[0] / rg.sum()})
    check(all(c != "?" for c in [r["coalition"] for r in rows]), f"{label}: every group has a coalition label")
    if refused:
        print(f"  {label}: refused (under {MIN_N} posts): " + ", ".join(refused))
    t = pd.DataFrame(rows).sort_values("median_score", ascending=False).reset_index(drop=True)
    t["small"] = t["posts"] < SMALL_N
    t["vs_all"] = np.where(t["range_low"] > all_high, "above",
                           np.where(t["range_high"] < all_low, "below", "no clear difference"))
    t.attrs["any_group_posts"] = int(any_group.sum())
    t.attrs["any_group_share"] = 100 * d.loc[any_group, weight].sum() / total_w
    t.attrs["refused"] = refused
    return t
