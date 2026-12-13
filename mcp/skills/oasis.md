---
name: oasis
description: >
  Discover the right PAID HTTP API (x402 / MPP) for a task via the OASIS MCP. Call
  oasis_discover for any "find or use an API that does X" — it returns ranked paid
  endpoints AND a map of what to do next, in one call. On follow-up calls, pass
  `finding` (plain text of what you just learned) to chain across domains.
---

# Using OASIS — paid-API discovery

OASIS maps a natural-language task to the right **paid** HTTP API. One tool does the work —
**`oasis_discover`** — plus three utilities you'll rarely need.

## Which tool

| Need | Tool |
|------|------|
| "Find / use an API that does X" — **and** what to do next | **`oasis_discover`** (start here) |
| Just classify a query → task intents (no endpoint resolution) | `oasis_search` (utility) |
| Read the capability vocabulary, to contribute a service | `oasis_taxonomy` (utility) |
| Validate a contributed intent or binding | `oasis_validate` (utility) |

## oasis_discover — the one call

One call returns a ranked list of paid `endpoints`, one per vendor call, **plus `next_steps`** —
adjacent and cross-domain capabilities to chain into. The endpoints come from four curated catalogs
of paid APIs (Treg, Orthogonal, Monid, Alexandria) and from providers that sell their calls
themselves from a published, priced spec (catalog `direct`). Each result names the `vendor`, the `catalog`
it is shown from, `price_usd` (the smallest charge for one call; `priced_per` when the catalog
charges per item, input or credit), `how` to place the call and `paid_from`:

```json
{ "query": "who owns the domain mycoolstartup.xyz" }
```
→ `endpoints`: [whois lookups…] · `next_steps`: [ip_lookup, company_enrich…] · `matched_capabilities`: [devtools.whois_lookup…]

- **Query in plain language** — the task a person would type.
- The list is pre-ranked; the top few are usually right. Pick by **fit + price + rails**.
- When several catalogs sell the same call, the result shows the **default** listing and
  `listings` with every catalog, its price and its call line. `only_on` names the catalog when
  only one sells it. Pick by what you can pay with (`paid_from`), then price. When one upstream
  endpoint serves several presets (say, a search API with crypto, trials and papers modes), only
  the listings for your job are shown; `other_presets` counts the rest.
- `fit` (0–1, when present) is a model's estimate that the call does your task, and the list is
  ordered by it. Calls it judges do not are left out, so the list can be shorter than you asked
  for. When no call clearly does the task, `note` says so: tell the user rather than force one of
  the nearest.
- Then **call it yourself** (below) — OASIS does not proxy the call.

## The loop — chain a multi-step task

After you call an endpoint and hold a result, call `discover` **again** with `finding` set to plain
text of what you just learned — it extracts what you now hold and folds **cross-domain follow-ups**
into `next_steps`:

```json
{ "query": "research this company", "finding": "registered acme.com for Acme Corp in Austin, TX" }
```
→ `next_steps` now includes leads that consume the `Company` / `Place` you hold (job_search,
person_search, social_data…).

**The flow: discover → call → discover-with-`finding` → synthesize.** Only `query` is needed on the
first call; add `finding` on every follow-up. (Power path: pass typed `entities[]` instead of `finding`.)

## Recipes — `recommended_workflows`

When the request is a goal that takes several calls ("find jobs and research each employer", "price
our new granola against the shelf"), the answer also carries `recommended_workflows`: a recipe, with
each step already resolved to a call judged to do it. Run the steps in order (a `chain` feeds each
step into the next; a `fanout` takes several looks at one subject), then write what `produces` says.

- Each step has a `call`, up to two `alternatives`, and sometimes a `tip` learned from running it live
  (what input it wants, how to tell a good result). Read the tip before calling.
- Compare the alternatives' prices: the first call is the best fit, but a near-equal one can cost
  far less. Some calls are priced per item, input or second (`priced_per`), so the bill grows with
  the request.
- Calls a wallet cannot pay are listed last (an account-only listing, or an x402 charge under the
  $0.001 minimum). If you pay with a wallet, take the first one you can pay.
- Some calls run as a background task: the first call returns a task id and the result comes from
  the provider's task call later.
- An `optional` step can be skipped. A `gate` is a rule: stop and ask the user before that step
  (for example, before sending an email).
- A step with no call says so in its `note`: tell the user rather than force a near miss.

### Which way to branch
1. **One endpoint answered the task?** → done.
2. **Same task, different provider?** → pick another endpoint from the same `endpoints` list.
3. **A different data point to explain the finding?** → `discover` again with `finding` = what you hold.
4. **Several angles needed?** → call the top `next_steps`, then synthesize.

## Calling a paid endpoint

Each listing's `how` is a ready-to-adapt call line (fill in the inputs); `also` lists other ways in.
`paid_from` says who pays:

| Catalog | How | Paid from |
|---------|-----|-----------|
| **Treg** | `GET/POST https://treg.to/call/<id>` with header `X-Treg-Token`, or the `treg` CLI / MCP | `account` (Treg balance), or `wallet`: without a token the same URL answers `402` (x402 / MPP) |
| **Orthogonal** | `https://mono.orthogonal.com/pay/<path>` | `wallet` — x402 or MPP, per `rails` |
| **Monid** | `monid run -p <provider> -e <endpoint> -i '{…}'`; `monid inspect` first is free | `account` (Monid workspace balance) |
| **Alexandria** | Firecrawl's `alexandria_library_read` tool with `{provider, capability, options}` | `credits` (Firecrawl) |
| **direct** | the provider's own URL, as in `how` (`GET <url>?<inputs>` or a JSON body) | `wallet` — x402 or MPP, per `rails` |

For a `wallet` listing, use a payment-capable client (an x402/MPP wallet or SDK, or a paying fetch
bridge) to satisfy the `402`. **`x402`** pays per call via the `X-Payment` header; **`mpp`** via
`X-MPP-Session`. For the request schema, call `oasis_schema` with the listing's `endpoint_id`, or
pass `include_schema: true` to discover. A `note` on a listing is a caveat about placing the call.

## Tips
- Results are pre-ranked, one per vendor call — read the top few; don't over-fetch.
- The hosted instance needs no key; it is rate-limited per IP.
- If `oasis_discover` comes up thin, rephrase the **task**, not the vendor name
  ("compare retail prices for X", not "the BestBuy API").
- `oasis_find` / `oasis_next` / `oasis_resolve` still work as **deprecated aliases**, but prefer
  `oasis_discover` — it returns endpoints *and* next-steps in one call.
