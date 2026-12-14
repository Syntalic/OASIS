#!/usr/bin/env node
// Download each direct provider's published OpenAPI spec into .oasis-research/providers/ (network).
// The build reads these committed snapshots (src/ingest/providers.ts), so it stays offline; run this
// when a provider changes its spec, review the diff, then rebuild.
//
//   node scripts/refresh-provider-specs.mjs            # every provider in providers.json
//   node scripts/refresh-provider-specs.mjs syntalic.com
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { safeFetch } from "../dist/ingest/net-guard.js";
import { openapiCandidates } from "../dist/ingest/openapi-fetch.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const DIR = path.join(ROOT, ".oasis-research", "providers");
const LIST = path.join(DIR, "providers.json");
const only = new Set(process.argv.slice(2));
const file = JSON.parse(await readFile(LIST, "utf8"));
const today = new Date().toISOString().slice(0, 10);
const headers = { Accept: "application/json", "User-Agent": "oasis/0.1 (+https://github.com/Syntalic/OASIS)" };

for (const p of file.providers) {
  if (only.size && !only.has(p.vendor)) continue;
  let saved = false;
  for (const url of openapiCandidates(p.origin)) {
    try {
      const res = await safeFetch(url, { headers, signal: AbortSignal.timeout(30_000) });
      if (!res.ok) continue;
      const doc = JSON.parse(await res.text());
      if (!doc?.paths) continue;
      await writeFile(path.join(DIR, p.spec), JSON.stringify(doc));
      p.fetched_at = today;
      console.log(`${p.vendor}: ${Object.keys(doc.paths).length} paths from ${url}`);
      saved = true;
      break;
    } catch {
      /* next candidate */
    }
  }
  if (!saved) console.error(`${p.vendor}: no OpenAPI JSON found at ${p.origin}; kept the old snapshot`);
}
await writeFile(LIST, JSON.stringify(file, null, 2) + "\n");
