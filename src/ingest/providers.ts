/**
 * Direct source: paid APIs that publish their own OpenAPI spec with x402/MPP prices, and sell their
 * calls themselves rather than through one of the four catalogs. Each becomes a listing in the
 * pseudo-catalog `direct`: the provider's own URL, paid from a wallet over the rails its spec declares.
 *
 * The build reads committed snapshots, as it does the catalogs' research tables, so it needs no
 * network: `.oasis-research/providers/providers.json` names each provider and its spec file, and
 * `scripts/refresh-provider-specs.mjs` downloads the specs again. Only operations that declare a
 * payment are kept (OASIS indexes paid calls); each still passes the same quality gate as any record.
 */
import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import path from "node:path";
import type { CatalogListing, EndpointRecord } from "../core/types.js";
import { isSafeId } from "./catalogs.js";
import { parseOpenApi } from "./openapi-parser.js";
import { SchemaCollector } from "./schema-store.js";

export interface ProviderEntry {
  /** The vendor as the catalogs name one: its domain ("syntalic.com"). */
  vendor: string;
  /** Display name. */
  title?: string;
  /** Where its calls go ("https://api.syntalic.com"). */
  origin: string;
  /** The spec snapshot, relative to the providers folder. */
  spec: string;
  fetched_at?: string;
}

export interface ProvidersFile {
  about?: string;
  providers: ProviderEntry[];
}

/** The `direct` listing for one parsed, paid operation of a provider's own spec. */
export function directListing(rec: EndpointRecord, p: ProviderEntry): CatalogListing {
  const url = `${rec.origin}${rec.path}`;
  return {
    catalog: "direct",
    listing_id: `${rec.method} ${rec.path}`,
    vendor: p.vendor,
    call_id: `${p.vendor}|${rec.method} ${rec.path}`,
    catalogs: ["direct"],
    call: {
      via: "http",
      how: rec.method === "GET" ? `GET ${url}?<inputs>` : `${rec.method} ${url}  (JSON body)`,
      address: { url },
      paid_from: ["wallet"],
    },
    unit_class: "call",
    ...(typeof rec.payment?.price_usd === "number" ? { usd_per_unit: rec.payment.price_usd, usd_min_call: rec.payment.price_usd } : {}),
    is_default: true,
    rank: 1,
  };
}

/** Read `<dir>/providers.json` and each provider's spec snapshot; one record per paid operation. */
export async function buildProviderRecords(
  dir: string,
  builtAt: string,
): Promise<{ records: EndpointRecord[]; schemas: SchemaCollector; stats: Record<string, number> }> {
  const schemas = new SchemaCollector();
  const records: EndpointRecord[] = [];
  const stats: Record<string, number> = { providers: 0, operations: 0, unpaid: 0, unsafe: 0, records: 0 };
  const list = path.join(dir, "providers.json");
  if (!existsSync(list)) return { records, schemas, stats };
  const file = JSON.parse(await readFile(list, "utf8")) as ProvidersFile;
  for (const p of file.providers ?? []) {
    const doc = JSON.parse(await readFile(path.join(dir, p.spec), "utf8"));
    const parsed = parseOpenApi(doc, { origin: p.origin, builtAt });
    stats.providers += 1;
    schemas.merge(parsed.schemas);
    for (const rec of parsed.records) {
      stats.operations += 1;
      if (!rec.payment?.rails?.length) {
        stats.unpaid += 1;
        continue;
      }
      if (!isSafeId(rec.path)) {
        stats.unsafe += 1;
        continue;
      }
      const listing = directListing(rec, p);
      records.push({
        ...rec,
        tags: [...new Set(["direct", ...(rec.tags ?? [])])],
        provider_fqn: `direct/${p.vendor}`,
        provider_title: p.title ?? p.vendor,
        search_text: [p.title, p.vendor, rec.search_text, "direct"].filter(Boolean).join(" ").toLowerCase(),
        catalog: listing,
      });
    }
  }
  stats.records = records.length;
  return { records, schemas, stats };
}
