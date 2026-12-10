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

No OASIS source file was changed on this branch. No ingest, score, bind, or drop. No `schema_match: same`. No paid `monid run`, no billed `alexandria_library_read`, and no call to an Orthogonal 402 URL.

Prices were compared in conversation for a few calls (Apollo, Hunter, People Data Labs, and others). Those prices are not columns in this file.

An earlier crosswalk, counted in conversation, only stripped punctuation from slugs (1,233 keys, four on all four catalogs). It is replaced by the vendor match in [step2/](step2/), described below.

The working model discussed, and not implemented: a task is the job, a tool is one source's product, a listing is one catalog selling that tool. Bind the tool to the task once. A score may pick a default listing. The other listings stay, because dropping them removes the price comparison and, for Orthogonal, the USDC rail. Do not keep only the highest-scoring listing before binding. Rank stays blocked when the unit differs, a credit has no single dollar value, or the output field list is empty.

## Next

1. ~~Retry the Alexandria providers that returned HTTP 403.~~ Done 2026-12-09: 459 rows filled, and the 368 blanks left all return "Not found" or are not in the OpenAPI file.
2. ~~Map the same vendor across the four catalogs.~~ Done 2026-12-10: [step2/vendors.jsonl](step2/vendors.jsonl), described under "Vendor match" below.
3. ~~Add a price to each listing.~~ Done 2026-12-10: [step3/prices.jsonl](step3/prices.jsonl), described under "Prices" below.
4. Join listings that are the same vendor and the same upstream call. Apollo people search does not join Apollo organization enrich.
5. Join different vendors that do the same job, using Treg capability labels as a clue, not as proof.
6. Compare response shapes only where both sides have a real schema or example. One sample, or a shell of empty objects, is not `schema_match: same`.
7. Score a listing on price and on how much of the response it actually documents. Keep every listing. A score may name a default. It may not delete the others.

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

[step3/prices.jsonl](step3/prices.jsonl) has one line per row of `step0/endpoints.jsonl`, in the same order, joined on `catalog`, `endpoint_id` and `path`. Each line keeps the price as the catalog published it: `amount` in `currency`, charged per `basis` (call, success, result, record, or a vendor `unit`) and `per_quantity`. `usd` is filled only where the catalog itself states a dollar figure. Nothing was converted. `extra` holds the catalog-specific detail: Treg's confidence and source, Orthogonal's payment rails, Alexandria's `max_credits`, and Monid's tiers and vendor units. Rebuild with `step3/build_prices.py`.

| Catalog | Rows | USD per call or success | USD on another basis | Credits only | No price |
|---|---:|---:|---:|---:|---:|
| Treg | 4,294 | 3,710 | 384 | | 200 (no published rate) |
| Orthogonal | 1,860 | 998 | | | 645 dynamic, 217 not listed |
| Monid | 768 | 399 | 255 | | 114 (not in the hosted catalog) |
| Alexandria | 9,409 | | | 9,041 | 368 (no OpenAPI file) |

Where each number comes from:

- **Treg** `cost_usd`, `cost_type` and `cost_unit` from the catalog rollup, with the original value and currency (USD, vendor credit, CNY) from the platform pages. `usd` is Treg's own conversion. Its `routed` endpoints pick a provider per call, so their price is a range (see `extra.varies`).
- **Orthogonal** `x-payment-info.price` in USDC. USDC is a dollar stablecoin, so `usd` equals the price. 645 operations say `dynamic`: the price arrives in the 402 challenge for each request, and the paid URLs were not called.
- **Monid** hosted prices from free `monid inspect -j` reads, saved in [step3/monid_hosted.json](step3/monid_hosted.json), because the public repo states amounts in vendor units (Hunter credits, Ahrefs API units). The repo amounts stay in `extra.vendor_units`. Monid names an endpoint by its `endpoint` field, or else by `request.path` (`shared/core/schema/endpoint/def.ts`); a first pass with the names from the older compile in `/tmp/oasis-sources/monid-endpoints.json` got NOT_FOUND on 306 of 768, and a second pass using Monid's rule priced 196 more. The other 114 have no hosted price: 113 return NOT_FOUND under the name Monid's rule gives (contextdev 19, litescrape 15, outbound-dev 14, kling 12, clay 10, ploid 10, and others), and one (`apify /crawlerbros/reddit-comment-scraper`) returned an internal error twice. The raw inspect output stays in the session scratchpad; `monid_hosted.json` is the compact copy.
- **Alexandria** `credits_per_call`, `credits_per_unit` (with `billing.unitLabel`) or `credits_per_record` from each provider's OpenAPI file, in Firecrawl credits. On Apollo these match Firecrawl find-tools `creditsCost` exactly. 447 rows have description text naming a different credit amount (Apollo's says 30 where the price is 11); `extra.text_states_credits` lists those amounts. The 40 providers with no OpenAPI file have no price here. Firecrawl find-tools with `includeCosts` publishes one for free, but returning it through the chat costs too much context; a direct API call would do it.

Comparison limits:

- A price per call and a price per result compare only when you know how many results a call returns.
- Alexandria cannot be compared in dollars until someone sets a dollar value for a Firecrawl credit. One provider's own billing note puts the dearest published rate near $0.001 a credit (Adyntel: "$0.00882 per credit … One credit is 9 Firecrawl credits"), but that is one vendor's arithmetic, not Firecrawl's price list.
- Among vendors sold on more than one catalog, these rows have a USD price per call or success: Treg 1,565, Orthogonal 827, Monid 307. Those are the rows step 4 can rank first.

## Scratch that is not in git

Fetch caches under `/tmp/oasis-sources/` (Treg detail pages, the Orthogonal OpenAPI file, the Monid clone, the Alexandria OpenAPI downloads) are rebuildable and are wiped on reboot. After the retry, `/tmp/oasis-sources/schemas/alex-openapi/` holds the 72 refetched files, and each of the 8 providers now on 404 has an `{"error": "404"}` stub. The JSONL is the compiled result. The paused Markdown workflow `oasis-alex-schemas` must not be resumed and must not be merged.
