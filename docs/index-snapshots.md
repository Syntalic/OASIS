# Reproducible index snapshots

The OASIS index (`dist/index.json`) is **build output**: gitignored, and rebuilt on the machine that deploys.
The deploy ships that machine's **pre-built `dist/`** (`mcp/deploy/Dockerfile` `COPY dist ./dist`), so once
the worktree is gone, the exact deployed index is gone with it unless it was pinned.

`pnpm build` reads the four curated catalogs and the direct providers from research tables committed in
`.oasis-research/`, with no network, so two builds of one commit start from the same listings. The binding
and the vectors come from Gemini, though, and the old source, the federated crawl (`ingest --crawl`), gave
about 50% different indexes from one build to the next. A pin keeps the exact bytes that were deployed.

## The fix: pin a snapshot, deploy from it, eval against it

1. **Pin** the deployed build as a versioned **GitHub Release** (`oasis-index-<date>-<sha>`, with
   `index.json.gz` and `schemas.json.gz`), tagged to the commit, and record it in the committed
   **`dist-snapshot.lock.json`** (the tiny in-git pointer).
2. **Restore** anywhere, even with every worktree deleted: `git checkout <commit>` (reads the lock), then
   `scripts/snapshot/restore.sh` (downloads the assets, checks their sha256, and rebuilds with
   `ingest --snapshot` → `enrich` → `embed`, no crawl). `dist/` stays derivable; the lockfile and the
   Release are the source of truth.
3. **Deploy from the same snapshot**, so deployed index ≡ eval index ≡ pinned snapshot.

The Release holds the index and its schemas only. Three files the server also reads are rebuilt, not
pinned: `dist/endpoint-index.i8.*` (derived from the index), `dist/endpoint-health.json` (liveness changes
over time) and `dist/workflows.json` (the recipes; Jev re-vets each step when `AI_GATEWAY_API_KEY` is set).
(Releases, not Git LFS: the snapshot is ~44 MB, ~4.4 MB gzipped. Release assets avoid LFS quota and match
the "download the prebuilt index from Releases" convention.)

## Commands

```bash
# After the deploy is verified (/health + oasis_discover on the live server), pin it:
scripts/snapshot/publish.sh          # creates Release oasis-index-<date>-<sha> + writes dist-snapshot.lock.json
git add dist-snapshot.lock.json && git commit -m "chore: pin index snapshot <tag>"

# Reproduce the pinned index anywhere (worktree-deletion-proof):
scripts/snapshot/restore.sh          # gh download + ingest --snapshot + enrich + embed  (needs GOOGLE_API_KEY)
```

Run `publish.sh` on the commit that is on `main`, such as the merge commit: `gh release create` tags the
default branch's head, and the tag name and `built_from_commit` use the local `HEAD`.

## Deploy

Deploy first and pin after (`CLAUDE.md` → Release & deploy). To redeploy a pinned index, restore it and
rebuild the unpinned files before `fly deploy`:

```bash
scripts/snapshot/restore.sh && pnpm run build:endpoint-index && pnpm run build:health && pnpm run build:workflows
fly deploy --config mcp/deploy/fly.toml --build-secret GOOGLE_API_KEY="$GOOGLE_API_KEY"   # Dockerfile COPY dist now copies the pinned index
```

## Eval (dogfooding harness)

The dogfooding ruler must run against the **pinned** index so its numbers predict production. Run the local
MCP off the restored `dist/` (or a server pointed at it); control and treatment then share one index, so A/B
deltas are pure code effects. See `Dogfooding-OASIS/reports/oasis-implementation-plan.md`.
