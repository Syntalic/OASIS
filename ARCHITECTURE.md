# OASIS Architecture

High-level design of how OASIS discovers paid HTTP APIs (x402 and MPP) for agentic commerce.
This describes the **current** index-build + traversal implementation; for the direction the
project is heading (endpoint-atomic retrieval, the one-hop `oasis_discover`, LLM-assisted
distributed curation), see [docs/scaling.md](docs/scaling.md).

## Agent traversal protocol

Agents use progressive disclosure: search globally, resolve one endpoint, fetch schema on demand, then execute with the right payment rail.

```mermaid
flowchart LR
  subgraph agent["Agent"]
    Q["Natural-language task"]
    S["1. Search"]
    R["2. Resolve"]
    SC["3. Schema"]
    X["4. Execute"]
  end

  subgraph oasis["OASIS index (dist/)"]
    CAP["capabilities.json<br/>104 curated intents"]
    EP["endpoints.json<br/>~13k catalog listings"]
    IDX["index.json<br/>full bundle"]
  end

  subgraph origin["API origin"]
    OAPI["openapi.json"]
    API["HTTP endpoint"]
  end

  subgraph payment["Payment rails"]
    X402["x402<br/>X-Payment header"]
    MPP["MPP<br/>X-MPP-Session"]
  end

  Q --> S
  S --> CAP
  S --> EP
  S --> IDX
  S --> R
  R -->|"origin, path, method,<br/>price_usd, rails"| SC
  SC --> OAPI
  SC --> X
  X --> API
  API --> X402
  API --> MPP
```

| Step | Input | Output | Source |
|------|-------|--------|--------|
| Search | NL query | Ranked intents + endpoints | `capabilities.json`, `endpoints.json` |
| Resolve | Intent ID or endpoint ID | Concrete origin, path, payment metadata | Index record + `satisfies[]` wiring |
| Schema | Endpoint ID | Request/response JSON Schema | `schemas.json` beside the index (content-addressed refs on each record, served by `oasis_schema`), captured from the catalog's or provider's spec |
| Execute | The listing's call line + body | API response | x402 or MPP client, or the catalog's own route (Monid CLI, Firecrawl's `alexandria_library_read`, a catalog account) |

---

## Index build pipeline

The production build is `pnpm build` = **`capindex ingest`** (read the four curated catalogs from the research tables in `.oasis-research/`, plus the published specs of providers that sell their calls themselves in `.oasis-research/providers/` → one record per listing → `dist/index.json`) followed by **`enrich-facets`** (semantic endpoint→intent binding, the seeded categories applied over it, + `satisfies[]` materialization). `capindex ingest --crawl` keeps the old federated crawl (CDP x402 Bazaar, mpp.dev, pay.sh, x402scan, each origin's `/openapi.json`, then the quality gate).

```mermaid
flowchart TB
  subgraph catalogs["Sources — four curated catalogs of paid APIs"]
    TR["Treg<br/>treg.to/call/&lt;id&gt;"]
    OR["Orthogonal<br/>mono.orthogonal.com/pay/…"]
    MO["Monid<br/>monid run -p -e"]
    AX["Alexandria<br/>alexandria_library_read"]
  end

  subgraph direct["Direct providers"]
    DP["providers.json + a saved OpenAPI spec<br/>x-payment-info per operation"]
  end

  subgraph research[".oasis-research/ (committed tables)"]
    RT["listings · vendors · prices in USD<br/>calls across catalogs · default per call<br/>categories from the job table and Jev"]
  end

  subgraph ingest["ingest/catalogs.ts"]
    REC["one EndpointRecord per listing<br/>catalog · vendor · call_id · price<br/>how to call · paid_from · default"]
    PR["ingest/providers.ts<br/>each paid operation → catalog 'direct'"]
    ID["id.ts<br/>sha256(origin|method|path)"]
  end

  subgraph bind["Semantic bind (enrich-facets.ts)"]
    EM["embed endpoints + curated intents<br/>gemini-embedding-001"]
    BE["bind-endpoints.ts<br/>dense floor + strong-sparse promotion"]
    SD["catalog-seeds.ts<br/>job-table / Jev categories override"]
    MAT["materialize-satisfies.ts<br/>satisfies[] per intent"]
  end

  subgraph out["dist/ artifacts"]
    IJ["index.json<br/>(+ endpoints / capabilities)"]
  end

  TR --> RT
  OR --> RT
  MO --> RT
  AX --> RT
  RT --> REC --> ID
  DP --> PR --> ID
  ID --> EM --> BE --> SD --> MAT --> IJ
```

**Key design choices**

- **Origin-centric IDs** — `sha256(origin|method|path)`; no vendor-specific ID logic. For Monid and Alexandria listings the origin and path are an identity (`https://monid.ai/<provider><endpoint>`, `https://alexandria.firecrawl.dev/<provider>/<capability>`), not a URL; the record's `catalog.call` says how to place the call.
- **Ingest, don't own** — index what four curated catalogs sell (Treg, Orthogonal, Monid, Alexandria), keep every listing, and say for each which catalog sells it, at what price, which is the default for its call, and how it is paid (wallet over x402/MPP, a catalog account, or credits). A provider that sells its own calls joins as catalog `direct`: its saved spec's priced operations become listings with the provider's own URL, paid from a wallet. Publish a neutral `dist/`.
- **One discovery standard** — parse the `draft-payment-discovery-00` shape (`x-payment-info.offers`, `x-service-info`, a required `402`); x402 and MPP are the same standard, validated against the Appendix C/D JSON Schemas in `spec/`.
- **Quality gate at ingestion** — drop stubs, meta paths, content-free boilerplate, and too-thin records before they enter the index; keep a completeness score + ranking flags. What authors should do to pass it: [docs/authoring-openapi-specs.md](docs/authoring-openapi-specs.md).
- **OpenAPI is source of truth** — index holds summaries and payment facets, not full schemas.
- **Payment rails as siblings** — x402 and MPP live under `payment.rails[]` on each endpoint.

---

## Search & retrieval

Search maps a natural-language task to ranked capability intents (and optionally raw endpoints). Hybrid mode fuses keyword and vector recall.

```mermaid
flowchart TB
  Q["NL query"]

  subgraph keyword["Keyword search (search.ts)"]
    TOK["Tokenize + stopword filter"]
    CAPS["Score curated capabilities<br/>label, aliases, intent ID"]
    EPS["Score endpoint search_text<br/>summaries, paths"]
    KW["Ranked keyword hits"]
  end

  subgraph vector["Vector search (optional, --hybrid)"]
    EMB["embed/embedder.ts<br/>text embeddings"]
    LANCE["embed/lance-index.ts<br/>LanceDB table"]
    VEC["Vector nearest-neighbors<br/>104 curated intents"]
  end

  subgraph fusion["Hybrid fusion (search-hybrid.ts)"]
    RRF["Caps-first RRF<br/>keyword×1 + vector×2"]
    OUT["Merged SearchHit[]"]
  end

  Q --> TOK
  TOK --> CAPS --> KW
  TOK --> EPS --> KW

  Q --> EMB --> LANCE --> VEC

  KW --> RRF
  VEC --> RRF
  RRF --> OUT
```

**Search hit kinds**

| `kind` | Meaning |
|--------|---------|
| `capability` | Curated task intent — preferred entry point for resolve |
| `endpoint` | Direct endpoint row — fallback when no intent matches |

Capability hits carry a `capability_id`; resolve expands `satisfies[]` into concrete endpoints ranked by **task fit** (intent-id + label/alias vocabulary + the query), with the neutral quality prior as a tiebreaker.

---

## Ontology → endpoint wiring

Curated intents are provider-agnostic task definitions. Endpoints are bound to capabilities by
the **semantic binder** (`embed/bind-endpoints.ts`): every endpoint and every curated intent is
embedded (`gemini-embedding-001`) and bound by dense similarity above a floor, with a
**strong-sparse promotion** path that rescues endpoints the dense floor misses but whose sparse
(lexical) signal is strong. This binding runs in the production build via **`enrich-facets`**,
written onto each endpoint as `endpoint.capabilities[]`; `materialize-satisfies.ts` then derives
each intent's `satisfies[]`. Binding is semantic-only.

```mermaid
flowchart LR
  subgraph intent["Curated intent (YAML)"]
    ID2["id: data.weather_forecast"]
    LB["label + aliases + facets"]
  end

  subgraph bind["bindEndpointsByEmbedding()"]
    M["Bind endpoints → capabilities<br/>(semantic / embedding; strong-sparse promotion)"]
    C["endpoint.capabilities[]"]
  end

  subgraph rank["select-policy.ts"]
    N["Task-fit ranking<br/>intent-id + vocab + query;<br/>neutral prior = tiebreaker"]
    TOP["satisfies[] (ranked)"]
  end

  subgraph wire["Index wiring"]
    SAT["capabilities.json<br/>satisfies[] = origin+method+path"]
    REV["endpoint.capabilities[]<br/>reverse link"]
  end

  ID2 --> M
  LB --> M
  M --> C --> N --> TOP --> SAT
  C --> REV
```

**Resolve path** (`capindex resolve --intent <id>`, and the `oasis_discover` server tool):

1. Load the intent and map its `satisfies[]` to concrete endpoints via `sha256(origin|method|path)`.
2. Rank by **task fit** (`resolveEndpointsForQuery`): intent-id tokens (`weather_forecast`
   → weather/forecast) dominate, matched against each endpoint's own summary/path, plus the
   label/alias vocabulary and the user query; the neutral quality prior only breaks ties.
3. Two precision signals layer on top (`select-policy.ts`):
   - **Catch-all (breadth) penalty** — a host bound to many intents (`host_breadth`; e.g.
     `2s.io` ~54, `agentutility` ~53) is a generic multi-tool whose broad endpoints crowd
     specialist buckets. It is down-weighted **only when it has zero id-token match** to the
     routed intent, so a catch-all that genuinely does the task (its image endpoint in
     `image_generate`) keeps full score while its off-task endpoint (domain-availability in
     `whois_lookup`) is demoted. `host_breadth` is computed at build (`enrich-facets.ts`).
   - **Semantic rescue** — a small query↔endpoint cosine term (reusing the live query
     embedding against the precomputed endpoint vectors) lifts a **specialist** buried by a
     synonym gap; gated to low-breadth hosts so it can't ride a catch-all into a specialist bucket.
4. Return origin, path, `payment.rails`, `price_usd`, `openapi_url`.

**Endpoint arm + consensus** (`bind/endpoint-arm.ts`, `oasis_discover`): when the router is a
near-tie (the right endpoints may be mis-routed or mis-bound), a direct query→endpoint cosine
search over the whole corpus supplements concentration. It is **confidence-gated** (only on a
thin routing margin), always **drops thin/no-spec rows** (no declared 200, no inputs), and —
the **consensus rule** — keeps resolve's rank-1 when the arm corroborates it (its host appears in
the arm hits): resolve's id-token fit beats the arm's pure cosine for distinctions the cosine
clusters over (price-*history* vs current-price), while a true routing mis-pick (resolve's #1
absent from the arm) is still fully rescued.

> The serve-time ranking constants (breadth/semrank weights, arm gate) are tuned defaults and
> env-overridable (`OASIS_BREADTH_PENALTY`, `OASIS_SEMRANK_WEIGHT`/`_FLOOR`, `OASIS_MARGIN_GATE`,
> …). `oasis_discover` returns up to **12** ranked endpoints by default.

---

## Workflow recipes and the health sidecar

A recipe (`ontology/workflows/*.yaml`) is a plan for a goal that takes several calls. `build:workflows` runs
discover on each step's `do` text and keeps the calls Jev judges to do it, in `dist/workflows.json`. At serve
time `oasis_discover` matches the request to a recipe (Jev over the nearest three, or a cosine gate without a
key) and returns it in `recommended_workflows`, each step with its best call for this request and up to two
alternatives. `build:health` writes `dist/endpoint-health.json`: hosts an unpaid probe found dead, plus
listings that live recipe runs (`eval/workflows/live-outcomes.json`) found dead or refusing a wallet. Dead
listings are dropped; wallet-refused ones rank last. Details: [docs/workflows.md](docs/workflows.md).

---

## Evaluation harness

Benchmarks measure whether `search → resolve` finds the right paid API for natural-language queries.

```mermaid
flowchart LR
  subgraph queries["eval/"]
    MQ["messy-queries.json<br/>63 hand-written NL queries"]
    GQ["queries.json<br/>644 golden queries"]
  end

  subgraph modes["Discovery modes"]
    KW2["endpoint keyword only"]
    PS2["pay-skills slice"]
    FULL["OASIS full index"]
    HYB["OASIS + hybrid RRF"]
    EXT["external APIs<br/>x402scan, mpp.dev, CDP Bazaar"]
  end

  subgraph metrics["eval/metrics.ts"]
    D3["discover@3"]
    D1["discover@1"]
    MRR["discover MRR"]
    RES["resolve accuracy<br/>111/111 intents"]
  end

  MQ --> modes
  GQ --> modes
  modes --> D3
  modes --> D1
  modes --> MRR
  FULL --> RES
```

---

## Project layout

```
spec/                  JSON schemas + traversal protocol
ontology/intents/      Curated capability definitions (YAML)
ontology/workflows/    Recipes: multi-call plans returned as recommended_workflows (YAML)
src/                   Indexer, CLI, search, embed, eval, validate (TypeScript)
dist/                  Built artifacts (endpoints, capabilities, index)
eval/                  Benchmark query sets; eval/workflows/ holds the recipe battery and live-run outcomes
mcp/                   Reference MCP server (oasis_discover + contribution tools), agent probe, A/B harness
docs/                  Benchmarks, scaling thesis, contribution guide
```

The full benchmark suite (curated, held-out generalization, multi-label, and the end-to-end
agent probe / token-cost A/B) is documented in [docs/eval_results.md](docs/eval_results.md).
See [spec/traversal.md](spec/traversal.md) for the agent protocol, [README.md](README.md) for
CLI usage, and [docs/scaling.md](docs/scaling.md) for the architecture direction.