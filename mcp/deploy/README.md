# Hosting the OASIS reference MCP server

**This folder is operational tooling, not part of the OASIS standard.** The standard is the
task ontology, the JSON schemas (`spec/`), and the published index (`dist/`). The MCP server
(`mcp/`) is a *reference implementation*, and this folder is simply **how the OASIS stewards
deploy a free public instance of it**.

You need none of this to use OASIS: download the index from Releases, or run the server
locally over stdio (`mcp/server.mjs`). Hosting is a stewardship convenience — anyone may
self-host this exact image, or host it some other way. The standard never depends on any
particular endpoint being up.

## Design — follows Fly's remote-MCP blueprint

Per Fly's [remote MCP blueprint](https://fly.io/docs/blueprints/remote-mcp-servers/), this is
the **multi-tenant** pattern (one shared app, many users) — the right fit for a **read-only
public index**: there's no per-user state or isolation, so the single-tenant / per-user-machine
pattern doesn't apply. It is a single **Streamable-HTTP endpoint** (`/mcp`) with optional
bearer-token auth — the blueprint's "MCP Server App."

We expose the **standard** MCP Streamable HTTP transport (`mcp/http-server.mjs`), so any
compliant client connects with just a URL + token — **no `fly mcp proxy` shim required**.
(That shim, and Fly's experimental `fly mcp wrap`, exist for clients that can't do
remote/authenticated HTTP; a fine fallback, but we don't require it for a public endpoint.)

## Files

- `Dockerfile`: Debian Node. It installs the runtime deps, copies in the prebuilt `dist/` index, and
  re-embeds the curated capabilities with the `GOOGLE_API_KEY` build secret, so the image's vectors
  match the server's query embedder. **The build context is the repo root.**
- `fly.toml`: a `shared-cpu-1x` / 1 GB machine kept warm (`min_machines_running = 1`), a `/health`
  check and a per-IP rate limit. Fly also keeps a second machine stopped as a standby.
- `.dockerignore` lives at the **repo root** (that's the build context). It leaves out what the image
  never uses (`.oasis-research/`, `dist/cache`, `dist/endpoints.json`, `dist/lance`, `dist/eval-catalog`,
  the sources and docs), which keeps the upload to about 130 MB.

## Deploy

From the **repo root**, with the whole index built (the order in `CLAUDE.md` → Release & deploy):

```bash
set -a; . ./.env; set +a                 # GOOGLE_API_KEY (and AI_GATEWAY_API_KEY to vet recipe steps)
pnpm install && pnpm run build && pnpm run embed && pnpm run build:endpoint-index
pnpm run build:health                    # dist/endpoint-health.json: dead hosts and calls the server drops
pnpm run build:workflows                 # dist/workflows.json: the recipes and each step's vetted calls
```

Then, once per app, and on each deploy:

```bash
fly apps create oasis-mcp                                       # claim the app name (once)
fly secrets set OASIS_AUTH_TOKEN=$(openssl rand -hex 24) -a oasis-mcp   # optional bearer auth
fly secrets set AI_GATEWAY_API_KEY="$(pbpaste)" -a oasis-mcp    # optional, copy the key first: Jev ranks oasis_discover and picks the recipe
fly deploy --config mcp/deploy/fly.toml --build-secret GOOGLE_API_KEY="$GOOGLE_API_KEY"   # remote builder → linux/amd64
fly certs add mcp.oasisindex.org -a oasis-mcp                   # custom domain (optional)
curl -s https://oasis-mcp.fly.dev/health                        # expect {"status":"ok",...}; then try oasis_discover
```

- **The AI Gateway key** is optional. Without it, `oasis_discover` keeps the vector order and recipes
  match on goal similarity alone, which finds fewer of them (`eval/workflows/README.md`). With it, every
  request to the server bills that key. The hosted instance has it set. Setting a secret restarts the
  machines with the same image; no rebuild. Don't type `<key>` literally: in zsh, `<key>` reads a file.
- **Deploy before you pin.** Check `/health` and a few `oasis_discover` calls on the live server, then run
  `scripts/snapshot/publish.sh`, so the Release records what is confirmed running.
- **Warm** (default, no cold start): `min_machines_running = 1` (~$5–8/mo for shared-cpu-1x / 1 GB).
- **Cheapest** (scale to zero): set `min_machines_running = 0` and `auto_stop_machines = "suspend"`
  in `fly.toml` — a few-second cold start to load the model + index on the first request after idle.

Client config once live:

```json
{ "mcpServers": { "oasis": { "url": "https://mcp.oasisindex.org/mcp",
    "headers": { "Authorization": "Bearer <token>" } } } }
```

## Reproducible index (deploy from a pinned snapshot)

The image ships the `dist/` on the build machine (`COPY dist ./dist`). To deploy exactly the pinned index
instead, restore it first, then build the files the Release does not hold:

```bash
scripts/snapshot/restore.sh      # dist/index.json + schemas.json from the pin in dist-snapshot.lock.json, re-bound and embedded
pnpm run build:endpoint-index    # the int8 endpoint index the server loads
pnpm run build:health            # liveness changes, so this is rebuilt rather than pinned
pnpm run build:workflows         # recipes; Jev re-vets the steps when AI_GATEWAY_API_KEY is set
fly deploy --config mcp/deploy/fly.toml --build-secret GOOGLE_API_KEY="$GOOGLE_API_KEY"
```

See `docs/index-snapshots.md`. Pin a new snapshot with `scripts/snapshot/publish.sh` after the deploy checks pass.
