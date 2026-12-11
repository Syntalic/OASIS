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

## Mixed catalogs against one catalog (2026-12-11)

`scripts/eval-providers.mjs` asks what each recipe loses if every step must come from one catalog. For each
step's `do` text it takes the 10 nearest calls each catalog sells and has Jev judge them as discover does. A
plan covers a step when one of its calls has fit ≥ 0.5, and a run costs each step's cheapest call that fits.
The mixed plan may take each step from any catalog. It chooses from the same 40 calls, so it is the best those
four lists allow. Results are in `providers.json`. The run cost $0.07 of Jev calls.

```bash
set -a; . ./.env; set +a          # GOOGLE_API_KEY; AI_GATEWAY_API_KEY is needed too
node scripts/eval-providers.mjs eval/workflows/providers.json
```

| plan | steps covered (of 93) | required steps (of 69) | recipes that run end to end (of 21) | mean fit of best call |
|---|---|---|---|---|
| mixed | **92** | **68** | **20** | **0.94** |
| Alexandria only | 83 | 62 | 15 | 0.84 |
| Orthogonal only | 74 | 57 | 13 | 0.77 |
| Treg only | 69 | 51 | 10 | 0.73 |
| Monid only | 69 | 51 | 10 | 0.70 |

The one step nothing covers is hosting a website, so `publish_website` is the only recipe the mixed plan
cannot finish. Sixteen steps are covered by only one catalog:

- Alexandria: VIN decode, vehicle recalls, used-car value, court cases, DNS records, CVEs, domain
  availability, trademarks, analyst ratings, macro indicators, token scam check, wallet sanctions screen,
  coupon codes.
- Treg: business-register check, text sentiment.
- Orthogonal: sending an email.

**Price.** Each row covers only the recipes that catalog can run end to end. It gives one run of each of
them at that catalog's prices, beside the mixed plan's cost for the same recipes.

| catalog | recipes | one run each, that catalog | same recipes, mixed |
|---|---|---|---|
| Treg | 10 | $0.538 | $0.028 |
| Orthogonal | 13 | $0.884 | $0.075 |
| Monid | 10 | $0.200 | $0.040 |
| Alexandria | 15 | $0.261 | $0.086 |

Most of the gap comes from a few steps where a catalog's only fitting call is costly:

- The creator audience check costs $0.48 on Treg and $0.66 on Orthogonal (influencers.club).
- The company identity check costs $0.36 on Orthogonal (didit.me).
- The domain recon step costs $0.12 on Treg (DataForSEO).

Prices are per-call minimums. A usage-priced call with no minimum counts as $0. Alexandria's prices are
Firecrawl credits converted to dollars.

**The plans served today** take each step's top vetted candidate. Of the 21 recipes, 7 can be bought from one
catalog, 11 need two and 3 need three, so the mixed plan can mean an account or wallet at each.
