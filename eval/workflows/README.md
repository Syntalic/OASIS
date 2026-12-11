# Workflow recipes: blind matching battery

`blind-battery.json` holds 229 requests for scoring which recipe (`ontology/workflows/*.yaml`), if any,
`oasis_discover` returns in `recommended_workflows`. An agent wrote them from each recipe's one-line goal
only, never its aliases or steps, so the aliases cannot have been fitted to them.

| kind | n | expect |
|---|---|---|
| positive | 126 | the recipe (6 for each of 21) |
| single_step | 47 | none: one piece of a recipe ("NVDA price", "decode this VIN") |
| confusable | 34 | the right one of two near recipes (32), or none (2) |
| out_of_scope | 22 | none: unrelated asks, some sharing words ("draft a resignation letter") |

```bash
set -a; . ./.env; set +a                               # GOOGLE_API_KEY (query embeddings)
node scripts/eval-workflows.mjs                        # with AI_GATEWAY_API_KEY: the Jev gate
OASIS_RERANK=0 node scripts/eval-workflows.mjs         # the cosine gate alone
```

## Results (2026-12-11)

"Wanted" counts positives plus confusables that name a recipe in the build; "unwanted" counts every request
that expects none.

| build | gate | wanted, right recipe | unwanted, silent | fired, right |
|---|---|---|---|---|
| 8 recipes (before) | cosine ≥ 0.68 | 39 / 61 | 70 / 71 | 39 / 40 |
| 21 recipes | cosine ≥ 0.68 | 109 / 158 | 69 / 71 | 109 / 112 |
| 21 recipes | Jev | **157 / 158** | **70 / 71** | **157 / 158** |

The cosine gate misses plain requests whose wording sits far from the recipe's ("plan a 5 day trip to Tokyo
from SFO in March: flights, hotel, weather, things to do" scored under 0.68). The Jev gate reads the nearest
three recipes above 0.55 and asks whether the user wants the whole plan
(`mcp/jev-fits-recipe.json`); it costs about $0.00005 a request. Its two errors: a vetting request for
Rippling ("registered, sanctions, sued") it scored 0.39 for company due diligence, and "how do i tell if a
crypto token is a rug pull", a how-to question it sent to token due diligence (0.62).

## Step resolution

`scripts/build-workflows.mjs` runs discover on each step's `do` text and keeps the calls Jev judges to do
it (fit ≥ 0.5) as the step's candidates; at serve time the step takes the candidate with the highest fit plus
closeness to the request, plus the platform the user named. Before, a step took the nearest call bound to its
intent, which after the catalog switch gave, for example, a campsite listing for "host the site", a brand-data
prefetch for "check the email is deliverable" and a campaign-recipient list for "send the email". One step
has no call in any catalog and is served with a note: hosting a website (`workflow.publish_website`).
