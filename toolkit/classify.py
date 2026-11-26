"""
classify.py - tags posts with the Claude API, using the definitions in codebook.json.

How it works, in order:
  1. Builds the instructions for the model from codebook.json (so the
     definitions live in one place).
  2. Sends posts in small batches. The model must answer in a fixed JSON
     shape (structured outputs: the API only lets it write JSON that fits
     the schema), so every tag comes from the closed lists in the codebook.
  3. Checks every answer in code before keeping it (see validate()):
     - every quote the model gives as evidence must really be in the post;
     - a group tag needs a quote containing one of that group's cue words;
     - identity groups need the group named, never implied;
     - a missing or broken answer is retried once, then logged as failed.
  4. Appends each checked answer to a .jsonl file as it goes, so a stopped
     run picks up where it left off.

Your API key is read from the ANTHROPIC_API_KEY environment variable,
never from this file.

Examples:
  # the 200 hand-labelled posts, with two models, to compare them
  python3 classify.py posts_clean.csv --ids sample_key.csv --model claude-sonnet-5-5 --out tags_sonnet_200.jsonl
  python3 classify.py posts_clean.csv --ids sample_key.csv --model claude-opus-5-5 --out tags_opus_200.jsonl
  # a 500-post trial run, then the full run
  python3 classify.py posts_clean.csv --limit 500 --model claude-sonnet-5-5 --out tags_trial.jsonl
  python3 classify.py posts_clean.csv --model claude-sonnet-5-5 --out tags_full.jsonl
"""
import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

CODEBOOK = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "codebook.json")))
SINGLE_TAGS = ["theme", "target_type", "stance", "register", "sarcasm", "call_to_action"]


# ---------------------------------------------------------------- the prompt

def build_instructions():
    """The model's instructions, written out from the codebook."""
    lines = [
        "You tag social media posts by Donald Trump for a research report.",
        "Describe what each post does. Do not judge whether it is fair, true or good.",
        "",
        "Rules:",
        "- Judge the words of the post only, not what you know happened later.",
        "- Tag what the post does, not the words it uses. 'Thank you' is a cue, never a rule:",
        "  a sarcastic thanks is combative or humour, not warmth.",
        "- Use the 'unclear' or 'other_unclear' value rather than guess.",
        "- theme_2 and register_2 are optional; leave them null unless a second one is clearly there.",
        "- If there is no target, target_type is 'none', target_name is null and stance is 'na'.",
        "- target_name: the main person or body targeted, in a plain form (\"Hillary Clinton\", not a nickname).",
        "- sarcasm 'yes' needs sarcasm_quote: the exact words, copied from the post, that show it.",
        "- Some posts quote another account ('\"@user: ...' or a shared link with a comment).",
        "  Tag what the post as shared conveys. For reposts (is_repost true) also give repost_source.",
        "- Answer with one item in 'posts' for every post you are given, using its id, in any order.",
        "",
    ]
    for tag in SINGLE_TAGS:
        lines.append(f"{tag}:")
        for k, v in CODEBOOK[tag]["values"].items():
            lines.append(f"  {k}: {v}")
        for rule in CODEBOOK[tag].get("rules", []):  # tie-break rules for this tag, if any
            lines.append(f"  Rule: {rule}")
        lines.append("")
    g = CODEBOOK["groups_addressed"]
    lines.append("groups: a list of {group, quote}. The quote is the exact words from the post that justify the group.")
    for rule in g.get("rules", []):
        lines.append(f"  Rule: {rule}")
    lines.append("  Identity groups: tag ONLY if the post names the group with one of these words. Never infer them.")
    for name, words in g["identity_groups"].items():
        if not name.startswith("_"):
            lines.append(f"    {name}: {', '.join(words)}")
    lines.append("  Role groups: may be implied, but only from these cue words. Nothing else counts.")
    for name, words in g["role_groups"].items():
        if not name.startswith("_"):
            lines.append(f"    {name}: {', '.join(words)}")
    lines.append("  If no group applies, give an empty list.")
    lines.append("")
    lines.append("repost_source (reposts only, otherwise null):")
    for k, v in CODEBOOK["repost_source"]["values"].items():
        lines.append(f"  {k}: {v}")
    return "\n".join(lines)


def group_names():
    g = CODEBOOK["groups_addressed"]
    return [n for kind in ("identity_groups", "role_groups") for n in g[kind] if not n.startswith("_")]


def output_schema():
    """The fixed JSON shape the model must answer in. Enums come from the codebook."""
    vals = lambda tag: list(CODEBOOK[tag]["values"])
    pick = lambda values: {"type": "string", "enum": values}
    or_null = lambda s: {"anyOf": [s, {"type": "null"}]}  # an optional field: a value or null
    fields = {
        "id": {"type": "string"},
        "theme": pick(vals("theme")),
        "theme_2": or_null(pick(vals("theme"))),
        "target_type": pick(vals("target_type")),
        "target_name": or_null({"type": "string"}),
        "stance": pick(vals("stance")),
        "register": pick(vals("register")),
        "register_2": or_null(pick(vals("register"))),
        "sarcasm": pick(vals("sarcasm")),
        "sarcasm_quote": or_null({"type": "string"}),
        "call_to_action": pick(vals("call_to_action")),
        "groups": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"group": pick(group_names()), "quote": {"type": "string"}},
                "required": ["group", "quote"],
                "additionalProperties": False,
            },
        },
        "repost_source": or_null(pick(vals("repost_source"))),
    }
    item = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
    return {"type": "object", "properties": {"posts": {"type": "array", "items": item}},
            "required": ["posts"], "additionalProperties": False}


# ---------------------------------------------------------------- checking

def norm(s):
    """Lower case, curly quotes made straight, spaces squeezed: for quote matching only."""
    s = (s or "").lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip()


def has_cue(quote, words):
    q = norm(quote)
    return any(re.search(r"\b" + re.escape(w) + r"\b", q) for w in words)


def validate(ans, post):
    """Check one answer against its post. Returns (cleaned answer, list of problems found)."""
    problems = []
    text = norm(post["text"])
    out = {k: ans.get(k) for k in ["theme", "theme_2", "target_type", "target_name", "stance",
                                    "register", "register_2", "sarcasm", "sarcasm_quote",
                                    "call_to_action", "repost_source"]}

    for tag in SINGLE_TAGS:  # the schema should guarantee this; check anyway
        if out[tag] not in CODEBOOK[tag]["values"]:
            problems.append(f"{tag}: value '{out[tag]}' not in codebook")
            out[tag] = None
    if out["theme_2"] == out["theme"]:
        out["theme_2"] = None
    if out["register_2"] == out["register"]:
        out["register_2"] = None

    if out["target_type"] == "none":
        if out["stance"] != "na":
            problems.append("stance given with no target: set to na")
        out["stance"], out["target_name"] = "na", None
    elif out["stance"] == "na":
        problems.append("target given but stance na")

    if out["sarcasm"] == "yes":
        if not out["sarcasm_quote"] or norm(out["sarcasm_quote"]) not in text:
            problems.append("sarcasm quote missing or not in post: sarcasm set to unclear")
            out["sarcasm"], out["sarcasm_quote"] = "unclear", None

    g = CODEBOOK["groups_addressed"]
    cues = {**{k: v for k, v in g["identity_groups"].items() if not k.startswith("_")},
            **{k: v for k, v in g["role_groups"].items() if not k.startswith("_")}}
    kept = []
    for item in ans.get("groups") or []:
        name, quote = item.get("group"), item.get("quote", "")
        if name not in cues:
            problems.append(f"group '{name}' unknown: dropped")
        elif norm(quote) not in text:
            problems.append(f"group '{name}': quote not in post: dropped")
        elif not has_cue(quote, cues[name]):
            problems.append(f"group '{name}': quote has no cue word: dropped")
        elif name not in [k["group"] for k in kept]:
            kept.append({"group": name, "quote": quote})
    out["groups"] = kept

    if not post["is_repost"]:
        out["repost_source"] = None
    return out, problems


# ---------------------------------------------------------------- calling the model

def call_model(client, model, effort, instructions, posts):
    """One API call for a batch of posts. Returns {id: answer} and the token usage."""
    payload = [{"id": p["post_id"], "platform": p["platform"], "date": p["date"],
                "is_repost": bool(p["is_repost"]), "quotes_another_account": bool(p["is_quote"]),
                "text": p["text"]} for p in posts]
    resp = client.messages.create(
        model=model,
        max_tokens=16000,
        system=[{"type": "text", "text": instructions, "cache_control": {"type": "ephemeral"}}],
        output_config={"format": {"type": "json_schema", "schema": output_schema()}, "effort": effort},
        messages=[{"role": "user", "content": "Tag these posts:\n" + json.dumps(payload, ensure_ascii=False)}],
    )
    if resp.stop_reason in ("refusal", "max_tokens"):  # answer missing or cut off: the retry handles it
        raise RuntimeError(f"stopped early: {resp.stop_reason}")
    text = next(b.text for b in resp.content if b.type == "text")  # the JSON answer
    answers = {str(item.get("id")): item for item in json.loads(text).get("posts", [])}
    u = resp.usage
    usage = {"input": u.input_tokens, "output": u.output_tokens,
             "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
             "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}
    return answers, usage


def tag_batch(client, model, effort, instructions, posts, attempt=1):
    """Tags a batch, checks each answer, retries anything missing once on its own."""
    records, usage = [], {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    try:
        answers, u = call_model(client, model, effort, instructions, posts)
        usage = {k: usage[k] + u[k] for k in usage}
    except Exception as e:  # the SDK already retries network errors; this catches the rest
        answers = {}
        print(f"  batch error: {e}", file=sys.stderr)
    missing = []
    for p in posts:
        ans = answers.get(p["post_id"])
        if ans is None:
            missing.append(p)
            continue
        clean, problems = validate(ans, p)
        records.append({"post_id": p["post_id"], "model": model, **clean, "problems": problems})
    if missing and attempt == 1:
        for p in missing:  # one at a time on the retry
            r, u = tag_batch(client, model, effort, instructions, [p], attempt=2)
            records += r
            usage = {k: usage[k] + u[k] for k in usage}
    elif missing:
        records += [{"post_id": p["post_id"], "model": model, "failed": True} for p in missing]
    return records, usage


# ---------------------------------------------------------------- main

def load_posts(args):
    df = pd.read_csv(args.clean_csv, low_memory=False)
    df = df[df["to_tag"]]
    if not args.include_reposts:
        df = df[~df["is_repost"]]
    if args.ids:
        df = df[df["post_id"].isin(pd.read_csv(args.ids)["post_id"])]
    if args.limit:
        df = df.sample(min(args.limit, len(df)), random_state=7)
    df = df.assign(date=pd.to_datetime(df["created_at"], format="ISO8601").dt.strftime("%Y-%m-%d"),
                   text=df["text_for_tagging"])
    return df[["post_id", "platform", "date", "is_repost", "is_quote", "text"]].to_dict("records")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clean_csv")
    ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--effort", default="low", choices=["low", "medium", "high"],
                    help="how much the model thinks before answering; more costs more")
    ap.add_argument("--out", required=True, help=".jsonl file; an existing one is resumed")
    ap.add_argument("--ids", help="CSV with a post_id column: tag only these posts")
    ap.add_argument("--limit", type=int, help="tag a random sample of this many posts")
    ap.add_argument("--include-reposts", action="store_true", help="also tag reposts (amplification set)")
    ap.add_argument("--batch-size", type=int, default=20)
    ap.add_argument("--workers", type=int, default=4, help="batches sent at the same time")
    args = ap.parse_args()

    import anthropic
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY first (see README).")
    client = anthropic.Anthropic(max_retries=5)

    posts = load_posts(args)
    done = set()
    if os.path.exists(args.out):
        with open(args.out) as f:
            done = {json.loads(line)["post_id"] for line in f if line.strip()}
    todo = [p for p in posts if p["post_id"] not in done]
    print(f"{len(posts):,} posts selected, {len(done):,} already done, {len(todo):,} to tag with {args.model} ({args.effort} effort)")

    instructions = build_instructions()
    batches = [todo[i:i + args.batch_size] for i in range(0, len(todo), args.batch_size)]
    totals = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    n_done, n_problems, n_failed, start = 0, 0, 0, time.time()
    with open(args.out, "a") as out, ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(tag_batch, client, args.model, args.effort, instructions, b) for b in batches]
        for fut in as_completed(futures):
            records, usage = fut.result()
            for r in records:
                out.write(json.dumps(r, ensure_ascii=False) + "\n")
                n_failed += r.get("failed", False)
                n_problems += bool(r.get("problems"))
            out.flush()
            totals = {k: totals[k] + usage[k] for k in totals}
            n_done += len(records)
            print(f"  {n_done:,}/{len(todo):,} tagged  ({time.time() - start:.0f}s)", end="\r")
    print()
    summary = {"model": args.model, "effort": args.effort, "tagged": n_done, "failed": n_failed,
               "answers_with_problems_fixed_or_dropped": n_problems, "tokens": totals}
    print(json.dumps(summary, indent=2))
    with open(args.out.replace(".jsonl", "_run_log.json"), "w") as f:
        json.dump(summary, f, indent=2)


if __name__ == "__main__":
    main()
