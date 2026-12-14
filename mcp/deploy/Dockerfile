# syntax=docker/dockerfile:1
# OASIS reference MCP server (Streamable HTTP) — how the stewards host the free public
# instance. NOT part of the OASIS standard; anyone may self-host this image or host
# differently. Build CONTEXT is the REPO ROOT (needs package.json, dist/, mcp/):
#   fly deploy --config mcp/deploy/fly.toml        # run from the repo root
#
# Debian-based Node, NOT Alpine: the native @lancedb/lancedb and onnxruntime
# (via @xenova/transformers) binaries need glibc. Build the index first on your
# machine (GOOGLE_API_KEY required — gemini powers the semantic binder + embeddings):
#   GOOGLE_API_KEY=... pnpm install && pnpm build && pnpm embed && pnpm build:endpoint-index \
#     && pnpm build:health && pnpm build:workflows
# `pnpm build` = tsc → `cli.js ingest` (the four curated catalogs + direct providers, read from the
#   research tables in .oasis-research/, no network → dist/index.json) → `enrich-facets` (semantic
#   binder binds endpoints→intents + materializes). `pnpm embed` builds the LanceDB capability vectors;
#   `build:endpoint-index` quantizes the f32 endpoint-vector cache into the ~86MB int8
#   dist/endpoint-index.i8.* the gated endpoint arm loads (src/endpoint-arm.ts). `build:health` writes
#   dist/endpoint-health.json (dead hosts and calls to drop) and `build:workflows` dist/workflows.json
#   (the recipes behind recommended_workflows); the server reads both from dist/.
FROM node:22-slim

# libgomp1: required by onnxruntime-node. ca-certificates: HTTPS model download.
RUN apt-get update \
  && apt-get install -y --no-install-recommends ca-certificates libgomp1 \
  && rm -rf /var/lib/apt/lists/*

ENV NODE_ENV=production
WORKDIR /app

# 1) Root runtime deps. Use npm here (the repo uses pnpm for dev): npm runs dependency
#    build scripts by default, so sharp's native binary builds cleanly. pnpm 11 gates
#    build scripts, which blocks sharp — and @xenova/transformers require()s sharp at
#    import even for text embeddings, so it must be present or the server won't start.
COPY package.json ./
RUN npm install --omit=dev --no-audit --no-fund

# 2) MCP server deps (@modelcontextprotocol/sdk).
COPY mcp/package.json mcp/package-lock.json ./mcp/
RUN cd mcp && npm ci --omit=dev

# 3) Prebuilt index + compiled JS. The server loads index.json + the LanceDB table + the
#    int8 endpoint index (dist/endpoint-index.i8.*, for the gated arm). Drop the big
#    published-artifact duplicates and the host-built F32 vector cache (dist/cache, ~344MB)
#    — the int8 index supersedes it at runtime; KEEP dist/endpoint-index.i8.*.
COPY dist ./dist
RUN rm -f dist/endpoints.json dist/providers.json && rm -rf dist/lance dist/cache

# 4) Taxonomy sources the SERVER reads at runtime (not just at build):
#      - ontology/intents — loaded synchronously at startup by curated-search.js (tools.mjs
#        builds capById from it on import; missing dir => ENOENT crash on boot)
#      - spec/*.json schemas + ontology/intents — used by oasis_taxonomy / oasis_validate /
#        oasis_validate_binding
#    Both are tiny and required. (dist/cli.js embed in step 6 reads only dist/index.json.)
COPY ontology ./ontology
COPY spec ./spec

# 5) Server source.
COPY mcp ./mcp

# 6) Re-embed the curated capabilities INSIDE the image: regenerates dist/lance for THIS
#    platform and fails the build early if retrieval is broken. Reads dist/index.json only.
#    GOOGLE_API_KEY is passed as a BUILD SECRET so the table is built with the SAME embedder
#    the server uses at runtime (gemini-embedding-001, 3072-dim). Without it the table would
#    be MiniLM 384-dim and every gemini query would dimension-mismatch into the keyword
#    fallback. Absent secret => keyless MiniLM build (dev/offline). Deploy with:
#      fly deploy --config mcp/deploy/fly.toml --build-secret GOOGLE_API_KEY=$GOOGLE_API_KEY
RUN --mount=type=secret,id=GOOGLE_API_KEY \
    GOOGLE_API_KEY="$(cat /run/secrets/GOOGLE_API_KEY 2>/dev/null || true)" \
    node dist/cli.js embed --scope curated

ENV PORT=8080
EXPOSE 8080
CMD ["node", "mcp/http-server.mjs"]
