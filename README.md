
<img width="2752" height="1536" alt="OASIS_Discovery_Layer_for_AI" src="https://github.com/user-attachments/assets/f293aabc-074b-4f48-907d-8252f9a79c40" />


# OASIS

**Open standard for discoverability of paid HTTP APIs in agentic commerce** (x402 / MPP).
OASIS is a vendor-neutral discovery layer for **paid** HTTP APIs: a task ontology, a
payment-aware endpoint index, JSON schemas, and a reference MCP server that map a
natural-language task to the right paid endpoint — price and payment rails inline. Not a
hosted product, no fees. See [GOVERNANCE.md](GOVERNANCE.md).

As paid endpoints multiply, agents hit registry noise, keyword collisions, and no reliable
way to pick the right micropayment API. We could not find a high-quality, vendor-neutral
discovery mechanism — so we built OASIS and open-sourced it.

## What's in the repo

| Artifact | Purpose |
|---|---|
| `ontology/intents/` | Curated task capabilities — the controlled vocabulary agents route to (104 intents across 20 domains) |
| `ontology/workflows/` | Recipes: data-only plans for goals that take several calls (27, from job searches to pricing a new snack) |
| `dist/index.json` (+ `endpoints` / `capabilities`) | The unified, payment-aware paid-endpoint index (about 13k listings; see [What's indexed](#whats-indexed)) |
| `.oasis-research/` | The build's input: each catalog's listings, prices and schemas as research tables, plus the saved specs of providers that sell their own calls |
| `spec/` | JSON schemas + entity vocab + [agent traversal protocol](spec/traversal.md) |
| `mcp/` | Reference MCP server (`oasis_discover` + contribution tools) + drop-in agent skill |

**New here? Start with [docs/concepts.md](docs/concepts.md)** — the mental model and glossary
(taxonomy, ontology, capability, domain, facet, entity, link, endpoint, binding).

## What's indexed

The index holds **13,019 listings**: every paid call sold by four curated catalogs of paid APIs, plus
providers that sell their own calls from a published, priced spec. Together they cover about 1,200
vendors and 11,238 distinct vendor calls. 1,138 of those calls are sold by more than one catalog;
`oasis_discover` shows each once, with every catalog that sells it and its price there.

| Source | Listings | Vendors | Median price | Strongest in (largest vendors) |
|---|---:|---:|---:|---|
| [Treg](https://treg.to) | 4,294 | 147 | $0.0012 | social media data, people and company lookup, web and SEO, AI models (TikHub, DataForSEO, X, ScrapeCreators, Replicate) |
| [Orthogonal](https://www.orthogonal.com) | 1,860 | 63 | $0.014 | social media data, people and company lookup, crypto, finance (GetAnyAPI, LiteScrape, Fiber, Surf, Financial Datasets) |
| [Monid](https://monid.ai) | 768 | 36 | $0.006 | SEO and web data, people lookup, crypto (DataForSEO, Surf, Apify, Ahrefs, ContactOut) |
| [Alexandria](https://alexandria.firecrawl.dev) (Firecrawl) | 6,048 | 1,073 | $0.005 | products and prices, government records, media, finance (FRED, SEC, FDA, NHTSA, Influencers.club) |
| Direct: [Syntalic](https://syntalic.com) | 49 | 1 | $0.02 | retail shelf prices, promotions, share of shelf and social buzz for consumer brands |

Each source is called and paid its own way; a listing's `how` and `paid_from` say which:

| Source | How a call is placed | Paid from |
|---|---|---|
| Treg | `https://treg.to/call/<id>` | a Treg balance (`X-Treg-Token`), or a wallet over x402 or MPP |
| Orthogonal | `https://mono.orthogonal.com/pay/<path>` | a wallet, over x402 or MPP |
| Monid | `monid run -p <provider> -e <endpoint>` | a Monid workspace balance |
| Alexandria | Firecrawl's `alexandria_library_read` tool | Firecrawl credits |
| Direct | the provider's own URL | a wallet, over x402 or MPP |

The catalogs were captured into the research tables in `.oasis-research/` (one record per listing,
with its price, schemas and docs link; [HANDOVER.md](.oasis-research/HANDOVER.md) says how), and
`pnpm run build` reads them with no network. Refreshing a catalog means rerunning that capture. Direct
providers are listed in `.oasis-research/providers/providers.json` with a saved copy of each spec
(`node scripts/refresh-provider-specs.mjs` refreshes them); a provider that sells its own calls over
x402 or MPP joins with one line there. The federated crawl OASIS used before (CDP x402 Bazaar, mpp.dev,
pay.sh, x402scan) remains as `capindex ingest --crawl`.

## Use it as one agent tool

Drop the reference MCP server into any agent. **`oasis_discover` returns the right paid
endpoint for a task — plus a `next_steps` map to chain follow-ups — in a single call**: a flat,
ranked endpoint list with price + payment rails inline. When the request is a goal that takes several
calls, it also returns `recommended_workflows`: a recipe whose steps each come with a call judged to do
them ([docs/workflows.md](docs/workflows.md)). Works with any LLM provider.

A free hosted instance is live — no clone, no key:

```bash
claude mcp add --transport http oasis https://mcp.oasisindex.org/mcp
```

(or any MCP client: `{ "mcpServers": { "oasis": { "url": "https://mcp.oasisindex.org/mcp" } } }`).
Open + per-IP rate-limited, operated by the stewards as a convenience — **not** part of the
standard. To self-host the same image or run it locally over stdio, see [`mcp/`](mcp/) and
[`mcp/deploy/`](mcp/deploy/).

The server also exposes `oasis_search` (classify a query → task intents) and the
`oasis_taxonomy` / `oasis_validate` contribution tools. Teach your agent to call
`oasis_discover` first by dropping in [`mcp/skills/oasis.md`](mcp/skills/oasis.md) (Claude
Code: `~/.claude/skills/oasis/SKILL.md`).

## Quick start

No build needed to search or resolve — download `index.json.gz` (and `schemas.json.gz`, the endpoints'
request and response schemas) from the latest `oasis-index-*` [Release](https://github.com/Syntalic/OASIS/releases)
into `dist/`, gunzipped. To build the index yourself:

```bash
git clone https://github.com/Syntalic/OASIS.git && cd OASIS && pnpm install
pnpm run build    # ingest (Treg, Orthogonal, Monid, Alexandria + direct providers) → semantic bind (GOOGLE_API_KEY for gemini binding)
pnpm run embed    # vector index (104 curated intents, gemini-embedding-001)
pnpm test
```

CLI (`capindex`):

```bash
pnpm exec capindex search "cheapest airpods pro"             # vector search over curated intents
pnpm exec capindex resolve --intent commerce.compare_price   # endpoints that satisfy a task
pnpm exec capindex validate                                  # validate dist/index.json
pnpm exec capindex taxonomy --json                           # controlled vocab (to contribute)
pnpm exec capindex validate-source <intent.yaml>             # SAME check CI runs on a PR
```

## Why it holds up

On a battery of **real, colloquial tasks**, `oasis_discover` finds *and* picks a paid endpoint
in one call at **71% precision** and the **lowest token cost of every method tested** (vs
keyword and the semantic-spec approach third-party registries use). On held-out queries phrased
away from the labels it routes at **95% discover@1 / 99% discover@3** (vs 41% for keyword). Full
numbers, the comparison to the largest live x402 layers, and reproduction:
**[docs/eval_results.md](docs/eval_results.md)**.

## Contributing a service

OASIS scales by **LLM-assisted, contributor-funded curation**: the service owner binds their
own endpoints into the taxonomy (their LLM, their cost) and opens a PR; CI runs an objective
validation gate (`validate-source`). See
**[docs/contributing-capabilities.md](docs/contributing-capabilities.md)** (bind endpoints into
the ontology) and **[docs/authoring-openapi-specs.md](docs/authoring-openapi-specs.md)** (author
a discoverable spec that passes the quality gate and ranks well). A provider that sells its own calls
over x402 or MPP joins with one line in `.oasis-research/providers/providers.json` (see the authoring
guide), and a goal that takes several calls can be contributed as a recipe ([docs/workflows.md](docs/workflows.md)).

## Documentation

- **[docs/concepts.md](docs/concepts.md)** — start here: the data model + glossary (taxonomy, ontology, capability, domain, facet, entity, link, endpoint, binding)
- **[docs/taxonomy-methodology.md](docs/taxonomy-methodology.md)** — how an intent is assigned to a domain (the finance↔blockchain rule, when a domain is justified, the tie-breaker ladder)
- **[ARCHITECTURE.md](ARCHITECTURE.md)** — index-build pipeline, search/retrieval, ontology→endpoint wiring
- **[spec/traversal.md](spec/traversal.md)** — agent protocol: search → resolve → schema → execute
- **[docs/scaling.md](docs/scaling.md)** — the endpoint-atomic direction and why it scales
- **[docs/eval_results.md](docs/eval_results.md)** — full benchmarks: accuracy, token cost, generalization, the agent probe
- **[docs/contributing-capabilities.md](docs/contributing-capabilities.md)** — add a service (bind endpoints into the task ontology)
- **[docs/authoring-openapi-specs.md](docs/authoring-openapi-specs.md)** — author a discoverable OpenAPI spec (what the quality gate + ranker expect)
- **[docs/workflows.md](docs/workflows.md)** — recipes: writing one, how steps get their calls, how a request gets a recipe, running them live
- **[docs/index-snapshots.md](docs/index-snapshots.md)** — reproduce a pinned index anywhere (snapshot lock + restore)
- **[GOVERNANCE.md](GOVERNANCE.md)** · **[CONTRIBUTING.md](CONTRIBUTING.md)** — what OASIS is (and isn't), and how to contribute
- **[docs/OASIS-explainer.pdf](docs/OASIS-explainer.pdf)** — visual explainer deck

## License

MIT — see [LICENSE](LICENSE).
