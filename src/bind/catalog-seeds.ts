import type { EndpointRecord } from "../core/types.js";

/**
 * Apply the categories seeded on catalog listings (src/ingest/catalogs.ts) over the semantic
 * binder's result. Runs after `bindEndpointsByEmbedding`, before authored bindings.
 *
 *  - From the job table (a reviewed rule per Treg job): the listing's categories are the seed.
 *    An empty seed means the job was reviewed and fits no category, so the binder's guess is cleared.
 *  - From Jev (calls with no job, picked at the calibrated thresholds): the seed replaces the guess.
 *  - Otherwise (a Jev candidate below the bar, or no answer): the binder decides.
 *
 * Seeded ids not in the curated list are dropped, so a stale research table can't bind to a
 * category that no longer exists.
 */
export function applyCatalogSeeds(
  endpoints: EndpointRecord[],
  known: ReadonlySet<string>,
): { seeded: number; cleared: number; unknown: number } {
  let seeded = 0;
  let cleared = 0;
  let unknown = 0;
  for (const ep of endpoints) {
    const seed = ep.catalog?.intent_seed;
    if (!seed) continue;
    const ids = seed.intents.filter((id) => known.has(id));
    unknown += seed.intents.length - ids.length;
    if (ids.length) {
      ep.capabilities = ids;
      seeded += 1;
    } else if (seed.from === "job" && seed.intents.length === 0) {
      ep.capabilities = [];
      cleared += 1;
    }
  }
  return { seeded, cleared, unknown };
}
