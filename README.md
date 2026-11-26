# Knox Post Classifier

A tool that reads political social media posts and tags what each one does, against a fixed codebook. Every answer is checked in code, and the tags are tested against hand labels before any result is used.

Built for a Knox report for the Atlantic Data Institute on how Donald Trump uses social media (Twitter 2009 to 2021, Truth Social 2022 to April 2026). The report is in `docs/` and served as the live page.

## The four parts

| Part | Files | What it does |
| --- | --- | --- |
| 1. Codebook | `toolkit/codebook.json` | The one definition of every tag: theme, target, stance, register (tone), sarcasm, call to action, groups addressed, repost source. The prompt, the checks and the labelling sheet all read this file. |
| 2. Classifier | `toolkit/classify.py`, `toolkit/agent_tag.py` | Sends posts to Claude in batches. Answers must fit a schema built from the codebook; every quote given as evidence must appear in the post; a group tag needs one of that group's cue words; a failed answer is retried once, then logged, never guessed. A stopped run resumes. `agent_tag.py` is a second route through Claude Code agents, with the same instructions and checks. |
| 3. Test | `toolkit/agree.py`, `toolkit/sample.py` | Agreement and kappa per tag against hand labels, with every disagreement written to a file. Used to compare three models on 250 hand-labelled posts before choosing one. |
| 4. Guarded analysis | `toolkit/analyse.py`, `toolkit/guards.py` | Every step ends in checks, and a failed check stops the run before anything is written. Known figures are pinned; groups under 30 posts are refused; one cell per table is recomputed a second way from the raw files. Numbers reach the report only through `figures.json`. |

Also: `toolkit/clean.py` (the cleaning decisions for the two supplied files) and `toolkit/test_offline.py` (runs the classifier against a fake API with planted bad answers, at no cost).

## Using it for something else

Only one line of the classifier's instructions names Trump; everything else comes from the codebook. For a new use:

1. Write a cleaning step that produces six columns: `post_id`, `platform`, `date`, `is_repost`, `is_quote`, `text_for_tagging`.
2. Write a codebook for the new question.
3. Hand-label about 250 posts and run `agree.py`, so the tags are tested before anyone relies on them. Accuracy on this codebook does not carry over to a new one.
4. Adapt the analysis steps in `analyse.py`, which are written for this case.

## Running it

```
pip3 install pandas numpy ftfy anthropic openpyxl
export ANTHROPIC_API_KEY="your key"   # environment variable only; never in a file

python3 toolkit/test_offline.py                      # no cost: proves the checks work
python3 toolkit/classify.py posts_clean.csv --ids ids.csv --model claude-opus-5-5 --out tags.jsonl
python3 toolkit/agree.py hand_labels.xlsx tags.jsonl --key sample_key.csv
```

## Data

The supplied data files, the cleaned posts and the tag outputs are **not** in this repository. The page's own data (`docs/data.js`, `docs/posts.js`) is the summary needed to draw the report.

## How AI was used

Claude (Opus 5.5) tagged the posts, through the API and through Claude Code agents. Claude Code also helped write this code and build the page. The codebook, the hand labels, the model choice and the checks on every figure were decided and reviewed by hand.
