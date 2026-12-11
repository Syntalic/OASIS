# Catalog answer key

Which vendor calls in the four-catalog index (Treg, Orthogonal, Monid, Alexandria) do each eval task, and a
scorer for `oasis_discover` against that answer key. The older eval sets (`eval/queries.json` and others)
expect endpoints from the retired crawl, none of which is in the catalog index, so they can no longer score
endpoint picks.

| File | What |
|------|------|
| `queries.json` | 345 tasks: the 42 asks of the results page, 145 from `eval/queries.json` (up to 3 per old category, plus 8 asks whose category the rebuilt list dropped, to see what discover shows when nothing fits), and every task of `messy-queries.json`, `heldout-queries.json` and `multi-label-queries.json`. `split` is `dev` (the results page's asks, and about half the rest by a hash of the id) or `test`: tune on dev, report both. |
| `labels.jsonl` | One line per (task, vendor call) Jev judged: `does_task`, the probability that the call returns the data or performs the action the task asks for (and covers any site, vendor, country or league the task names); `general`, the probability that it serves any subject of that kind rather than one site or region the task does not name. Keyed by the question version and the exact text Jev saw. |
| `label.py` | Asks Jev for every pair not yet judged (`uv run python eval/catalog/label.py <pairs.jsonl> --budget 3`). |
| `spot-check.md` | A hand check of Jev's labels, and the threshold it supports. |
| `rerank-check.md` | A blind hand check of the Jev rerank on the test half. |

## How the candidates were chosen

Jev judges only the calls in each task's pool (`node scripts/eval-catalog.mjs pools`): the 40 calls nearest
the task by text, discover's own 12, the hybrid search's endpoint hits, and the 10 nearest calls bound to the
categories the old eval expected (about 50 calls per task). A call outside the pool is unjudged, not wrong:
`run` counts the unjudged results it shows and writes them to `dist/eval-catalog/unjudged.jsonl`, so a
ranking change that surfaces new calls can be judged before its score is trusted.

## Scoring

```bash
set -a; . ./.env; set +a                     # GOOGLE_API_KEY: discover embeds each task
node scripts/eval-catalog.mjs run --split dev --save /tmp/base.json
OASIS_ARM_FLOOR=0.05 node scripts/eval-catalog.mjs run --split dev --compare /tmp/base.json
uv run python eval/catalog/label.py dist/eval-catalog/unjudged.jsonl   # judge what the change newly shows
```

A call counts as doing the task when `does_task` is at least 0.5 (the cutoff the hand check supports); under 0.3 it does not; between, it is
unsure (half credit in nDCG, no credit elsewhere). Over the tasks that have at least one call doing them
(answerable): **P@1** (the first result does it), **Hit@3**, **MRR** and **nDCG** over the results shown.
Over everything shown: **good_share** and **junk_share** (results that do not do the task). For tasks no
judged call does, **shown_when_no_answer** is how many results discover still listed.

## Results (2026-12-11)

16,348 labels from Jev (question version 2), $0.48. 37 of the 345 tasks have no call that does them; most
are hosting, git, WHOIS, PDF tables, translation chains and Alibaba Cloud product names.

Discover at `limit` 6, before the ranking changes (`base`) and with the defaults now in `mcp/tools.mjs`:

| split | setting | P@1 | Hit@3 | MRR | nDCG | good_share | junk_share |
|---|---|---|---|---|---|---|---|
| dev (186 answerable) | base | 0.742 | 0.876 | 0.808 | 0.650 | 0.457 | 0.458 |
| dev | new defaults | 0.758 | 0.876 | 0.816 | 0.658 | 0.516 | 0.407 |
| test (122 answerable) | base | 0.705 | 0.828 | 0.774 | 0.628 | 0.389 | 0.549 |
| test | new defaults | 0.721 | 0.820 | 0.779 | 0.638 | 0.423 | 0.510 |

The new defaults: names in the query (+0.03 for the named vendor, +0.01 for a listing that mentions the name,
−0.03 for a different country or sport, −0.01 for a country the task does not name), up to 2 calls per vendor
when the second scores within 0.02 of the first, and a floor that drops results more than 0.05 below the
first. The floor does most of the good: it cuts junk without losing any first-place hits.

What did not work. A `coverage: "thin"` flag for short lists marked 13 tasks that had an answer and none of
the 14 that had none: the first result's score is no different for tasks no listed API does (median 0.711)
than for the rest (0.726). A tighter floor cuts good results almost as fast as junk (0.03 drops 44% of
junk and 29% of good results).

What limits the score. Of the 48 dev tasks whose first result is wrong but which some listed call does, the
right call is 2nd or 3rd by text closeness in 20, 4th to 12th in 14, and further down in 14. Reordering the
top dozen would fix most of the first group; the name and slot rules above fix only a few.

### Rerank with Jev

With `AI_GATEWAY_API_KEY` set, discover asks Jev the key's own question about its 25 nearest calls
(`mcp/rerank.mjs`), orders by the answer and leaves out calls under 0.3. On the key:

| split | setting | P@1 | Hit@3 | nDCG | good_share | junk_share | median ms |
|---|---|---|---|---|---|---|---|
| dev | no rerank | 0.753 | 0.876 | 0.657 | 0.516 | 0.407 | 307 |
| dev | rerank 25 | 0.957 | 0.962 | 0.907 | 0.770 | 0.123 | 320 |
| test | no rerank | 0.730 | 0.820 | 0.639 | 0.423 | 0.510 | 282 |
| test | rerank 25 | 0.967 | 0.975 | 0.901 | 0.681 | 0.209 | 373 |

These numbers are inflated: the key is Jev's labels, so Jev's order matches it by construction. The check
that does not use Jev is `rerank-check.md`. On the 78 test tasks whose first result changed, a blind hand
check found the new first result does the task 55 times against 41 before: about 14 more right answers in
145 tasks, not the 29 the key credits.

Discover caps rerank spend at $1 an hour per process (`OASIS_RERANK_MAX_USD_HOUR`); raise it for a long sweep,
or later settings silently fall back to the vector order. The rerank costs about $0.0006 a query and adds about 0.3 s (25 requests in parallel; the "rerank" rows
above reused cached query embeddings, so add about 0.25 s for a new query). When no call reaches 0.5,
discover keeps the vector order and returns a `note`; that happened on 22 of the 23 test tasks the key
has no answer for, and on 3 others (scanned invoices and receipts, a meeting decline), which no listed
API does well either.

## Limits

Jev's labels are a model's reading of short catalog descriptions, not a test of the APIs. The hand check in
`spot-check.md` measures how often they agree with a person. The pools come from the current retrieval, so a
call that neither text closeness nor the categories reach is never judged; a missing API (no PDF table
extraction in any catalog) shows as a task with no answer, which is the point of `shown_when_no_answer`.
