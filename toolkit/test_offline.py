"""
test_offline.py - tests the classifier without spending anything.

Starts a fake API server on this machine that answers like the Claude API,
including some deliberately bad answers, then runs classify.py against it
and agree.py on the result. Checks that:
  - the request the SDK builds is accepted and parsed;
  - quotes not in the post, group tags without a cue word, and sarcasm
    without evidence are caught;
  - a post the model skips is retried once on its own;
  - agree.py runs on the output.

Run:  python3 test_offline.py
"""
import json
import os
import random
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import classify  # noqa: E402

CB = classify.CODEBOOK
random.seed(1)
seen_requests = []


def fake_answer(post):
    """A plausible answer, broken on purpose for some posts."""
    pid, text = post["id"], post["text"]
    a = {"id": pid, "theme": random.choice(list(CB["theme"]["values"])), "theme_2": None,
         "target_type": "democrat", "target_name": "Someone", "stance": "attack",
         "register": random.choice(list(CB["register"]["values"])), "register_2": None,
         "sarcasm": "no", "sarcasm_quote": None, "call_to_action": "none", "groups": [], "repost_source": None}
    n = int(pid.split("_")[1]) % 5
    if n == 0:   # sarcasm with a made-up quote -> should become unclear
        a["sarcasm"], a["sarcasm_quote"] = "yes", "words that are not in the post"
    if n == 1:   # group with a quote not in the post -> dropped
        a["groups"] = [{"group": "farmers", "quote": "our great farmers love this"}]
    if n == 2:   # group with a real quote but no cue word -> dropped
        a["groups"] = [{"group": "workers", "quote": text[:12]}]
    if n == 3:   # no target but a stance -> stance set to na
        a["target_type"], a["stance"] = "none", "attack"
    return a


class Fake(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen_requests.append(body)
        posts = json.loads(body["messages"][0]["content"].split("\n", 1)[1])
        answers = [fake_answer(p) for p in posts]
        if len(posts) > 1:
            answers = answers[1:]  # skip the first post, to test the retry
        msg = {"id": "msg_test", "type": "message", "role": "assistant", "model": body["model"],
               "content": [{"type": "text", "text": json.dumps({"posts": answers})}],
               "stop_reason": "end_turn", "stop_sequence": None,
               "usage": {"input_tokens": 1000, "output_tokens": 300,
                         "cache_read_input_tokens": 800, "cache_creation_input_tokens": 0}}
        data = json.dumps(msg).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def main():
    server = HTTPServer(("127.0.0.1", 8765), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env = {**os.environ, "ANTHROPIC_API_KEY": "test-key-not-real", "ANTHROPIC_BASE_URL": "http://127.0.0.1:8765"}
    out = os.path.join(HERE, "test_tags.jsonl")
    if os.path.exists(out):
        os.remove(out)
    subprocess.run([sys.executable, os.path.join(HERE, "classify.py"), "posts_clean.csv", "--ids", "sample_key.csv",
                    "--model", "test-model", "--out", out, "--batch-size", "10"], check=True, env=env, cwd=HERE)

    rows = [json.loads(line) for line in open(out)]
    df = pd.DataFrame(rows)
    req = seen_requests[0]
    assert "tool_choice" not in req, "forced tool_choice sent: Sonnet 5.5 and Opus 5.5 reject it"
    assert req["output_config"]["format"]["type"] == "json_schema", "structured output schema not sent"
    assert req["output_config"]["effort"] == "low", "effort not sent"
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"}, "prompt caching not set"
    assert len(df) == 200 and df["post_id"].nunique() == 200, f"expected 200 unique posts, got {len(df)}"
    assert not df.get("failed", pd.Series(dtype=bool)).fillna(False).any(), "a post failed"
    probs = df["problems"].map(lambda p: " | ".join(p))
    n = df["post_id"].str.split("_").str[1].astype(int) % 5
    assert (df.loc[n == 0, "sarcasm"] == "unclear").all(), "made-up sarcasm quote not caught"
    assert df.loc[n == 1, "groups"].map(len).eq(0).all(), "quote not in post not caught"
    assert df.loc[n == 2, "groups"].map(len).eq(0).all(), "group without cue word not caught"
    assert (df.loc[n == 3, "stance"] == "na").all(), "stance with no target not fixed"
    print(f"\nAll checks passed. {len(seen_requests)} fake API calls "
          f"(20 batches plus one retry per skipped post). Problems caught: {probs.ne('').sum()}")

    # fake hand labels: copy the model's answers and change some, so agree.py has something to find
    hand = df[["post_id"] + classify.SINGLE_TAGS].copy()
    hand["groups"] = ""
    hand.loc[hand.index[:30], "theme"] = "other_unclear"
    hand = hand.merge(pd.read_csv(os.path.join(HERE, "labelling_sample.csv"))[["post_id", "platform", "text"]], on="post_id")
    hand.to_csv(os.path.join(HERE, "test_hand.csv"), index=False)
    subprocess.run([sys.executable, os.path.join(HERE, "agree.py"), "test_hand.csv", out, "--key", "sample_key.csv"],
                   check=True, cwd=HERE)
    server.shutdown()


if __name__ == "__main__":
    main()
