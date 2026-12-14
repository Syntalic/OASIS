# Four-catalog endpoint list

This branch holds the catalog compile. It does not change OASIS ingest, and it has not been merged to `main`.

The file with every endpoint and the schema cells is [step0/endpoints.jsonl](step0/endpoints.jsonl). Counts and notes are in [step0/summary.json](step0/summary.json).

## What this is

OASIS was going to stop crawling CDP Bazaar, mpp.dev, pay.sh, the prior-index x402scan slice, and the old Orthogonal slice. The new base is four catalogs that already curate paid APIs:

| Catalog | What a row is | Rows |
|---|---|---:|
| Treg | One catalog endpoint, `provider.capability` | 4,294 |
| Orthogonal | One priced operation on `mono.orthogonal.com` | 1,860 |
| Monid | One connector operation in the public git repo | 768 |
| Alexandria | One library contract, `/library/<category>/<provider>/<capability>.md` | 9,409 |
| **Total** | | **16,331** |

The goal of the later work is to see who sells the same call at the best price, and which calls exist on only one catalog. That comparison is not in this file.

Each row keeps the identity fields from the first pass (`catalog`, `source`, `endpoint_id`, `method`, `path`, `api_reference`, `catalog_url`, `reference_from`, and for some catalogs `source_file` or `category`) and three schema cells added afterward:

- `input_schema` is what you send, as that catalog published it.
- `output_schema` is a formal response schema, only when the catalog published one.
- `output_example` is an example body, not a JSON Schema.

A null cell means that document did not yield one. Nothing was copied from a different catalog to fill a blank. `schema_match` was not set.

## How each catalog was read

**Treg.** Public catalog, no token. The rollup list is `https://treg.to` endpoints. Input fields and the captured example live on `GET /catalog/endpoints/{id}`, not on the rollup. Where that detail page failed and the rollup already listed inputs, the rollup list was stored and labeled `treg catalog rollup`. Otherwise the detail page wins. Sibling lists on the detail payload were dropped. 76 detail pages returned HTTP 503 (`google-business-profile`, `fetchinio`, `datagma`). 52 of the blank rows are those errors. 24 of the error pages still had a rollup input, so they are not blank. 97 further pages loaded and published neither an input nor an example.

**Orthogonal.** `https://mono.orthogonal.com/openapi.json`. Schemas are inline. There is no `components` section. Input cells are the operation's parameters and request body. 85 operations have neither, so the input cell is empty. The success response has no body on any of the 1,860 operations, so every `output_schema` is empty. Docs URLs came from `https://mono.orthogonal.com/discover/llms.txt`: 1,210 assigned, 4 ambiguous suffixes left blank. The paid `/pay` URLs were not called.

**Monid.** The 768 `endpoint.ts` files in the public connector repo, not a hosted `monid discover` and not `monid run`. Input schemas are the connector Zod, compiled with Zod 4 `toJSONSchema`. 760 became JSON Schema. 3 files did not evaluate (`orbit` search, `pdl` company search, `pdl` person search) and keep the Zod source, marked `zod_source`. 5 files publish no input (Clay query-mode reference, two Saperly lists, Suzanne uploads, Vaquill coverage). 37 connectors publish an output schema. Fixture JSON under `connectors/` was not used as an output schema. Hosted `inspect` was not written onto these rows.

**Alexandria.** Two passes. The first read library Markdown (`## Inputs` and `## Returns`) through the free library shell and was paused at 1,680 contracts. Those parses are not in this file. The Markdown contracts do not contain the request and response JSON. That JSON is on the public agent page, one file per provider:

`https://alexandria.firecrawl.dev/agents/providers/{slug}/openapi.json`

The second pass fetched those files for all 1,080 provider slugs in the row list. For each capability it stored:

- the call (`provider`, `capability`, `options`) and `request_fields` as `input_schema`
- `response_example` as `output_example`

`response_fields` was empty, so `output_schema` is null. 151 examples are empty object trees and are marked `shell: true` (The Companies API company enrich is one). The same provider and capability filed under two categories stays two rows. Both get the same schema. `/library/skills` (253 workflow files) is not in the list.

368 Alexandria rows are empty. 367 of them belong to 40 providers whose OpenAPI URL returns HTTP 404 "Not found", including `fred`, `indeed-com`, `finance-yahoo-com`, `amazon-com`, `zillow-com`, and `youtube`. The full list is `alexandria_openapi_retry.not_found_providers` in `summary.json`. The other blank, `/library/other/firecrawl/report-missing-data.md`, is not a capability in the Firecrawl OpenAPI file.

The first batch left 498 rows across 80 providers on HTTP 403. On 2026-12-09 all 112 providers that had failed (80 on 403, 32 on 404) were requested again, one at a time, 1.5 s apart. 72 of the 403 providers returned their OpenAPI file, which filled 459 rows. The other 8 now return "Not found" (`booking-com`, `expedia-com`, `expedia-co-uk`, `flights-google-com`, `ihg-com`, `ritzcarlton-com`, `youtube`, `youtube-com`). The 32 providers that had returned 404 still return 404. No 403 remains.

The fill used [step0/alex_openapi_cells.py](step0/alex_openapi_cells.py). Run on the cached files, it rebuilt all 8,582 cells of the first pass with no difference, so the new rows match the old ones. One quirk of the first pass is kept: when a provider file has a single capability (no `oneOf`), `call.options` holds the `request_fields` example strings (`"40000"`, `"[]"`). In a `oneOf` file it holds the typed examples (`40000`, `[]`). 32 rows across 18 providers have the string form, all from the first pass. Normalize both if a later step compares `call.options` values.

## What was deliberately not done

No OASIS source file was changed on this branch. No ingest, score, bind, or drop. No `schema_match: same`. No paid `monid run`, no billed `alexandria_library_read`, and no paid call to an Orthogonal 402 URL (unpaid quote requests were approved on 2026-12-10; see Prices).

Prices for the same call on different catalogs are side by side in [step4/calls.jsonl](step4/calls.jsonl) (see "Same call" below). Nothing picks a default listing yet.

An earlier crosswalk, counted in conversation, only stripped punctuation from slugs (1,233 keys, four on all four catalogs). It is replaced by the vendor match in [step2/](step2/), described below.

The working model discussed, and not implemented: a task is the job, a tool is one source's product, a listing is one catalog selling that tool. Bind the tool to the task once. A score may pick a default listing. The other listings stay, because dropping them removes the price comparison and, for Orthogonal, the USDC rail. Do not keep only the highest-scoring listing before binding. Rank stays blocked when the unit differs, a credit has no single dollar value, or the output field list is empty.

## Next

1. ~~Retry the Alexandria providers that returned HTTP 403.~~ Done 2026-12-09: 459 rows filled, and the 368 blanks left all return "Not found" or are not in the OpenAPI file.
2. ~~Map the same vendor across the four catalogs.~~ Done 2026-12-10: [step2/vendors.jsonl](step2/vendors.jsonl), described under "Vendor match" below.
3. ~~Add a price to each listing and normalize it to dollars.~~ Done 2026-12-10: [step3/prices.jsonl](step3/prices.jsonl), described under "Prices" below.
4. ~~Join listings that are the same vendor and the same upstream call.~~ Done 2026-12-10: [step4/calls.jsonl](step4/calls.jsonl), described under "Same call" below.
5. ~~Join different vendors that do the same job, using Treg capability labels as a clue, not as proof.~~ Done 2026-12-10 for labelled calls: [step5/jobs.jsonl](step5/jobs.jsonl), described under "Same job" below. About 1,800 calls of labelled vendors still have no job.
6. ~~Compare response shapes only where both sides have a real schema or example. One sample, or a shell of empty objects, is not `schema_match: same`.~~ Done 2026-12-10 by field names: [step6/](step6/), described under "Response shapes" below. No `schema_match: same` was set.
7. ~~Score a listing on price and on how much of the response it actually documents. Keep every listing. A score may name a default. It may not delete the others.~~ Done 2026-12-10: [step7/](step7/), described under "Scores and defaults" below.
8. Switch OASIS over. Research part done 2026-12-10 and redone 2026-12-11 on the rebuilt category list (104 intents: 25 with no catalog call removed, 16 added for what the catalogs sell): jobs mapped to OASIS's intents in [step8/](step8/), and Jev asked about the 8,416 calls without a job, both described under "OASIS intents" below. The code change is done on branch `feat/catalog-switch` and built locally (2026-12-11); deploy is not done. State under "The switch" below.

## Vendor match (step 2)

[step2/vendors.jsonl](step2/vendors.jsonl) has one line per vendor: the catalog sources that sell it, their row counts and display names, the domains seen, and `basis`, the evidence behind every link. [step2/summary.json](step2/summary.json) has the counts, the name matches that were refused, and the manual decisions. To rerun: `collect_vendor_sources.py` reads the `/tmp/oasis-sources` caches into [step2/vendor_sources.json](step2/vendor_sources.json) (committed, so the caches are not needed again), then `match_vendors.py` reads only that file and `step0/endpoints.jsonl`.

A vendor is whoever runs the call: the row's `source`, never the catalog. 1,347 catalog sources become 1,196 vendors. 94 of them are sold on more than one catalog: 69 on two, 21 on three, and 4 on all four (Apollo, Hunter, People Data Labs, Akta). The share of each catalog's rows that belong to a vendor sold elsewhere: Orthogonal 82%, Monid 73%, Treg 44%, Alexandria 10%. Price comparison by vendor is possible only within that overlap, 4,923 rows in all.

Evidence, strongest first:

- **domain**: the same registered domain (Monid `homepageUrl`, Treg docs and pricing links, Orthogonal docs links). 32 links.
- **host**: an Alexandria slug written as a host, such as `espn-com`, equal to another source's domain. A slug with a subdomain (`finance-yahoo-com`) keeps its full host, so it never joins the parent company. 7 links.
- **name**: the same normalized slug, display name or domain label, refused when the two sides publish different domains. 77 links. 54 multi-catalog vendors rest on names alone. All were read by eye on 2026-12-10; one was wrong and is blocked.
- **manual**: four groups where Orthogonal splits one vendor into products (Abstract ×9, TinyFish, Serper, You.com).

Manual decisions, with evidence, are in `match_vendors.py`:

- Brand.dev and Context.dev are one vendor. Treg's `branddev` is labelled Context.dev and links `docs.context.dev`, and Orthogonal's `brand-dev` and `context-dev` serve the same `/brand/retrieve`, `/brand/ai/query` and `/brand/retrieve-by-isin` routes.
- Alexandria `alibaba` (alibaba.com wholesale data) and Monid `alibaba` (Alibaba Cloud's model API) are not joined.
- A rule joining any source whose name starts with a known brand was tried and dropped: it joined Apollo GraphQL to Apollo.io and Cars & Bids to Cars.com.

Not joined on purpose: regional storefronts (Amazon US and Amazon India, eBay UK and eBay Germany), X and xAI, and docs domains shared by unrelated products (`google.com`, `facebook.com`, `microsoft.com`, docs hosts, the catalogs' own domains). Treg's Google Ads, Google Analytics, YouTube and other Google APIs stay separate vendors for that reason.

`names_others` on a source is a clue, not a classification. It is set when at least 5 of its rows, and at least 30%, name another vendor or a well-known platform in the endpoint id or path. 54 sources (4,175 rows) have it, among them AnyAPI (`anyapi.ahrefs.backlinks`), TikHub, JustOneAPI, ScrapeCreators, LiteScrape, DataForSEO, Crawl4AI, Treg's own `treg.*` routes, Apify, Bright Data, Replicate and OpenRouter. These sell scrapes of, or routes to, someone else's platform. Step 5 needs that: AnyAPI's `ahrefs.backlinks` and Ahrefs' own backlinks call are different vendors doing the same job. The vendor match does not join them.

Known limits: Alexandria publishes no vendor domain, so an Alexandria provider under a different name from the other catalogs (a rename, or a slug that is not the brand) is missed. Orthogonal publishes docs links for only 32 of its 81 sources. The other 49 match on name only.

## Prices (step 3)

[step3/prices.jsonl](step3/prices.jsonl) has one line per row of `step0/endpoints.jsonl`, in the same order, joined on `catalog`, `endpoint_id` and `path`. Each line has two layers. The raw layer keeps the price as the catalog published it: `amount` in `currency`, charged per `basis` (call, success, result, record, or a vendor `unit`) and `per_quantity`, with `usd` only where the catalog itself states a dollar figure, and catalog detail in `extra`. The `norm` block puts it in dollars on one footing. Rebuild with `step3/build_prices.py`.

`norm` fields:

- `usd_per_unit`: dollars for one billed unit, and `unit` names it.
- `unit_class`: `call` (one charge per request), `item` (per thing returned: result, record, row, page), `input` (per character, byte or token), `time` (per second or minute), or `vendor_unit` (a vendor credit or step whose count per call is not stated).
- `charged_on`: `success_only` where the catalog says empty or failed calls are free, `every_call` where it says they are not, else null.
- `usd_min_call`: the cheapest successful call. That is one call, or one unit plus any fixed fee. Monid's headline amount already includes its fixed fees (Google Scholar: $0.00001 start + $0.005 setup + $0.014554 a page = $0.019564).
- `usd_typical_call`: the catalog's default-size call where it states one (Treg `usd_default`, or Treg's default reserve times the rate: Lusha search, 25 rows, $0.1248).
- `usd_max_call`: a stated cap or hold (Treg hold, Alexandria `maxCredits`, Monid's dearest variant).
- `rank_ready`: billed per call, so listings rank on `usd_min_call` without assuming how many items a call returns.

| Catalog | Rows | Rank-ready (per call) | Min call, per item or vendor unit | Unit price only | No price |
|---|---:|---:|---:|---:|---:|
| Treg | 4,294 | 3,590 | 473 | 31 | 200 (no published rate) |
| Orthogonal | 1,860 | 1,507 | 90 | 44 (quote for the example request only) | 217 not listed, 2 refused a quote |
| Monid | 768 | 399 | 221 | 34 | 114 (not in the hosted catalog) |
| Alexandria | 9,409 | 8,832 | 574 | 2 | 1 (`firecrawl report-missing-data`) |

Among vendors sold on more than one catalog, the rank-ready rows are Treg 1,480, Orthogonal 1,305, Monid 307 and Alexandria 457. Those are the rows step 4 can rank first.

Decisions taken (2026-12-10):

- **One Firecrawl credit = $0.001** (`FIRECRAWL_USD_PER_CREDIT`). Two sources agree: Alexandria's own billing notes convert vendor dollars at 1,000 credits per dollar ("Firecrawl credits are that USD price times 1,000", Cloro; HarvestAPI "$0.004 per request … 4 Firecrawl credits"), and Firecrawl's Standard plan billed monthly is $99 for 100,000 credits, $0.00099. What a buyer really pays ranges from $0.000599 (Scale, billed yearly) to $0.005 (a Hobby top-up), per firecrawl.dev/pricing effective 2026-09-04; `summary.json` keeps that range.
- **Treg's `usd` is sometimes a hold, not a price.** Where its cost object has a `table` or `fallback`, `usd` is the most one call can be held at (LeadsForge: $1,225, its largest limit at $0.0245 a follower). `extra.usd_is_hold` marks those 135 rows; `norm` uses `usd_min`, `usd_default` and the per-unit rate instead, and keeps the hold as `usd_max_call`. Otherwise Treg's `usd` is per one `cost_unit` (Local Falcon: $6.40 per 1,000 calls = $0.0064 a call).
- **Treg vendor units billed per call count as per call.** Majestic's 1,000 analysis units are $0.004 a call.
- **Orthogonal dynamic prices come from unpaid 402 quotes** (Azad approved lifting the no-402 rule for this, 2026-12-10). Orthogonal publishes no number or range for them (checked `openapi.json`, `discover/llms.txt` and the `/discover` JSON, which lists 647 as `"dynamic"`). Each of the 647 x402 URLs got one request built from Orthogonal's own example parameters, with no payment header and no wallet, so nothing could be charged. The price is the `amount` in the x402 v2 `Payment-Required` header (USDC, 6 decimals); the Base and Monad quotes agreed everywhere. Re-quoting at a result count of 1, 10 and 50, or with a list of 1 and 2 inputs, sorted each endpoint into a model, saved with the evidence in [step3/orthogonal_quotes.json](step3/orthogonal_quotes.json) and copied to `extra.quote_model`:
  - `per_call` (509): flat when tested (421), no count, list or free-text input to scale with (83), or every tested endpoint of the same vendor is flat (5). AnyAPI is flat on every one.
  - `per_requested_result` (56): Fundable $0.06 a result, People Data Labs person search $0.30, Crustdata, Fiber, Fullenrich. `base_plus_per_result` (3: Akta list and news, $0.00654 + $0.000654 a company) and `stepped_by_result_count` (6: Ploid search $0.131 then $0.655 at 50, Tavily crawl and map, Fiber NLP search).
  - `per_input_item` (23): bulk routes priced per input sent (Apollo bulk enrich $0.04 a domain, Fullenrich reverse email $0.06). `base_plus_per_input_item` (2: Olostep batches, Bytemine sales agent).
  - `per_call_untested` (43) and `depends_on_request` (1, Ploid enrich: fields differ in price): only the example request's quote is known, kept as `usd_typical_call`, not rank-ready.
  - 2 answer 400 `UNPRICED_REQUEST` to every request tried (Fiber company logos, Fiber Mosaic); 2 Didit routes in `/discover` offer no payment and are not in `openapi.json`.

Where each raw number comes from:

- **Treg** `cost_usd`, `cost_type` and `cost_unit` from the catalog rollup, with the original value and currency (USD, vendor credit, CNY) and the min, default and hold figures from the platform pages. Its `routed` endpoints pick a provider per call, so their price is a range (see `extra.varies`).
- **Orthogonal** `x-payment-info.price` in USDC. USDC is a dollar stablecoin, so `usd` equals the price.
- **Monid** hosted prices from free `monid inspect -j` reads, saved in [step3/monid_hosted.json](step3/monid_hosted.json), because the public repo states amounts in vendor units (Hunter credits, Ahrefs API units). The repo amounts stay in `extra.vendor_units`. Monid names an endpoint by its `endpoint` field, or else by `request.path` (`shared/core/schema/endpoint/def.ts`); a first pass with the names from the older compile in `/tmp/oasis-sources/monid-endpoints.json` got NOT_FOUND on 306 of 768, and a second pass using Monid's rule priced 196 more. The other 114 have no hosted price: 113 return NOT_FOUND under the name Monid's rule gives (contextdev 19, litescrape 15, outbound-dev 14, kling 12, clay 10, ploid 10, and others), and one (`apify /crawlerbros/reddit-comment-scraper`) returned an internal error twice. The raw inspect output stays in the session scratchpad; `monid_hosted.json` is the compact copy.

  **Rechecked 2026-12-13** with free reads only ([step3/monid_recheck_find.py](step3/monid_recheck_find.py), [step3/monid_recheck_apply.py](step3/monid_recheck_apply.py)). Live runs had shown some of the 114 were renamed, not gone. Each was looked up again in Monid's hosted catalog under a renamed provider (`contextdev` → `context.dev`, `outbound-dev` → `outbound.dev`, `magic-hour` → `magichour`), or within the same provider when a hosted endpoint shares at least two thirds of the name's tokens and has the same HTTP method (Kling models follow an explicit text-to-video / image-to-video rule; one ploid match that lists a person's posts, not a company's, was rejected by hand). 71 were found: their `monid_hosted.json` entry now carries `hosted_as`, the hosted price and tags, and [step3/monid_renames.json](step3/monid_renames.json) lists every rename. 43 are not hosted under any name (clay 10, litescrape 9 and others) and keep a note. `build_prices.py` was rerun: only those 114 Monid rows of `prices.jsonl` changed (59 priced, 12 free, 43 still not listed), and ingest writes the hosted name into the listing's `monid run` line.
- **Alexandria** `credits_per_call`, `credits_per_unit` (with `billing.unitLabel`) or `credits_per_record` from each provider's OpenAPI file, in Firecrawl credits. For the 40 providers with no OpenAPI file, the same `creditsCost` and `perRecord` from Firecrawl find-tools, saved in [step3/alexandria_findtools_prices.json](step3/alexandria_findtools_prices.json) (free; fetched through the `fc.py` request helper in `syntalic/dogfooding/scripts`, whose key stays in that gitignored `.env`; find-tools takes no `includeCosts` option over the API, the price is in the plain response). On Apollo the OpenAPI numbers match find-tools exactly. 447 rows have description text naming a different credit amount (Apollo's says 30 where the price is 11); `extra.text_states_credits` lists those amounts.

Comparison limits:

- A per-item price ranks against a per-call price only once you know how many items a call returns. `usd_min_call` for an item price is one item.
- Treg rounds some per-item prices up to started blocks (Lusha: 1 credit per started block of 25 rows). `usd_min_call` does not model the rounding; the note says when it applies.
- Alexandria's text labels are free-form (83 distinct unit labels); `unit_class` is a keyword rule in `unit_class()`, so check a surprising row's `unit` by eye.

## Same call (step 4)

[step4/join_calls.py](step4/join_calls.py) gives every step 0 row a `call_id` ([step4/listings.jsonl](step4/listings.jsonl)). A call is one vendor's upstream operation, such as Apollo `POST /people/match`; a listing is one catalog's row for it. Joins happen only inside one vendor from step 2, so Apollo people search can never join Apollo organization enrich. The 16,331 rows make 11,189 calls. [step4/calls.jsonl](step4/calls.jsonl) holds the 1,138 calls sold on two or more catalogs (2,611 listings), each with its listings, their step 3 prices, and the cheapest catalog.

| Catalogs | Calls |
|---|---:|
| Orthogonal + Treg | 432 |
| Monid + Treg | 219 |
| Alexandria + Treg | 159 |
| Monid + Orthogonal | 123 |
| Alexandria + Orthogonal + Treg | 99 |
| Monid + Orthogonal + Treg | 70 |
| Alexandria + Monid + Treg | 15 |
| All four | 14 |
| Alexandria + Orthogonal | 7 |

Evidence, recorded per listing:

- `path` (2,312 listings): same HTTP method and the same path once `/api`, `/v1`, `/v3` and Orthogonal's `/<slug>` prefix are removed. A bare `/` never joins on path alone.
- `docs` (626): the same vendor docs URL, used only when that URL names one listing in each catalog. It catches renamed paths such as Surf's `/gateway/v1/exchange/depth` on Orthogonal and `/exchange/depth` on Monid, and Context.dev's `/brand/fonts` on Treg and `/web/fonts` on Monid.
- `suffix` (210): same method and one path is the tail of the other, unique both ways.
- `fields` (315): Alexandria only, because it publishes no upstream path. Each Alexandria capability of a shared vendor (562) is scored against that vendor's calls on request-field overlap (IDF-weighted), capability-name words against path words and Treg labels, and whether its text names the path. It joins when every name word matches and the score clears 0.45 with a 0.12 lead over the runner-up, or when half the name matches, an action word agrees, 2+ fields are shared, the field score is 0.8+ and the lead is doubled, or when the text names the path. All 319 joins were read by hand; 4 were wrong because the vendor's matching call is on no other catalog, and are refused in `ALEX_REJECT` (Scrape Creators `facebook/post` to `/facebook/post/transcript`, `youtube/video` to `/youtube/video/sponsors`, Hirebase `companies/get` to the company jobs list, LeadsForge `people/search` to `/search/count`). The other 247 stay as their own calls. Every score, joined or not, is in [step4/alexandria_matches.json](step4/alexandria_matches.json).

A call is `exact` (844) when every cross-catalog link is path, docs or suffix evidence, and `probable` (294) when an Alexandria listing joined it on fields. `presets` (57) marks a call one catalog lists more than once: Treg's Exa people, company and web search are all `POST /search`, and Orthogonal sells Data Legion's person enrich as four tiered APIs. Those listings differ by preset options (`preset_words` names them), so their prices are not like for like. Alexandria lists many capabilities under two categories; those rows collapse into one listing (`also_at`).

Prices compared:

- Per call, between `rank_ready` listings (`usd_min_call`): 774 calls, 737 without presets, 597 of those `exact`. On the 597 the cheapest catalog is Treg on 464, Monid on 107 and Orthogonal on 26. Pairwise on shared calls: Treg is cheaper than Orthogonal on 426 of 467; Monid and Treg charge the same on 125 of 153; Monid is cheaper than Orthogonal on 124 of 137. Median spread between cheapest and dearest is 1.74×; 66 calls cost the same everywhere and 125 differ by more than 10×.
- Per item, between listings whose unit is one returned item (`usd_per_unit`): 91 calls. Alexandria's "task plus row" units are a base fee plus one item and are left out.
- Example: Apollo `POST /people/match` is $0.04 on Orthogonal, $0.026 on Monid and $0.011 on Alexandria per call, and Treg's `apollo.people.enrich` is $0.026 per item. People Data Labs person enrich is $0.28 on Treg and Monid, $0.35 on Orthogonal and $0.06 on Alexandria.

What the wide spreads are, checked on the largest:

- Real differences in published price. Orthogonal sells Scrape Creators calls at $0.02 against $0.00188 on Treg (98 of the 99 calls both list), and AnyAPI calls at 5–75× Treg's price; Orthogonal's AnyAPI quotes were flat at every tested result count.
- A different thing priced. Treg's DataForSEO LLM-response calls ($0.02–0.04) are 40–60× Monid's $0.0006, which is DataForSEO's base task fee; Treg's likely includes the model's cost. Not verified. Orthogonal's flat $6 quote for Fundable `deals/{id}/investors` is 100 × the $0.06 Treg and Monid charge, which looks like a full-page price.
- Alexandria's dollar prices assume $0.001 a credit (plan range $0.000599–$0.005, see Prices), so whether Alexandria is cheapest can flip with the plan.

[step4/alexandria_text.json](step4/alexandria_text.json) keeps the Alexandria description text the path-mention rule reads, so a rerun does not need the `/tmp` cache.

## Same job (step 5)

[step5/build_jobs.py](step5/build_jobs.py) puts calls from different vendors that do the same job together. A job is one Treg capability label, such as `people.email.find` or `instagram.user.profile`. The label comes from the `capability` field of Treg's rollup, not from the endpoint id: 2,950 of Treg's 4,294 rows have one, including most `x` ids (`justoneapi.x.1688-get-item-detail-v1` is `1688.item.detail`). A label names the platform when the data belongs to one, so a scrape of Instagram never joins a scrape of TikTok, and AnyAPI's resold calls join the platform's job, not the reseller's. The rollup fields used are saved in [step5/treg_capabilities.json](step5/treg_capabilities.json).

1,408 jobs; 319 have two or more vendors and hold 1,614 calls. 2,773 of the 11,189 calls have a job. [step5/jobs.jsonl](step5/jobs.jsonl) has one line per job with its members (calls), their evidence, input fields and per-call prices, and `per_call_prices`, every vendor and catalog cheapest first. [step5/listing_jobs.jsonl](step5/listing_jobs.jsonl) has the jobs of every step 0 row.

How a listing gets a job, with the number of listing-job links:

- `treg_label` (2,950): a Treg listing's own label.
- `same_call` (1,360): any listing on a step 4 call whose Treg listing has a label. When that call carries several labels (Valyu's one `POST /search` holds 12), an Alexandria or Monid listing takes the label its name matches; `same_call_presets` (95) marks the listings where no name matched, which take all of them. Orthogonal sells the raw call, so it takes all of them.
- `alexandria_key` (81): an Alexandria key that, on calls shared with Treg, goes with one label at least 80% of the time and at least twice (`people/email-find` → `people.email.find`, 23 of 25). 122 keys qualify.
- `key_words` (75): an Alexandria key with the same words as a label on the same platform (`walmart-com#products/search` → `walmart.search.products`).

Rules on the Alexandria links: a provider whose slug is a host (`amazon-com`, `mediaexpert-pl`) or a Treg platform (`tripadvisor`) is a site, and its own data joins only labels for that site. Without this, 30 shop listings joined `companies.products`, which is the products a company sells. A label on a domain platform (stocks, crypto, jobs, a brand) also needs that platform's word in the capability's key or description, so Fireround's startup `companies/profile` does not become `stocks.company.profile`. All 163 inferred links were read by hand. Five were wrong and are fixed by these rules or refused in `ALEX_REJECT` (`branding#extract` is brand identity, not page extraction). Amazon's regional stores (Brazil, Germany, India and others) all join `amazon.search.products`: different vendors in step 2, one job here.

The label is a clue, so each member is checked against the job's core input fields, those sent by at least a third of its vendors (names mapped together: `companydomain` and `website` are `domain`, `awemeid` and `videoid` are `id`; nested payloads read one level down). Of the 1,747 members of multi-vendor jobs, 1,261 share a core field, 240 send other inputs, 31 take only an id from the vendor's own earlier call, 53 publish no inputs, and 162 are in jobs with no shared field. The 240 were read for the biggest jobs: they are the same job asked differently (structured filters instead of a query, bulk lists, reverse lookups), not wrong labels, so nobody is dropped. `inputs` keeps the result per member for scoring.

Prices: 275 jobs have per-call prices from two or more vendors, leaving out Treg's routed listings (which pick a provider per call, so the price is the low end) and the 9 `vendor_bound` jobs (polling a task, such as `web.crawl.status`, works only at the vendor that started it). The median spread between the dearest and cheapest vendor is 6×; 111 jobs differ by more than 10×. The cheapest listing is on Treg in 257 jobs, Alexandria in 17 and Orthogonal in 1, but jobs are built from Treg's labels, so Treg lists most members of every job; that count does not show Treg is cheaper. In 58 jobs the cheapest is $0: free calls, free tiers, or the start of an async job whose result is billed separately (Enrow, Forager). These are per-vendor prices for calls that return different data and different amounts of it, so they are not like for like until step 6 compares outputs.

Not done, and why:

- About 1,800 calls of vendors that have labelled calls elsewhere still have no job: 717 Orthogonal-only (AnyAPI, Fiber, Surf, LiteScrape), 955 Treg rows Treg never labelled (TikHub, DataForSEO, Replicate), 99 Monid-only. Most of the 5,250 Alexandria-only calls without a job are sites' own data, with no other seller.
- Labelling them by text was tried and rejected. [step5/collect_text.py](step5/collect_text.py) saved one description per listing ([step5/listing_text.json](step5/listing_text.json): Treg name and summary, Orthogonal summary, Monid summary and description, Alexandria description); [step5/embed.mjs](step5/embed.mjs) embedded them with local all-MiniLM-L6-v2, the keyless model OASIS falls back to; [step5/match_text.py](step5/match_text.py) gave each listing the label of its nearest labelled neighbours and checked the result on 883 listings whose label is known from a shared call. The best precision was 0.80, at 3.7% recall ([step5/text_eval.json](step5/text_eval.json)). Most misses are sibling labels (`companies.search` against `companies.search.count`, post detail against user posts). Requiring the label's words in the listing's text did worse (0.48–0.66). A stronger embedding model or a reviewer pass would be the next try; the text and the check are ready for it.
- Jobs are not merged across near-duplicate labels (`companies.tech_stack` and `companies.technologies`), and not mapped to OASIS intents (`ontology/intents/`, 113 of them). Mapping jobs to intents belongs with step 8.

To rerun: `build_jobs.py` reads only committed files. `collect_text.py` needs the `/tmp/oasis-sources` caches; `embed.mjs` needs `@xenova/transformers` with the model cached (`TRANSFORMERS_DIR=<checkout>/node_modules/@xenova/transformers node embed.mjs <out.bin>`); `match_text.py` runs with `uv run --with numpy`.

## Response shapes (step 6)

[step6/compare_shapes.py](step6/compare_shapes.py) compares what listings send back, by field name. Nothing is copied from one listing to fill another's blank, and no `schema_match: same` is set: a sample is one response, and a template is only as complete as the schema behind it.

What there is to compare, per listing ([step6/listing_shapes.jsonl](step6/listing_shapes.jsonl)):

| Catalog | Evidence | Usable | Not usable |
|---|---|---:|---:|
| Treg | `sample`: the captured example on the detail page, a real response | 2,292 | 396, of which 245 are TikHub and JustOneAPI samples carrying only their envelope (cache notice, docs link, empty `data`); 1,606 rows have none |
| Alexandria | `template`: `response_example`, every schema field with a placeholder (`"<email>"`, `0`, `[]`) | 5,569 | 220 shells or near-empty; 259 have none |
| Monid | `fixture`: a recorded vendor response from the connector tests | 51 | 4 |
| Monid | `fixture_synthetic`: a response the connector author wrote by hand | 317 | 241, of which 234 are placeholders: the same fields on 3 or more endpoints of a connector (DataForSEO's `keyword`, `rank_absolute`, `search_volume` on 211 endpoints), there to test billing |
| Monid | `schema`: a published output schema | 18 | 19; 118 have nothing |
| Orthogonal | none: its OpenAPI has no response bodies | 0 | 1,860 |

The Monid fixtures come from [step6/collect_monid_fixtures.py](step6/collect_monid_fixtures.py): a fixture belongs to an endpoint when it sits in the endpoint's `fixtures/` folder, or in the connector's shared one and the endpoint's test names it. Failure fixtures (error, rejected, miss, empty ...) are left out; the last 2xx body is kept as a skeleton of field names and types in [step6/monid_fixtures.json](step6/monid_fixtures.json). 613 of the 768 endpoints have one, 558 of them synthetic only.

A response becomes a set of field names: lower case, punctuation dropped, plural made singular, without envelope and billing keys (`success`, `code`, `credits_*`, `request_id`), wrappers (`data`, `result`, `items`), paging (`cursor`, `next_max_id`) or echoed input (`input`, `searchParameters`). Evidence with fewer than 2 value fields is not usable. Two sets are compared by overlap, shared fields over the smaller set: `same_fields` at 0.8 or more with at least 2 shared, `overlap` at 0.4, `different` below. `async_vs_result` marks a pair where one side returns a task or job id to poll and the other the result.

**Same call.** [step6/call_shapes.jsonl](step6/call_shapes.jsonl). 230 of the 1,138 calls on two or more catalogs can be checked; Orthogonal can never be, and most of the rest lack evidence on one side. 163 have the same fields on every checked pair, 49 are mixed, 15 differ, and 3 are `async_vs_result`. By pair: Alexandria–Treg 123 same, 27 overlap, 13 different, 2 async; Monid–Treg 57, 20, 2, 1; Alexandria–Monid 12, 3, 0. For step 4's `probable` joins that is 122 same, 29 mixed, 13 different and 2 async of 166 checkable; for `exact` joins 41, 20, 2 and 1 of 64. All 15 differing calls were read. Most differ because the response changes with an option and each catalog shows a different one (Akta's enrichment returns the sections you ask for; Valyu's one `/search` covers 12 sources; influencers.club returns data, comments or a transcript), or because Alexandria's template lists a curated set of fields where Treg's sample shows the raw platform response (Scrape Creators' Instagram posts and TikTok search). One join is contradicted: Ashby's call holds Treg's list of open jobs and two Alexandria capabilities that describe the board itself and one posting. It stays joined and is listed here for review.

The 3 `async_vs_result` calls show a real difference: for Enrow's email find and verify, Alexandria returns the result and Treg the id to poll; for MiniMax video, Monid's (synthetic) fixture is the finished video and Treg's sample the task id. A per-call price for a task handle is not the price of the result. A handle needs an id field: a sample with only `status` (an empty page, a one-word verdict) is not counted as one.

**Same job.** [step6/job_outputs.jsonl](step6/job_outputs.jsonl). For each of the 319 multi-vendor jobs, the core output fields are those sent by at least a third of the vendors with usable evidence, and the anchor fields those sent by at least half (`email` and `status` for `people.email.find`; `query`, `title` and `url` for `web.search`). 215 jobs have them. A member is the call's response, all its listings' fields together (presets of one call return different parts: ZeroBounce `guessformat` returns a guessed email or a format). It is `covers_core` when it has at least half of the anchors (a field ending in an anchor counts: `companyname` meets `name`), `partial` when it has some core field, `other_outputs` when none, `async_start` when it returns a handle (an id to poll, a callback URL, a queue count), `unknown` without usable evidence, and `no_core` when fewer than two vendors of the job have evidence. Of 1,747 members: 895 covers_core, 203 partial, 51 other_outputs, 6 async_start (Diffbot bulk enhance, Enrichlayer `/profile/email`, Wiza reveals, ContactOut LinkedIn batch, Enrow and Surfe phone), 442 unknown, 150 no_core. The 51 were read. A few return something else: Apollo's `/enrich` under `people.phone.verify` returns a bulk submission receipt (accepted and rejected counts). Most carry the job's data under other names: 22 are TikHub and JustOneAPI calls on different versions of a platform's own API (Weibo, Douyin, Kuaishou, WeChat), Finnhub's quote uses one-letter keys (`c`, `h`, `l`, `o`, `pc`), Moz names its link counts its own way, Enrichlayer says `linkedin_profile_url` where others say `linkedin_url`. A caller cannot swap these for another vendor without remapping fields, which is what the flag records. The official Instagram API is `partial` against the scrapers for the same reason. Like the input check in step 5, the flag drops nobody.

Prices: each job's `prices` is step 5's ladder with every entry's output flag, and `like_for_like_prices` keeps only vendors whose member covers the core (Treg's routed listings left out). 155 jobs have two or more such vendors. The median spread is 5×; 48 jobs differ by more than 10×. Against step 5's 275 priced jobs, the cheapest vendor stays the same in 131. In 103 it changes because the cheapest member has no usable evidence or its job has no core, which is a gap in the evidence, not proof the vendor differs; in 41 because the cheapest member's outputs differ (partial 31, other 10).

Limits: field names only, not types or values. One sample leaves out fields that were empty or optional that time. A template shows list items only when the schema described them. Synthetic fixtures are hand-written. Names vary between vendors more than the suffix rule catches (`likecount` against `like`). The thresholds (0.8 and 0.4; a third and a half of vendors) were set by reading results, not tested on a labelled set.

To rerun: `compare_shapes.py` reads only committed files. `collect_monid_fixtures.py` needs the Monid clone at `/tmp/oasis-sources/monid`. Each listing in `listing_shapes.jsonl` also carries `returns_handle` (24 Treg listings), which step 7 reads.

## Scores and defaults (step 7)

[step7/score.py](step7/score.py) ranks listings twice: the catalogs selling one vendor's call ([step7/calls.jsonl](step7/calls.jsonl), all 11,189 calls) and every listing of every vendor doing one job ([step7/jobs.jsonl](step7/jobs.jsonl), all 1,408 jobs, each ranking only the listings step 5 gave that job). Nothing is removed. Every listing keeps its price, evidence, score or block, and rank.

A listing is ranked only when nothing blocks it:

| Block | Meaning | Listings in the call ranking |
|---|---|---:|
| `no_price` | no price at all | 600 |
| `not_per_call` | priced per item, input, second or vendor unit, so not comparable per call without guessing how much one call returns | 1,147 |
| `undocumented` | no usable response evidence on the listing itself (step 6); every Orthogonal listing | 3,715 |
| `task_handle` | returns an id to poll while another listing of the same call or job returns the result | 3 |
| `routed` (jobs) | a Treg listing that picks the provider per call; its price is the low end | |
| `needs_vendor_id` (jobs) | needs an id from the same vendor's earlier call (step 5 inputs) | |
| `other_outputs` (jobs) | shares none of the job's core output fields (step 6) | |

7,505 listings are ranked. Among the ranked listings of a call or job, score = price × (0.5 + 0.5 doc), times (0.5 + 0.5 output) for jobs. Price is (cheapest + $0.0001) / (price + $0.0001), so the cheapest scores 1 and a free call does not zero every other price. Doc is the evidence weight (sample or recorded fixture 1.0, template 0.9, published schema 0.7, synthetic fixture 0.6) times log(1 + value fields) over the group's best. Output is 1.0 for a member that covers the job's anchors, 0.5 plus half its anchor coverage when partial, 0.75 when the job has too little evidence to say. Price leads: documentation or output can each outweigh at most a 2× price gap. The default is the top score.

**Calls.** 7,277 of 11,189 calls have a default. Of the 1,138 sold on two or more catalogs, 811 do: Treg 636, Monid 120, Alexandria 55, Orthogonal 0. The other 327 have every listing blocked (118 undocumented, 98 per-item, 59 a mix of the two, 51 with an unpriced listing among them, 1 per-item beside a task handle). Wherever two or more listings are ranked (130 calls), the default is also the cheapest. Orthogonal never wins because it documents no response; `default_if_docs_shared` gives the default if each listing could borrow the call's best documentation from another catalog. That would move it in 177 calls: to Orthogonal 72, Monid 62, Treg 29, Alexandria 14. It is reported, not applied, because borrowing is what step 6 refused to do.

Calls sold on one catalog only: Alexandria 5,733, Treg 2,944, Orthogonal 1,087, Monid 287. These have no comparison; their default is themselves when not blocked.

**Jobs.** Of the 319 multi-vendor jobs, 285 have a default (on Treg 260, Alexandria 22, Monid 3), 9 are `vendor_bound` (a status or results call that only works on the vendor that started it, ranked per vendor), and 25 have every listing blocked. 193 have two or more ranked vendors. The default is also the cheapest ranked listing in 217 of the 221 jobs with two or more ranked listings, so documentation and output change the pick rarely. The most frequent default vendors are TikHub 69, Crawl4AI 45, JustOneAPI 16, LiteScrape 15, GetXAPI 15 and Scrape Creators 12. Some defaults: `people.email.find` Crawl4AI ($0.00095), `people.email.verify` Orbisearch on Alexandria ($0.001), `web.search` Crawl4AI (`web.search.rich`, $0.00015), `google.serp.organic` LiteScrape ($0.00015), `companies.enrich` Crustdata identify ($0), `instagram.user.profile` Crawl4AI ($0.00084).

Crawl4AI is a real hosted vendor in step 2 (`crawl4ai.com`): 123 Treg endpoints under `/tools/...`, priced at Treg's note "treg's account price". It is the cheapest documented listing in many jobs, so check that this price is what a buyer pays before any default leans on it.

**Credit range.** Alexandria's dollars assume $0.001 a Firecrawl credit; a buyer pays $0.000599 to $0.005. Every default was recomputed at both ends: 765 of the 811 multi-catalog call defaults and 267 of the 285 job defaults stay the same. `holds_over_credit_range` marks the rest (`people.email.verify` is one).

Limits: the weights and the 2× ceiling were set by judgment, not fitted. Doc counts value fields, so a verbose response scores higher than a tidy one with the same data. A `not_per_call` listing is never a default even when it is the cheaper deal at the volume a caller wants. One sample per listing stands for its documentation.

To rerun: `score.py` reads only committed files; two runs give identical output.

## OASIS intents (step 8)

OASIS binds an endpoint to one of 113 curated intents in `ontology/intents/`. [step8/map_intents.py](step8/map_intents.py) maps each step 5 job to an intent with a reviewed rule table (platform, pattern on the label, intent), not text similarity, which step 5 found too imprecise. A rule that gives no intent names the reason, so the gaps can be counted. Outputs: [step8/job_intents.jsonl](step8/job_intents.jsonl) (one row per job, with the rule that matched), [step8/intents.jsonl](step8/intents.jsonl) (per intent: the jobs, vendors, calls and listings the catalogs would offer, step 7's defaults, and how many endpoints the current OASIS index binds there) and [step8/summary.json](step8/summary.json).

**The category list was rebuilt on 2026-12-11** (commit `200aa33` on `feat/catalog-switch`). The first pass ran against the old 113 intents. The rebuild removed the 25 that no catalog call reached (TLS inspection, RPC, financial calculators, token security, paid-API preflight, OCR, fax, and others) and added 16 for what the catalogs sell and the old list lacked: `web.seo_data`, `social.ad_library`, `data.app_store`, `commerce.product_reviews`, `ai.video_generate`, `web.page_monitor`, `gov.court_records`, `gov.business_registry`, `gov.legislation`, `gov.product_recalls`, `commerce.vehicle_listings`, `commerce.service_providers`, `commerce.restaurant_menus`, `realestate.building_permits`, `travel.events_tickets` and `science.clinical_trials`. The numbers below are for the 104 intents; the first pass's are in git history (commit `099ac32`).

1,102 of the 1,408 jobs map to 44 intents, including 314 of the 319 multi-vendor jobs (first pass: 985 jobs, 37 intents). The biggest, as catalog calls (listings) against endpoints bound in the old crawl index:

| Intent | Catalog calls (listings) | Old index |
|---|---:|---:|
| `social.social_data` | 1,113 (1,326) | 361 |
| `identity.person_search` | 342 (597) | 102 |
| `identity.company_enrich` | 277 (488) | 112 |
| `web.seo_data` | 110 (212) | 0 |
| `web.search` | 77 (211) | 438 |
| `commerce.product_catalog` | 72 (91) | 189 |
| `data.job_search` | 61 (89) | 75 |
| `web.scrape` | 51 (70) | 900 |
| `social.ad_library` | 43 (78) | 0 |
| `maps.places` | 42 (96) | 86 |
| `finance.company_fundamentals` | 39 (72) | 424 |
| `finance.stock_quote` | 39 (52) | 126 |
| `utility.email_validate` | 29 (53) | 460 |
| `web.crawl` | 26 (41) | 25 |

The 306 jobs with no intent: managing the caller's own account 182 (Google Analytics, Ads, Tag Manager, Business Profile and Search Console; Meta, TikTok, Pinterest, Snapchat and Microsoft ads; Postiz; Slack), acting on it 63 (posting, messaging, following), reading it 16 (DMs, bookmarks, page insights), and 45 in small groups (ad audiences, company reviews, music metadata, a stock-clip marketplace, browser agents, salary data). The first three are not data an agent buys about the world, so they stay out on purpose.

**Cross-check.** OASIS's semantic binder already bound Orthogonal's x402 endpoints in the current index (the local build in the main checkout, 2026-10-14). Matched to our Orthogonal listings by method and path, 33 of 35 listing-job pairs agree. The 2 that differ are Icypeas's LinkedIn scrapers, which OASIS put under `web.scrape` and step 5 under person and company enrich. The index extract comes from [step8/extract_index.py](step8/extract_index.py) and is not committed (pass its output to `map_intents.py` to reproduce the cross-check; without it the cross-check and current-index counts are empty).

**What the job table cannot reach.** Only 2,773 of the 11,189 calls have a job. The other 8,416 have none: Alexandria-only 5,645, Orthogonal-only 1,087, Treg-only 955, Monid-only 287, and 442 sold on several catalogs. Those need OASIS's binder. Meanwhile 8,004 of the 16,372 bindings in the current index sit in intents no job reaches (WHOIS 796, TLS inspection 648, book lookup 579, RPC 374), and weather, with 837, gets one job. [step8/probe_gaps.py](step8/probe_gaps.py) counts job-less calls whose name or first line matches a few words for 39 such intents ([step8/gap_probe.json](step8/gap_probe.json)). About two thirds of a 30-hit sample were right; the misses are mostly single-site listings (one airline's airport guide, a museum's tickets, a sports equipment shop). It finds candidates for 35 of the 39 (Alexandria has 64 weather calls, 67 for CVEs, 82 for government spending) and none for TLS inspection, token balances, document extraction or trading signals, where the current index binds 648, 265, 121 and 112 endpoints.

**Jev on the calls without a job.** [step8/jev_intents.py](step8/jev_intents.py) asks Jev (TypeSafe's System One model, pinned `typesafe-ai/jev-1.14.0`, through the Vercel AI Gateway with the key and helper in syntalic's `dogfooding/scripts/research_api.py`) which of the 104 intents each of the 8,416 job-less calls performs (question version `oasis-intent-2`; the first pass asked about the 113). The state is the vendor and the call's longest catalog text (step 5, at most 400 characters). The intents sit in the state as `task_categories` (id: the description's first sentences, about 200 characters); a Choice over their ids is asked twice, with the options in opposite orders, and a companion Noul asks whether any category describes the call at all. A call gets an intent when both orders pick it, the pick's mean probability is at least 0.5, and the Noul is at least 0.5.

- Design test ([step8/jev_calibration.json](step8/jev_calibration.json), redone on the 104): 189 calls with a job whose intent, or none, the rule table already decided (136 with an intent, 53 rule-none). At the same thresholds this design kept 96, gave 5 a different one, left 35 out, and gave 7 of the 53 rule-none calls an intent: precision 0.89 (first pass 0.88), so the thresholds stay. The two orders agreed on 177 of 189. The first pass also compared two costlier designs (full descriptions as Choice options with a `none` option did about as well at 2.9 times the cost; full descriptions in the state at 1.5 times); that comparison was not repeated.
- Result ([step8/jev_call_intents.jsonl](step8/jev_call_intents.jsonl), [step8/jev_summary.json](step8/jev_summary.json)): 4,438 of the 8,416 calls get an intent (first pass 2,887): Alexandria 2,732 of 5,645, Orthogonal 762 of 1,087, Treg 398 of 955, Monid 213 of 287, several catalogs 333 of 442. The largest: social data 592, product catalog 490, SEO data 181, sports scores 168, job search 151, government spending 129. The new intents take 904 of them (SEO data 181, video generation 83, business registries 75, restaurant menus 72, vehicle listings 67, product reviews 65, ad libraries 57, app stores 53, building permits 53, legislation 50, events and tickets 46, court records 34, service providers 27, product recalls 26, clinical trials 12, page monitoring 3). 630 more are candidates (first pass 1,037) and 3,348 get nothing (first pass 4,492). With the job table, all 104 intents now have catalog calls.
- Spot check of the new intents (3 random calls each, 48, read by name): about 43 fit. The misses: an image model (Luma Photon Flash) as video generation, NHTSA's VIN decoder as product recalls, two pizza chains' store lookups as restaurant menus, and a company snapshot as page monitoring.
- First-pass hand checks (on the 113): 48 of 50 random calls given an intent were right (the misses: replying to a comment as your own Instagram account, and Stack Overflow answers as `web.scrape`). Of 30 random calls left out, about 9 should have had one, mostly a confident pick with a low Noul. So 1,037 left-out calls whose two orders agree at probability 0.9 or more are written as `candidate`, not intent; 19 of 25 of those were right (wrong: video generation as image generation, account writes, a design marketplace). Every call keeps its pick, probability, order agreement and Noul, so another threshold needs no new request.
- `agent.marketplace` was demoted to candidate in the first pass (Jev read it literally: 20 of 22 calls were registered agents, real-estate agents, pet sitters, chefs or design marketplaces). It is one of the 25 removed intents, so version 2 demotes nothing.
- Single-site readers: about 35 of the 45 `web.markdown_extract` calls read one site's pages (Notion's docs, MIT News), not any URL. Many Alexandria calls are single-site like this; they fit the intent, but an agent with an arbitrary URL needs the general tools, so the record needs a site scope (see the switch, below).
- Thin intents: token balances get 3 calls (two mempool.space Bitcoin address calls and a cross-chain wallet), document extraction 8 (mostly single-site readers), trading signals few. TLS inspection, RPC, financial calculators, token security and paid-API preflight were removed with the 25.
- Cross-check: 97 Orthogonal listings of job-less calls are in the old crawl index. 39 agree with OASIS's binding, 27 have none on both sides, 31 get an intent from Jev where OASIS bound nothing (company enrich 14, person search 8, social 5), and none differ.
- Cost: $5.68 in all on the `dogfooding-catalog-research-2` key. First pass $3.05 ($0.30 for three designs on 172 calls, $2.75 for the run); second pass $2.63 ($0.06 for the calibration on 189 calls, $2.57 for the run). The answers are cached in [step8/jev_cache.jsonl](step8/jev_cache.jsonl) (near-zero probabilities dropped), keyed by design, question version and exact state. `jev_intents.py prune` dropped the 8,932 first-pass answers the current version never reads; they are in git history.

**The switch (branch `feat/catalog-switch`, decided 2026-12-11).** Azad chose to replace the crawl with the four catalogs and to rebuild the category list around them ("Rebuild the category list"), and to list every listing with its catalog, its address and how it is paid, with `oasis_discover` telling the agent which tool to use ("List all, say how to call"). State:

1. Category list: done (commit `200aa33`), with the step 8 refresh above.
2. Record: `EndpointRecord.catalog` (`src/core/types.ts`, `spec/endpoint-record.schema.json`) carries the catalog, listing id, vendor, `call_id`, the catalogs that list the call, jobs, price per unit and per call, default, rank, score, block, the seeded intents, and `call`: how to place it (`via` http, cli or mcp; a ready-to-adapt call line; the address inside the catalog; `paid_from` wallet, account or credits).
3. Source: `src/ingest/catalogs.ts` reads the committed tables (steps 0, 2, 3, 4, 5, 7 and 8) and writes one record per listing: 12,970 (16,331 catalog rows; Alexandria lists some capabilities under several categories). Addresses: Treg `https://treg.to/call/<id>` (a Treg token, or x402/MPP from a wallet), Orthogonal `https://mono.orthogonal.com/pay/...` (x402/MPP), Monid `monid run -p <provider> -e <name>` with the hosted name from [step3/monid_names.json](step3/monid_names.json) (`build_prices.py --monid-names`), and Alexandria `alexandria_library_read`. For Monid and Alexandria the record's origin and path are an identity, not a URL. 114 Monid listings exist in the connector repo but were not found in Monid's hosted catalog; their call carries a note saying so. `capindex ingest` reads the catalogs by default; `--crawl` runs the old crawl.
4. Every listing is kept: the quality gate passes catalog listings and mirror de-duplication skips them. The health probe skips them too, since Monid and Alexandria addresses are not URLs.
5. Binding: enrich applies the seeds after the semantic binder (`src/bind/catalog-seeds.ts`): the job table's intents (or a reviewed "no intent", which clears the binder's guess) and Jev's intents are authoritative; candidates and the rest stay with the binder. Seeds are per listing: a listing's own jobs first; a listing with none takes its call's other listings' categories only when they all agree. Twenty calls are bundles of presets for different jobs (Valyu's `POST /search` is sold as crypto, forex, clinical-trials, papers and web-search listings); pooling their jobs gave every preset all ten categories.
6. Provider identity: spreading results across providers, workflow-step diversity and `host_breadth` use the vendor for a listing, not the host (`src/core/provider-key.ts`), since every Treg listing shares `treg.to`.
7. Done 2026-12-11:
   - `oasis_discover` returns one result per vendor call: the listing to use (the call's default when it does the matched job, else the matched listing), `listings` with every catalog that sells the call for that job, `only_on`, and `other_presets` counting the call's listings for other jobs.
   - Local build with gemini: 12,970 records; the binder bound 8,929 and the seeds set 8,494 and cleared 369; 104 intent vectors, the endpoint index and 8 workflows.
   - `capindex embed` failed under Node 26: importing the ingest module (npm `undici`, `src/ingest/net-guard.ts`) broke gzip decoding for every later `fetch`. The CLI now loads it only for `ingest`. The MCP server never imports it and the deploy image runs Node 22.
   - Tests: unit 230/230; full 282/284. The two failures are entity extraction from a finding (`src/entity/entity-extract.test.ts`, "LA" and "YoY" now also extracted); that code is unchanged from `main` and does not read the index.
   - Explorer data regenerated; providers are counted by vendor. Docs updated.
8. Not done:
   - `fly deploy`, which changes the public server and needs Azad's OK; then the snapshot pin.
   - Eval: the expected endpoints in `eval/queries.json` (570) and `eval/messy-queries.json` (55) are crawl endpoints. None is in the new index and only 3 of their vendors are in any catalog, so select@1 reads 0 until they are relabeled with catalog calls. Intent level (lexical, no key): task@1 279/570, discover@3 331/570; 99 of the 570 expect old crawl-only intents that `intent-remap.json` marks out of scope.
   - `MAX_SATISFIES = 50` caps each category's intent-path pool (`social_data` has 1,326 listings). Discover's endpoint arm sees every listing; paths that read `satisfies` see the top 50.
   - `build:health` probes nothing now, since it skips catalog listings. Liveness for them would need a check per catalog. Since 2026-12-13 it does read `eval/workflows/live-outcomes.json`: listings a live recipe run found dead or refusing a wallet are dropped or ranked last ([docs/workflows.md](../docs/workflows.md)).
9. Direct providers (2026-12-13): a provider that sells its calls itself joins through [providers/providers.json](providers/providers.json) and a saved copy of its OpenAPI spec (`scripts/refresh-provider-specs.mjs`). `src/ingest/providers.ts` turns each operation with `x-payment-info` into a listing in pseudo-catalog `direct` (the provider's own URL, its price, paid from a wallet), so rerank, recipe vetting and `listings` treat it like any catalog's. The first is Syntalic (`api.syntalic.com`, 57 operations, 49 paid). Its listings are probed by `build:health`, since their address is a real URL.

Limits: the rule table was reviewed by reading labels, with a few vendors checked; it can be wrong where a label is vague. A job maps to one intent, though a few could fit two. Product Hunt, Wikipedia and Stack Overflow jobs have no intent. The cross-check covers Orthogonal only, because the old index holds no Treg, Monid or Alexandria endpoints. The gap probe is a keyword count, not a binding, and was run on the old list. Jev's intents were checked on samples (first pass: 50, 30 and 25 calls; second pass: 48 picks into the new intents), not call by call; per-intent accuracy varies, and the checks found the misses above. Jev judges the catalog text only, not the response.

To rerun: `map_intents.py` and `probe_gaps.py` read only committed files, plus the optional index extract; two runs give identical output. `jev_intents.py report [index extract]` and `calibrate` read only the committed cache and make no request when every answer is cached; two runs give identical output. A changed question or state needs `run` again, which costs about $2.60.

## Scratch that is not in git

Fetch caches under `/tmp/oasis-sources/` (Treg detail pages, the Orthogonal OpenAPI file, the Monid clone, the Alexandria OpenAPI downloads) are rebuildable and are wiped on reboot. After the retry, `/tmp/oasis-sources/schemas/alex-openapi/` holds the 72 refetched files, and each of the 8 providers now on 404 has an `{"error": "404"}` stub. The JSONL is the compiled result. The paused Markdown workflow `oasis-alex-schemas` must not be resumed and must not be merged.
