# OASIS — agent & contributor guide

Vendor-neutral discovery layer for **paid** HTTP APIs (x402 / MPP): a task ontology, a
payment-aware endpoint index, JSON schemas, and a reference MCP server that maps a
natural-language task to the right paid endpoint. Not a hosted product. See
[README.md](README.md) for the overview and [ARCHITECTURE.md](ARCHITECTURE.md) for the design.

## Setup

- **Package manager: pnpm** (`pnpm@11.7`; `corepack enable`). Node ≥ 20. Don't use npm/yarn at the repo root.
- `pnpm install`

## Build & run

```bash
pnpm run build      # tsc → ingest (four curated catalogs + direct providers) → enrich (semantic bind + catalog seeds) → dist/index.json
pnpm run embed      # LanceDB vectors for the curated intents
pnpm test           # full suite (needs a built index)
pnpm run test:unit  # fast, index-free subset (what CI runs)
```

- **`GOOGLE_API_KEY` is required for a production build** — gemini powers the semantic binder + embeddings. Without it the build falls back to local MiniLM (dev/offline): fine for iterating, but the shipped index is gemini.
- **No build needed just to search/resolve** — download `dist/index.json` (+ siblings) from [Releases](https://github.com/Syntalic/OASIS/releases). `dist/` is gitignored (build output).
- `pnpm run build` reads the four curated catalogs (Treg, Orthogonal, Monid, Alexandria) from the research tables committed in `.oasis-research/` (no network; one record per listing, every listing kept; see `src/ingest/catalogs.ts` and `.oasis-research/HANDOVER.md`). Refreshing the catalogs means rerunning that research pipeline. Providers that sell their calls themselves (catalog `direct`, e.g. Syntalic) come from `.oasis-research/providers/providers.json` plus a saved copy of each spec; refresh the copies with `node scripts/refresh-provider-specs.mjs [vendor]` (network) and commit them. The old federated crawl is `node dist/cli.js ingest --crawl` (network; varies run-to-run), or `ingest --snapshot <merged.json>` from a saved crawl.

## Reference MCP server

```bash
GOOGLE_API_KEY=... PORT=8899 node mcp/http-server.mjs   # Streamable HTTP at /mcp
```

With `AI_GATEWAY_API_KEY` set, `oasis_discover` has Jev (TypeSafe, through the Vercel AI Gateway) judge its 25
nearest calls and orders by that (`mcp/rerank.mjs`; `OASIS_RERANK=0` turns it off). Without the key it keeps
the vector order. Measure ranking changes with `scripts/eval-catalog.mjs` (see `eval/catalog/README.md`).
The same key lets Jev decide which workflow recipe (`ontology/workflows/`) a request wants, and lets
`pnpm run build:workflows` vet each recipe step's calls; score recipe matching with `scripts/eval-workflows.mjs`
(see `eval/workflows/README.md`). Writing and running recipes: [docs/workflows.md](docs/workflows.md).

Tools: **`oasis_discover`** (start here — endpoints + next_steps in one call), `oasis_search`
(classify-only utility), `oasis_taxonomy`, `oasis_validate`. (`oasis_find` / `oasis_next` /
`oasis_resolve` / `oasis_validate_binding` remain as deprecated aliases.) Hosted instance:
`https://mcp.oasisindex.org/mcp` (Fly app `oasis-mcp`; it has `AI_GATEWAY_API_KEY` set, so Jev ranks and picks recipes there). Drop-in agent skill: [`mcp/skills/oasis.md`](mcp/skills/oasis.md).

## Release & deploy (run LOCALLY — no CI workflow, no secrets in this public repo)

A snapshot is pinned **intentionally** (a validated rebuild), not on every push. There is **no GitHub Action** for this and **no env keys
in the repo** — `GOOGLE_API_KEY` lives only in your local `.env` (gitignored; never commit it),
and Fly auth comes from your local `fly auth`. Load the key per shell with `set -a; . ./.env; set +a`.

**Deploy BEFORE you publish.** Verify the index is healthy in prod *first*, then pin it — so the
Release + lockfile record what's confirmed running, not a bet. The deploy doesn't depend on the
Release (`mcp/deploy/Dockerfile` does `COPY dist ./dist` — it ships your local `dist/` directly),
so publishing first only risks leaving a public Release + a committed pin that prod can't serve.

```bash
# 1. Build the index (gemini — needs GOOGLE_API_KEY from .env)
set -a; . ./.env; set +a
pnpm run build                 # tsc → ingest (catalogs + direct providers) → enrich-facets (bind + catalog seeds + host_breadth)
pnpm run embed                 # LanceDB curated-capability vectors
pnpm run build:endpoint-index  # quantized int8 endpoint-arm index
pnpm run build:health          # dist/endpoint-health.json — unpaid liveness probe → per-host verdicts, plus eval/workflows/live-outcomes.json; server drops dead hosts (OASIS_HEALTH_GATE=0 to disable). Free (no key). Refresh periodically — liveness decays.
pnpm run build:workflows       # dist/workflows.json (recipes + goal embeddings for recommended_workflows); after build:health, whose live outcomes order each step's calls

# 2. (optional) validate before shipping — CI gate + your eval harness

# 3. Deploy to Fly and VERIFY (build context = repo root; ships the prebuilt dist)
fly deploy --config mcp/deploy/fly.toml --build-secret GOOGLE_API_KEY="$GOOGLE_API_KEY"   # uploads ~130 MB (.dockerignore)
curl -s https://oasis-mcp.fly.dev/health    # expect {"status":"ok",...}; then sanity-check oasis_discover
# AI_GATEWAY_API_KEY is a Fly secret, set once (Jev ranks and picks recipes in prod); changing it needs no rebuild:
#   fly secrets set AI_GATEWAY_API_KEY="$(pbpaste)" -a oasis-mcp

# 4. Only after prod is healthy, and from the commit on main (the PR's merge commit): pin the snapshot
#    (GitHub Release + in-git pointer), then commit it to main
scripts/snapshot/publish.sh    # creates Release oasis-index-<date>-<sha> + writes dist-snapshot.lock.json
git add dist-snapshot.lock.json && git commit -m "chore: pin index snapshot <tag>" && git push
```

> ⚠️ **Only for `ingest --crawl` (the old crawl source):** build into `dist/` with the CURRENT index present — never a fresh/empty dir.
> x402scan origins (~1k endpoints) have no live discovery: `ingest` self-sustains them by reading the
> x402scan-tagged records from the prior `index.json` in the **output dir** (`src/ingest/discover.ts`,
> `// TODO: live sitemap`). Crawl into an empty dir and they silently vanish from the index. If you must
> rebuild elsewhere, seed the output dir with the live index first (`scripts/snapshot/restore.sh`), or
> union the fresh crawl with the prior index's x402scan records before enrich.

Reproduce a pinned index anywhere (worktree-deletion-proof): `scripts/snapshot/restore.sh`
(reads `dist-snapshot.lock.json` → downloads the Release assets → deterministic no-crawl rebuild). The Release
holds `index.json` and `schemas.json` only: run `build:endpoint-index`, `build:health` and `build:workflows` after it
before a deploy.
Details: [docs/index-snapshots.md](docs/index-snapshots.md), [mcp/deploy/README.md](mcp/deploy/README.md).

## CLI

`pnpm exec capindex <search|resolve|validate|validate-source|taxonomy|validate-binding|ingest|embed|stats> …` (see README → CLI).
`capindex validate-source <intent.yaml>` is the exact gate CI runs on a contributed intent.

## Layout

| Dir | What |
|-----|------|
| `src/` | Indexer, CLI, search, embed, ingest, eval (TypeScript → `dist/`) |
| `ontology/intents/` | Curated task capabilities (YAML) — the controlled vocabulary |
| `spec/` | JSON schemas + entity vocab + traversal protocol |
| `mcp/` | Reference MCP server (`http-server.mjs`) + agent skills |
| `eval/` | Golden + messy query sets for the benchmarks |
| `dist/` | Build output — **gitignored, never commit** |
| `docs/` | Architecture, benchmarks, proposals (incl. `docs/proposals/`) |

## Conventions

- Match the surrounding style; keep changes minimal. Never commit `dist/` or `dist-pinned/` (gitignored build output).
- Publishing a paid API so OASIS can find it: [docs/authoring-openapi-specs.md](docs/authoring-openapi-specs.md). Binding endpoints into the ontology: [docs/contributing-capabilities.md](docs/contributing-capabilities.md).
- CI (`.github/workflows/ci.yml`): `build:ts` → `test:unit` → `validate-source` → `validate-binding`. Run those locally before a PR. (No offline end-to-end build in CI — the production pipeline is network-bound; the full build runs locally/at deploy.)
