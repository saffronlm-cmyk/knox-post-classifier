"""
agent_tag.py - tags posts with Claude Code agents instead of the paid API.

The same model (Opus 5.5, low effort) gets the same instructions and the
same posts as classify.py sends. Only the route differs: each batch is
written to a file, an agent reads it and writes its answer to a file, and
this script checks the answer exactly as classify.py does.

  prep:    writes the instructions and the batch files for a set of posts.
  collect: checks every answer file and appends good answers to a .jsonl.

What stands in for structured outputs: the API refused to let the model write
anything outside the schema. Here, an answer that does not fit the schema
(output_schema() in classify.py) is thrown away and its posts go into a retry
batch. Answers that fit then go through validate(), unchanged from classify.py.

Run from this folder:
  python3 agent_tag.py prep pilot --ids sample_key.csv retest_50/sample_key.csv
  python3 agent_tag.py collect pilot --out tags_agent_pilot.jsonl
  (collect again after a retry batch is answered; done posts are skipped)
"""
import argparse
import glob
import json
import os
import sys

import jsonschema
import pandas as pd

from classify import build_instructions, output_schema, validate

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_LABEL = "claude-opus-5-5 (Claude Code agent, low effort)"

ANSWER_NOTE = """

How to answer:
Write your answer as one JSON object to the answer file you are given, and nothing else in that file.
It must fit this JSON schema exactly (every field present, no extra fields, values only from the lists):
"""


def load_posts(ids):
    """The same post fields classify.py sends, for the given post_ids, in a fixed order."""
    df = pd.read_csv(os.path.join(HERE, "posts_clean.csv"), low_memory=False)
    df = df[df["to_tag"] & ~df["is_repost"]]  # as classify.py: only own posts with words to tag
    df = df[df["post_id"].isin(ids)]
    df = df.assign(date=pd.to_datetime(df["created_at"], format="ISO8601").dt.strftime("%Y-%m-%d"),
                   text=df["text_for_tagging"]).sort_values("post_id")
    return df[["post_id", "platform", "date", "is_repost", "is_quote", "text"]].to_dict("records")


def payload(p):
    return {"id": p["post_id"], "platform": p["platform"], "date": p["date"],
            "is_repost": bool(p["is_repost"]), "quotes_another_account": bool(p["is_quote"]),
            "text": p["text"]}


def write_batches(folder, posts, size, prefix="batch", start=0):
    n = start
    for i in range(0, len(posts), size):
        n += 1
        with open(os.path.join(folder, f"{prefix}_{n:03d}.json"), "w") as f:
            json.dump([payload(p) for p in posts[i:i + size]], f, ensure_ascii=False, indent=1)
    return n


def prep(args):
    folder = os.path.join(HERE, "agent_run", args.name)
    os.makedirs(folder, exist_ok=True)
    ids = pd.concat([pd.read_csv(f)["post_id"] for f in args.ids]).drop_duplicates()
    posts = load_posts(set(ids))
    # posts already in an earlier batch file of this folder are not sent again
    old = sorted(f for f in glob.glob(os.path.join(folder, "batch_*.json")) if "answer" not in f)
    sent = {p["id"] for f in old for p in json.load(open(f))}
    posts = [p for p in posts if p["post_id"] not in sent]
    with open(os.path.join(folder, "instructions.txt"), "w") as f:
        f.write(build_instructions() + ANSWER_NOTE + json.dumps(output_schema()))
    n = write_batches(folder, posts, args.batch_size, start=len(old)) - len(old)
    print(f"{len(posts):,} new posts in {n} batches of up to {args.batch_size}, in agent_run/{args.name}/")


def collect(args):
    folder = os.path.join(HERE, "agent_run", args.name)
    schema = output_schema()
    df = pd.read_csv(os.path.join(HERE, "posts_clean.csv"), low_memory=False)
    taggable = set(df.loc[df["to_tag"] & ~df["is_repost"], "post_id"])  # anything else is skipped
    done = set()
    if os.path.exists(args.out):
        done = {json.loads(l)["post_id"] for l in open(args.out) if l.strip()}
    kept, problems, missing_posts = 0, 0, []
    with open(args.out, "a") as out:
        for batch_file in sorted(glob.glob(os.path.join(folder, "*batch_*.json"))):
            if "answer" in os.path.basename(batch_file):
                continue
            posts = {p["id"]: p for p in json.load(open(batch_file))}
            todo = [i for i in posts if i not in done and i in taggable]
            if not todo:
                continue
            answer_file = batch_file.replace(".json", "_answer.json")
            answers = {}
            try:
                ans = json.load(open(answer_file))
                jsonschema.validate(ans, schema)  # the structured-outputs check
                answers = {str(a["id"]): a for a in ans["posts"]}
            except FileNotFoundError:  # not answered yet (e.g. usage ran out): left for later, not retried
                print(f"  no answer yet: {os.path.basename(answer_file)}")
                continue
            except Exception as e:
                print(f"  {os.path.basename(answer_file)} thrown away: {str(e)[:120]}")
            for i in todo:
                if i not in answers:
                    missing_posts.append(posts[i])
                    continue
                p = posts[i]
                clean, probs = validate(answers[i], {"text": p["text"], "is_repost": p["is_repost"]})
                out.write(json.dumps({"post_id": i, "model": MODEL_LABEL, **clean, "problems": probs},
                                     ensure_ascii=False) + "\n")
                done.add(i)
                kept += 1
                problems += bool(probs)
    print(f"{kept:,} answers kept ({problems} had problems fixed or dropped); {len(done):,} done in total")
    if missing_posts:
        # posts with no good answer go into retry batches (as classify.py retries once)
        rows = [{"post_id": p["id"], "platform": p["platform"], "date": p["date"],
                 "is_repost": p["is_repost"], "is_quote": p["quotes_another_account"], "text": p["text"]}
                for p in missing_posts]
        n_old = len({os.path.basename(f).split("_")[0] for f in glob.glob(os.path.join(folder, "retry*_batch_*.json"))})
        n = write_batches(folder, rows, args.batch_size, prefix=f"retry{n_old + 1}_batch")
        print(f"{len(missing_posts):,} posts still need an answer: written to {n} retry batch file(s)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["prep", "collect"])
    ap.add_argument("name", help="a folder name under agent_run/, e.g. pilot or second_term")
    ap.add_argument("--ids", nargs="+", help="prep: CSV file(s) with a post_id column")
    ap.add_argument("--out", help="collect: .jsonl to append good answers to")
    ap.add_argument("--batch-size", type=int, default=125)
    a = ap.parse_args()
    if a.step == "prep" and not a.ids:
        sys.exit("prep needs --ids")
    if a.step == "collect" and not a.out:
        sys.exit("collect needs --out")
    prep(a) if a.step == "prep" else collect(a)
