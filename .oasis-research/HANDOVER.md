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

`response_fields` was empty, so `output_schema` is null. 141 examples are empty object trees and are marked `shell: true` (The Companies API company enrich is one). The same provider and capability filed under two categories stays two rows. Both get the same schema. `/library/skills` (253 workflow files) is not in the list.

827 Alexandria rows are empty. 328 rows across 32 providers return HTTP 404 (no such file), including `fred`, `indeed-com`, and `finance-yahoo-com`. 498 rows across 80 providers returned HTTP 403 during the batch. That status is not final: requested again on their own, Red Hat and Capterra return the OpenAPI file, and YouTube still returns "Not found." One more blank, `/library/other/firecrawl/report-missing-data.md`, is not a capability in the Firecrawl OpenAPI file.

## What was deliberately not done

No OASIS source file was changed on this branch. No ingest, score, bind, or drop. No `schema_match: same`. No paid `monid run`, no billed `alexandria_library_read`, and no call to an Orthogonal 402 URL.

Prices were compared in conversation for a few calls (Apollo, Hunter, People Data Labs, and others). Those prices are not columns in this file.

A vendor crosswalk was counted in conversation (on the order of 1,233 normalized vendor keys, four of them on all four catalogs). It is not a file here.

The working model discussed, and not implemented: a task is the job, a tool is one source's product, a listing is one catalog selling that tool. Bind the tool to the task once. A score may pick a default listing. The other listings stay, because dropping them removes the price comparison and, for Orthogonal, the USDC rail. Do not keep only the highest-scoring listing before binding. Rank stays blocked when the unit differs, a credit has no single dollar value, or the output field list is empty.

## Next

1. Retry the Alexandria providers that returned HTTP 403. Keep a row blank only when the OpenAPI URL still returns "Not found."
2. Map the same vendor across the four catalogs. Do not treat a gateway as the vendor. `source` on a row is the upstream (Apollo, Hunter), and the catalog is who the user pays.
3. Join listings that are the same vendor and the same upstream call. Apollo people search does not join Apollo organization enrich.
4. Join different vendors that do the same job, using Treg capability labels as a clue, not as proof.
5. Compare response shapes only where both sides have a real schema or example. One sample, or a shell of empty objects, is not `schema_match: same`.
6. Score a listing on price and on how much of the response it actually documents. Keep every listing. A score may name a default. It may not delete the others.

## Scratch that is not in git

Fetch caches under `/tmp/oasis-sources/` (Treg detail pages, the Orthogonal OpenAPI file, the Monid clone, the Alexandria OpenAPI downloads) are rebuildable and are wiped on reboot. The JSONL is the compiled result. The paused Markdown workflow `oasis-alex-schemas` must not be resumed and must not be merged.
