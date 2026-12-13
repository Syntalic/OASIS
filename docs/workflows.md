# Workflow recipes

A **recipe** is a contributed, data-only plan for a goal no single call serves: "find jobs and research each
employer", "decide what to charge for a new snack". `oasis_discover` returns the matching recipe in
`recommended_workflows` beside the endpoint list, with each step resolved to a call OASIS has judged to do
it. OASIS suggests the route; the agent runs it. Recipes live in [`ontology/workflows/`](../ontology/workflows/)
(27 as of 2026-12-13), one YAML file each, validated against
[`spec/workflow.schema.json`](../spec/workflow.schema.json).

## Writing a recipe

```yaml
id: workflow.cpg_market_research
goal: Research a consumer product category before launching into it — its size and price level, which brands lead it, what shoppers talk about, and which products and brands are emerging
shape: fanout            # chain: each step feeds the next; fanout: several looks at one subject
aliases:                 # phrasings the goal is matched on, as people would ask
  - size up a grocery category before launching a brand
steps:
  - intent: commerce.competitive_landscape     # an existing intent id (ontology/intents/)
    do: Get summary statistics for a product category — number of products, median price and range, promotion rate and top brands
  - intent: social.social_data
    do: Search Reddit posts about a product category to see what shoppers like and complain about
    optional: true       # the plan still works without it
    # gate: require human confirmation before sending   (a rule the agent must honor)
    # tip: Put the brand name in double quotes ...       (how to run the step well, learned live)
produces: A category brief ... The agent writes the brief.
```

- **`do` is the step.** Write it as a task one API call could do, naming what comes back ("Get the price
  tiers of a category's shelf"), not a vendor. The build finds the step's calls from this text.
- **`requires`** (optional) names signals the request itself must carry for the recipe to apply: `place`
  (it names a location) or `community_source` (it names Reddit, Yelp and the like). Use it for recipes that
  only make sense with that piece; there are no per-recipe score thresholds.
- **`tip`** says how to run a step well, and should come from running it. Keep vendors out of it where you
  can ("posting readers are tied to one site"), since the step's call can change between builds.
- Never name an endpoint. Calls churn; the build re-picks them.

Check a recipe with `node dist/cli.js validate-workflow` (schema, intent ids, and chain seams, which only
warn).

## How a step gets its calls (build time)

`pnpm run build:workflows` (`scripts/build-workflows.mjs`, after `build:health`) runs `oasis_discover` on
each step's `do` text and has Jev (TypeSafe's judgment model, through the Vercel AI Gateway) judge whether
each of the nearest calls does the step. Calls judged at fit ≥ 0.5 are kept as the step's candidates, in
`dist/workflows.json`, ordered by:

1. calls a wallet paying over x402 can place first. Treg's own `treg.*` tools need a Treg account, Orthogonal
   refuses x402 payments under $0.001, and a listing a live call found refusing a wallet is in the health
   sidecar's `wallet_refused_ids`;
2. then fit, less 0.01 for each tenfold its price is over the step's cheapest call, so the cheaper of two
   nearly equal calls leads.

A step with no call judged to do it is stored empty and served with a note. `REUSE=1` keeps the judged
candidates of every step whose `do` text is unchanged and judges only new or reworded steps. The build waits
up to 15 s for Jev (`OASIS_RERANK_TIMEOUT_MS`).

## How a request gets a recipe (serve time)

The request is embedded and compared with each recipe's goal and aliases. With `AI_GATEWAY_API_KEY` set, Jev
reads the nearest three recipes above cosine 0.55 whose `requires` the request meets, and the recipe it
judges the request wants (≥ 0.5) is returned; otherwise nothing is. Without the key, a cosine gate of 0.68
decides. Matching is precision-first: a missed recipe costs little, because the endpoints and `next_steps`
are still returned, while a wrong one misleads. Any matching change is scored on the blind battery in
[`eval/workflows/`](../eval/workflows/) before it ships.

Each step then takes the candidate with the highest fit plus closeness to the request, plus a bonus when it
serves a platform the request names, less the price term. Calls a wallet cannot pay go last. Listings the
health gate marks dead are dropped. A provider is not reused across steps unless it is the named platform.
The step shows the call (vendor, price, how to place and pay for it, fit), up to two alternatives, its tip,
and any gate.

## Running recipes live

Run a recipe with real calls before trusting it: the judged fit says what a call does, not whether a wallet
can pay it, whether its call line still works, or what input it really wants. Record each call's outcome in
[`eval/workflows/live-outcomes.json`](../eval/workflows/live-outcomes.json) (`ok`, `blocked`, `dead`,
`rejected_input`, `needs_account`, `x402_refused`, `error`, `call_line_stale`), then run
`pnpm run build:health` and `REUSE=1 pnpm run build:workflows`. Outcomes count for `ttl_days` (30):

- `blocked` or `dead` drops the listing from every plan and result (`dead_endpoint_ids`);
- `needs_account` or `x402_refused` ranks it after the calls a wallet can pay (`wallet_refused_ids`).

What the first live runs found and what changed is in [`eval/workflows/README.md`](../eval/workflows/README.md).

## Switches

| env | default | effect |
|---|---|---|
| `AI_GATEWAY_API_KEY` | unset | Jev matches recipes and vets steps; without it, the cosine gate and stored order |
| `OASIS_WORKFLOW_THRESHOLD` | 0.68 | the cosine gate used without Jev |
| `OASIS_WF_PRICE_WEIGHT` | 0.01 | score lost per tenfold over a step's cheapest call; 0 turns it off |
| `OASIS_HEALTH_GATE` | on | `0` serves dead and wallet-refused listings like any other |
| `OASIS_WF_NO_DEDUP` | off | `1` lets one provider fill several steps |
| `OASIS_RERANK_TIMEOUT_MS` | 3000 (serve), 15000 (build) | how long to wait for Jev |
