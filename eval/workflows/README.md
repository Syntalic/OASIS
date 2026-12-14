# Workflow recipes: blind matching battery

`blind-battery.json` holds 286 requests for scoring which recipe (`ontology/workflows/*.yaml`), if any,
`oasis_discover` returns in `recommended_workflows`. The first 229 were written by an agent shown each
recipe's one-line goal only, never its aliases or steps, so the aliases cannot have been fitted to them. The
57 marked `"set": "cpg-2026-12-13"` cover the six consumer-brand recipes; they were written from the goals
before the aliases, but by the agent that then wrote the recipes, so they are less blind.

| kind | n | expect |
|---|---|---|
| positive | 162 | the recipe (6 for each of 27) |
| single_step | 54 | none: one piece of a recipe ("NVDA price", "decode this VIN") |
| confusable | 45 | the right one of two near recipes (43), or none (2) |
| out_of_scope | 25 | none: unrelated asks, some sharing words ("draft a resignation letter") |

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

### Consumer-brand recipes (2026-12-13)

Six recipes for consumer packaged goods brands were added: pricing (`cpg_pricing_strategy`), category research
(`cpg_market_research`), marketing (`cpg_brand_marketing`), finding a manufacturer or co-packer
(`cpg_find_manufacturer`), finding packaging suppliers (`cpg_find_packaging`) and getting onto retail shelves
(`cpg_retail_expansion`); `cpg_competitive_research` gained optional share-of-shelf and share-of-conversation
steps. Their data steps are vetted to a direct provider's shelf and social measures (price tiers, positioning,
promotions, share of shelf and of conversation, creators, attention against shelf); sourcing, contact, ad,
search-keyword and Reddit steps go to calls from the four catalogs.

| build | gate | wanted, right recipe | unwanted, silent | fired, right |
|---|---|---|---|---|
| 27 recipes, first 229 requests | Jev | 157 / 158 | 69 / 71 | 157 / 159 |
| 27 recipes, 57 consumer-brand requests | Jev | 44 / 47 | 10 / 10 | 44 / 46 |

The first draft of the pricing recipe ("price a product against its shelf … and how prices are moving", with
a step comparing one product's price across retailers) took 8 of the first 229's competitive-research
requests, since its goal described a competitive brief too. Its goal now says what it is for, deciding what
to charge, and the cross-retailer step is gone. That left two pricing requests phrased as analysis ("shelf
price ladder, which brands discount most, and recent price moves") going to competitive research, whose plan
also answers them, and a startup map of plant-based dairy going unmatched. One single-step request, "search
remote product designer jobs", now gets job search (Jev 0.52, just over the bar); the job search steps did
not change (tips are not in the judge's prompt), so it is a borderline judgment. The run cost $0.017 of Jev
calls.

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

## Running recipes live (2026-12-13)

Four recipes were run end to end with real paid calls: used car check, domain security recon, brand
monitoring and job search; then the seven consumer-brand recipes. What each call did is in
`live-outcomes.json`, one entry per call (the responses are not kept). Three runs on the same day: $1.11 from
the wallet and Monid in all, plus 132 Firecrawl credits.

- **Run 1** (three recipes) found a provider that blocks automated calls (whois.com on Alexandria), a catalog
  schema that sends the wrong body (DataForSEO on Treg takes an array of tasks), plans that picked a call 36x
  the price of an equally fitting one, and steps whose calls work only when run a certain way.
- **Run 2** (all four, after the fixes below) found three ways a listed wallet payment fails: Treg's own
  `treg.*` tools need a Treg account; some vendor tools on Treg run only on a team's own key; Orthogonal's
  x402 refuses prices under $0.001 (`amount_too_low`), which 221 of its listings are. It also found that some
  Monid call lines are stale: Monid renamed context.dev and other providers, and a free `monid inspect` of each
  of the catalog's 36 Monid providers found 10 whose first call line fails (at least 34 of 768 lines are
  certainly stale). The research pipeline's Monid snapshot was rechecked the same day (below).
- **Run 3** (the seven consumer-brand recipes, for a made-up prebiotic soda brand; $0.46 from the wallet,
  $0.03 from Monid, 50 Firecrawl credits) ran 40 calls. Syntalic answered every step it was served, but its
  soda shelf is thin: share of shelf and the shelf-against-buzz gap came back as counts only, tactics answer at
  the parent shelf, and price history needs a product id. The one-call-per-provider rule displaced Syntalic
  from two steps it fit best, once serving a Swedish price site for a US brand's price history (open). Company
  enrich (Datagma) was right 0 of 3 times (a namesake company, two not found) and people search (crawl4ai) came
  back empty 3 times; the step's listed alternatives (companyenrich, icypeas) answered each time. One
  work-email call (fiber.ai on Orthogonal) charged twice and never answered. Ahrefs on Monid bills its listed
  price per row returned. The packaging recipe had no step that finds a person before the email step.

What changed:

| finding | change |
|---|---|
| a listing that fails for everyone | `scripts/build-health.mjs` reads `live-outcomes.json`; a listing whose latest outcome is `blocked` or `dead`, seen within `ttl_days`, joins `dead_endpoint_ids`, which the gate now applies to catalog listings too |
| DataForSEO's body | `src/ingest/catalogs.ts` makes the body of Treg's 202 DataForSEO POST listings an array of task objects (next index build) |
| what a wallet can pay | `payCaveat` in `src/ingest/catalogs.ts`: `treg.*` tools are `paid_from: ["account"]`; Orthogonal listings under $0.001 carry a note (next index build). A listing whose live call refused a wallet (`needs_account`, `x402_refused`) joins the sidecar's `wallet_refused_ids`. A step ranks all of these after the calls a wallet can pay, at serve time and in the stored order (`walletCannotPay`) |
| price | a step's vetted calls lose 0.01 of score per tenfold over the cheapest (`stepPricePenalties`; an unlisted price counts as the median; `OASIS_WF_PRICE_WEIGHT=0` turns it off). Across the 21 recipes it moved 21 of 93 stored top picks, each a near tie; in the four plans run live it changed two served steps (Reddit and TikTok search) |
| stale Monid call lines | the 114 Monid names without a hosted price were looked up again (free reads): 71 are hosted under a renamed provider or endpoint and now carry the hosted name and price; 43 are not hosted under any name and say so (`.oasis-research/HANDOVER.md`, step 3) |
| a call that charges and never answers | recorded as `dead` (fiber.ai's work email), so the gate drops it until its outcome is older than `ttl_days` |
| a call that works but finds nothing, or the wrong entity | two evidence-only outcomes, `no_data` and `wrong_result`; they do not change ranking |
| the packaging recipe | a people search by job title before the work-email step, as in the manufacturer and retail recipes |
| how to run a step | recipe steps take an optional `tip` (spec/workflow.schema.json), served with the step: quote a multi-word brand on Reddit, list a valuation service's trims first, check `_dmarc` and CAA as well, read entity sentiment rather than whole-text sentiment, expect background tasks; for the consumer-brand recipes, check an enriched company's headquarters against the search (namesakes), ask tactics at the parent shelf, pass a product id to price history, search buyers by the title "buyer", send every keyword in one volume call and cap keyword reports' rows |

`REUSE=1 pnpm run build:workflows` keeps the judged candidates of every step whose `do` text is unchanged
(including a step judged to have no call) and judges only new or reworded steps; a new or changed `tip` needs
no judging. Run `pnpm run build:health` before it, so the stored order sees the latest outcomes. The build
waits up to 15 s for Jev (`OASIS_RERANK_TIMEOUT_MS`), since a slow answer at the 3 s serve-time limit would
store a step's calls unjudged.

One correction to the job search run: the cent-priced salary call was not missing from its step. It is the
fifth of the step's candidates (fit 0.85), behind four that fit a little better (0.89 to 0.96) and cost up to
25 times more. The price term only breaks near ties, so the step's tip now points at the alternatives'
prices instead of retuning the ranking without a battery.
