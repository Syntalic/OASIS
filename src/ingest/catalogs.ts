/**
 * Catalog source: the four curated catalogs of paid APIs (Treg, Orthogonal, Monid, Alexandria)
 * as EndpointRecords, one record per catalog listing.
 *
 * This replaced the federated crawl (CDP Bazaar, mpp.dev, pay.sh, x402scan) as the build's source
 * on 2026-12-11. The catalogs were read, joined and scored by the research pipeline in
 * `.oasis-research/` (steps 0-8; see its HANDOVER.md), whose committed tables this module reads:
 *
 *   step0/endpoints.jsonl        one row per catalog listing: method, path, docs, input schema, example
 *   step2/vendors.jsonl          vendor display names
 *   step3/prices.jsonl           prices normalized to USD (payment rails for Orthogonal)
 *   step4/listings.jsonl         listing → vendor and call_id (one upstream operation across catalogs)
 *   step5/listing_text.json      the catalog's own text for each listing
 *   step5/listing_jobs.jsonl     Treg capability labels ("jobs") each listing does
 *   step7/calls.jsonl            per call: the default listing, rank, score, or why a listing is blocked
 *   step8/job_intents.jsonl      job → curated intent (a reviewed rule table)
 *   step8/jev_call_intents.jsonl call → intent for calls with no job (Jev, TypeSafe's judgment model)
 *
 * Every listing is kept. A default is a pick among a call's listings, not a filter. Each record
 * says how to place the call (`catalog.call`): Treg and Orthogonal over HTTP (a Treg token or a
 * wallet over x402/MPP; Orthogonal from a wallet), Monid through its CLI from a prepaid workspace,
 * Alexandria through Firecrawl's `alexandria_library_read` tool from Firecrawl credits. For Monid
 * and Alexandria, `origin` + `path` is an identity for the record, not a URL to fetch.
 */
import { createReadStream, existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import path from "node:path";
import readline from "node:readline";
import { endpointId } from "../core/id.js";
import type {
  CatalogCall,
  CatalogId,
  CatalogListing,
  EndpointRecord,
  JsonSchema,
  PaymentRail,
} from "../core/types.js";
import { DIALECT_2020_12, normalizeSchema } from "./schema-normalize.js";
import { SchemaCollector } from "./schema-store.js";

export const CATALOG_ORIGINS: Record<Exclude<CatalogId, "direct">, string> = {
  treg: "https://treg.to",
  orthogonal: "https://mono.orthogonal.com",
  monid: "https://monid.ai",
  alexandria: "https://alexandria.firecrawl.dev",
};

type Row = Record<string, any>;

async function* jsonl(file: string): AsyncGenerator<Row> {
  const rl = readline.createInterface({ input: createReadStream(file), crlfDelay: Infinity });
  for await (const line of rl) if (line.trim()) yield JSON.parse(line) as Row;
}

const keyOf = (catalog: string, id: string): string => `${catalog}|${id}`;

// ---------------------------------------------------------------- schemas

const HTTP_METHODS = new Set(["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]);

/** Treg's param map ({name: {type, required, note, example, enum, items}}) → JSON Schema object. */
function tregParams(params: unknown): JsonSchema | undefined {
  if (!params || typeof params !== "object" || Array.isArray(params)) return undefined;
  const properties: Record<string, JsonSchema> = {};
  const required: string[] = [];
  for (const [name, raw] of Object.entries(params as Record<string, unknown>)) {
    const spec = raw && typeof raw === "object" ? { ...(raw as Record<string, unknown>) } : {};
    if (spec.required === true) required.push(name);
    delete spec.required;
    if (typeof spec.note === "string") spec.description = spec.note;
    delete spec.note;
    if ("example" in spec) {
      spec.examples = [spec.example];
      delete spec.example;
    }
    if (spec.type == null) delete spec.type;
    properties[name] = spec;
  }
  if (!Object.keys(properties).length) return undefined;
  return { type: "object", properties, ...(required.length ? { required } : {}) };
}

/** A field list ([{name, type, description, example, required}]) → JSON Schema object. */
function fieldList(fields: unknown): JsonSchema | undefined {
  if (!Array.isArray(fields)) return undefined;
  const properties: Record<string, JsonSchema> = {};
  const required: string[] = [];
  for (const f of fields as Row[]) {
    if (!f || typeof f.name !== "string") continue;
    const prop: JsonSchema = {};
    if (typeof f.type === "string") prop.type = f.type;
    if (typeof f.description === "string") prop.description = f.description;
    if (f.example != null) prop.examples = [f.example];
    properties[f.name] = prop;
    if (f.required === true) required.push(f.name);
  }
  if (!Object.keys(properties).length) return undefined;
  return { type: "object", properties, ...(required.length ? { required } : {}) };
}

/** OpenAPI parameters (+ requestBody) → location buckets. */
function openApiParams(schema: Row): Record<string, JsonSchema> {
  const buckets: Record<string, { properties: Record<string, JsonSchema>; required: string[] }> = {};
  for (const p of (schema.parameters as Row[] | undefined) ?? []) {
    const loc = p.in === "header" ? "headers" : p.in;
    if (!loc || typeof p.name !== "string") continue;
    const b = (buckets[loc] ??= { properties: {}, required: [] });
    const prop: JsonSchema = { ...((p.schema as JsonSchema) ?? {}) };
    if (typeof p.description === "string") prop.description = p.description;
    b.properties[p.name] = prop;
    if (p.required === true) b.required.push(p.name);
  }
  const out: Record<string, JsonSchema> = {};
  for (const [loc, b] of Object.entries(buckets)) {
    out[loc] = { type: "object", properties: b.properties, ...(b.required.length ? { required: b.required } : {}) };
  }
  const content = (schema.requestBody?.content ?? {}) as Record<string, Row>;
  const body = content["application/json"]?.schema ?? Object.values(content)[0]?.schema;
  if (body) out.body = body as JsonSchema;
  return out;
}

/** One listing's input contract as the repo's location-keyed schema ({query, path, body}). */
export function catalogInputSchema(input: Row | null | undefined): JsonSchema | undefined {
  if (!input?.schema || typeof input.schema !== "object") return undefined;
  const s = input.schema as Row;
  const loc: Record<string, JsonSchema | undefined> = {};
  switch (input.kind) {
    case "treg_input":
      loc.query = tregParams(s.queryParams);
      loc.path = tregParams(s.pathParams);
      loc.body = Array.isArray(s.body) ? undefined : tregParams(s.body);
      break;
    case "field_list":
      // Alexandria: the call's `options` object; Treg rollup: a bare field list
      loc.options = fieldList(s.request_fields ?? s.fields);
      break;
    case "openapi":
      Object.assign(loc, openApiParams(s));
      break;
    case "json_schema":
      loc.query = s.queryParams;
      loc.path = s.pathParams;
      loc.body = s.body;
      break;
    default:
      return undefined; // zod_source and unknown kinds: no JSON Schema
  }
  const properties: Record<string, JsonSchema> = {};
  for (const [k, v] of Object.entries(loc)) {
    if (!v || typeof v !== "object") continue;
    const { $schema: _drop, ...rest } = v as Row;
    properties[k] = normalizeSchema(rest).schema;
    delete (properties[k] as Row).$schema;
  }
  if (!Object.keys(properties).length) return undefined;
  return { $schema: DIALECT_2020_12, type: "object", properties };
}

/** The smallest payment x402 takes on Orthogonal's pay route: it refused $0.000164 and $0.000927 with
 *  "amount_too_low" and took $0.003 (live, 2026-12-13). */
export const X402_MIN_USD = 0.001;

/** What a listing's catalog row leaves out about paying for it, learned from live calls (2026-12-13):
 *  - Treg's own tools (ids "treg.*", which Treg routes to a provider it picks) need a Treg account; a wallet
 *    payment is refused with 401 not_authenticated. Vendor tools on Treg take a wallet.
 *  - On Orthogonal, x402 refuses a price under X402_MIN_USD; the listing's other rail is MPP on Tempo.
 *  `x402_refused` marks the second: an agent paying over x402 cannot place the call. */
export function payCaveat(
  catalog: string | undefined,
  listingId: string | undefined,
  usdMin: number | undefined,
): { paid_from: CatalogCall["paid_from"]; note: string; x402_refused?: true } | undefined {
  if (catalog === "treg" && listingId?.startsWith("treg.")) {
    return { paid_from: ["account"], note: "One of Treg's own tools: it needs a Treg account. A wallet payment is refused (401 not_authenticated)." };
  }
  if (catalog === "orthogonal" && typeof usdMin === "number" && usdMin > 0 && usdMin < X402_MIN_USD) {
    return {
      paid_from: ["wallet"],
      note: `Priced under x402's minimum ($${X402_MIN_USD}): Orthogonal refuses an x402 payment for it (amount_too_low). Its other rail is MPP on Tempo.`,
      x402_refused: true,
    };
  }
  return undefined;
}

/** True when a wallet paying over x402 cannot place the call: Treg's own tools (account only) and Orthogonal
 *  listings under x402's minimum. A step orders these after every call such a wallet can pay. */
export function walletCannotPay(catalog: string | undefined, listingId: string | undefined, usdMin: number | undefined): boolean {
  const cv = payCaveat(catalog, listingId, usdMin);
  return !!cv && (cv.x402_refused === true || !cv.paid_from?.includes("wallet"));
}

/** DataForSEO's v3 API takes a JSON array of task objects on every POST. Treg lists one task's fields as an
 *  object body and passes the body through, so a call built from that schema fails ("POST Data Is Invalid.
 *  An ARRAY of tasks is expected.", seen live 2026-12-13). Make the body an array of those tasks. */
export function dataForSeoTaskArray(schema: JsonSchema | undefined): JsonSchema | undefined {
  const props = (schema as Row | undefined)?.properties as Record<string, JsonSchema> | undefined;
  const body = props?.body as Row | undefined;
  if (!props || !body || body.type !== "object") return schema;
  return {
    ...schema,
    properties: {
      ...props,
      body: { type: "array", minItems: 1, description: "An array of DataForSEO tasks: send one task object per element, even for a single task.", items: body } as JsonSchema,
    },
  };
}

/** Input field names an agent fills, from a location-keyed schema. */
export function inputNames(schema: JsonSchema | undefined): string[] {
  const out = new Set<string>();
  for (const loc of Object.values((schema?.properties as Record<string, Row> | undefined) ?? {})) {
    const fields = loc?.type === "array" ? (loc.items as Row | undefined)?.properties : loc?.properties; // a body of tasks
    for (const name of Object.keys((fields as Row | undefined) ?? {})) out.add(name);
  }
  return [...out];
}

/** A small JSON Schema inferred from one example response (types and field names only). */
export function schemaFromExample(example: unknown, depth = 0): JsonSchema {
  if (depth > 5) return {};
  if (example === null) return { type: "null" };
  if (Array.isArray(example)) {
    return example.length ? { type: "array", items: schemaFromExample(example[0], depth + 1) } : { type: "array" };
  }
  switch (typeof example) {
    case "string":
      return { type: "string" };
    case "number":
      return { type: Number.isInteger(example) ? "integer" : "number" };
    case "boolean":
      return { type: "boolean" };
    case "object": {
      const properties: Record<string, JsonSchema> = {};
      for (const [k, v] of Object.entries(example as Row).slice(0, 80)) properties[k] = schemaFromExample(v, depth + 1);
      return { type: "object", properties };
    }
    default:
      return {};
  }
}

// ---------------------------------------------------------------- how to call

function slugOfMonid(endpointIdStr: string): string {
  return endpointIdStr.split("#")[0] ?? endpointIdStr;
}

/** Catalog ids end up in call lines an agent may paste into a shell or a tool call, and they come from
 *  third-party catalogs: only this character set is let into a call line. Everything the four catalogs
 *  published on 2026-12-10 passes. */
//  The first character is a letter, digit or "/", so a value can't be read as a CLI option ("-o x"),
//  and ".." is refused, so a value can't walk up a URL path.
const SAFE_ID = /^[A-Za-z0-9/][A-Za-z0-9._/:{}-]*$/;
export const isSafeId = (v: string): boolean => v.length <= 300 && SAFE_ID.test(v) && !v.includes("..");

/** The call for a listing whose id fails `isSafeId`: kept and listed, with no line to run. */
function unsafeCall(catalog: CatalogId, via: CatalogCall["via"], address: Record<string, string>, paid_from: CatalogCall["paid_from"]): CatalogCall {
  return {
    via,
    how: `Look this listing up in ${catalog} by its id: it has characters OASIS does not put in a call line.`,
    address,
    paid_from,
    note: "Unexpected characters in the catalog's id; no call line was written.",
  };
}

function payPath(catalogUrl: string | null | undefined, fallback: string): string {
  if (catalogUrl) {
    try {
      // Orthogonal writes path parameters URL-encoded ("%7Bid%7D"); show them as the {id} template.
      return new URL(catalogUrl).pathname.replace(/%7B/gi, "{").replace(/%7D/gi, "}");
    } catch {
      /* fall through */
    }
  }
  return `/pay${fallback.startsWith("/") ? "" : "/"}${fallback}`;
}

/** Origin, method, path and how-to-call for one listing. */
export function catalogAddress(
  row: Row,
  monid?: { name?: string | null; hosted?: boolean },
): { origin: string; method: string; path: string; call: CatalogCall } {
  const catalog = row.catalog as Exclude<CatalogId, "direct">;
  const method = HTTP_METHODS.has(String(row.method ?? "").toUpperCase()) ? String(row.method).toUpperCase() : "POST";
  const origin = CATALOG_ORIGINS[catalog];
  switch (catalog) {
    case "treg": {
      const id = String(row.endpoint_id);
      const url = `${origin}/call/${id}`;
      if (!isSafeId(id)) return { origin, method, path: `/call/${id}`, call: unsafeCall(catalog, "http", { tool: id }, ["account", "wallet"]) };
      return {
        origin, method, path: `/call/${id}`,
        call: {
          via: "http",
          how: method === "GET" ? `GET ${url}?<inputs>` : `${method} ${url}  (JSON body)`,
          also: [`treg call ${id} ${method === "GET" ? "--query key=value" : "--data '{...}'"}`, `treg MCP: call { id: ${JSON.stringify(id)} }`],
          address: { tool: id },
          paid_from: ["account", "wallet"],
        },
      };
    }
    case "orthogonal": {
      const p = payPath(row.catalog_url, String(row.path ?? ""));
      if (!isSafeId(p)) return { origin, method, path: p, call: unsafeCall(catalog, "http", { pay_path: p }, ["wallet"]) };
      return {
        origin, method, path: p,
        call: { via: "http", how: `${method} ${origin}${p}`, address: { pay_path: p }, paid_from: ["wallet"] },
      };
    }
    case "monid": {
      // Monid's public name is the connector's `endpoint` field, else its request path
      // (step3/monid_names.json); several models can share one upstream path. A name Monid now sells
      // under another provider or endpoint (step3/monid_hosted.json `hosted_as`) arrives here renamed.
      const provider = monid?.name?.split("#")[0] || String(row.source ?? slugOfMonid(String(row.endpoint_id)));
      const named = monid?.name?.split("#").slice(1).join("#");
      const endpoint = named || String(row.path ?? "");
      const mpath = `/${provider}${endpoint.startsWith("/") ? "" : "/"}${endpoint}`;
      if (!isSafeId(provider) || !isSafeId(endpoint)) {
        return { origin, method, path: mpath, call: unsafeCall(catalog, "cli", { provider, endpoint }, ["account"]) };
      }
      const locs = Object.keys((row.input_schema?.schema as Row | undefined) ?? {});
      const flags = [
        ...(locs.includes("body") ? ["-i '{...}'"] : []),
        ...(locs.includes("queryParams") ? ["--query '{...}'"] : []),
        ...(locs.includes("pathParams") ? ["--path '{...}'"] : []),
      ];
      return {
        origin, method, path: mpath,
        call: {
          via: "cli",
          how: ["monid run -p", provider, "-e", endpoint, ...flags].join(" "),
          also: [`monid inspect -p ${provider} -e ${endpoint}  (free: inputs and price)`],
          address: { provider, endpoint },
          paid_from: ["account"],
          ...(monid?.hosted === false
            ? { note: "In Monid's public connector repo but not in its hosted catalog, under this or a renamed provider (free inspect, 2026-12-13); may not be callable." }
            : {}),
        },
      };
    }
    case "alexandria": {
      const [provider = "", capability = ""] = String(row.endpoint_id).split("#");
      const address = { provider, capability };
      if (!isSafeId(provider) || !isSafeId(capability)) {
        return { origin, method: "POST", path: `/${provider}/${capability}`, call: unsafeCall(catalog, "mcp", address, ["credits"]) };
      }
      const args = `provider: ${JSON.stringify(provider)}, capability: ${JSON.stringify(capability)}, options: {...}`;
      return {
        origin, method: "POST", path: `/${provider}/${capability}`,
        call: {
          via: "mcp",
          how: `alexandria_library_read { calls: [{ ${args} }] }`,
          also: [`firecrawl_scrape { alexandria: { ${args} } }`],
          address,
          paid_from: ["credits"],
        },
      };
    }
  }
}

/** Orthogonal's rail tokens ("x402:base", "mpp:tempo", "np:base") → PaymentRail[]; others get the catalog's default. */
function railsFor(catalog: CatalogId, priceRow: Row | undefined): PaymentRail[] {
  if (catalog === "treg") return [{ protocol: "x402" }, { protocol: "mpp" }];
  if (catalog !== "orthogonal") return [];
  const by = new Map<"x402" | "mpp", Set<string>>();
  for (const tok of (priceRow?.extra?.rails as string[] | undefined) ?? ["x402:base"]) {
    const [proto, net] = tok.split(":");
    if (proto !== "x402" && proto !== "mpp") continue;
    const s = by.get(proto) ?? new Set<string>();
    if (net) s.add(net);
    by.set(proto, s);
  }
  return [...by].map(([protocol, nets]) => ({ protocol, ...(nets.size ? { networks: [...nets].sort() } : {}) }));
}

function summaryOf(text: string): string {
  const t = text.replace(/\s+/g, " ").trim();
  if (t.length <= 200) return t;
  const cut = t.slice(0, 200);
  const stop = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("; "));
  return stop > 80 ? cut.slice(0, stop + 1) : `${cut.slice(0, cut.lastIndexOf(" "))}…`;
}

// ---------------------------------------------------------------- build

export interface CatalogBuild {
  records: EndpointRecord[];
  schemas: SchemaCollector;
  stats: Record<string, number>;
}

/** Read the research tables in `dir` (default `.oasis-research`) and build one record per listing. */
export async function buildCatalogRecords(dir: string, builtAt: string): Promise<CatalogBuild> {
  const need = (p: string): string => {
    const f = path.join(dir, p);
    if (!existsSync(f)) throw new Error(`catalogs: missing ${f} (run the research pipeline in .oasis-research/)`);
    return f;
  };
  const vendors = new Map<string, string>();
  for await (const v of jsonl(need("step2/vendors.jsonl"))) vendors.set(v.vendor, v.display ?? v.vendor);
  const prices = new Map<string, Row>();
  for await (const p of jsonl(need("step3/prices.jsonl"))) prices.set(keyOf(p.catalog, p.endpoint_id), p);
  const listingCall = new Map<string, Row>();
  for await (const l of jsonl(need("step4/listings.jsonl"))) listingCall.set(keyOf(l.catalog, l.endpoint_id), l);
  const text = JSON.parse(await readFile(need("step5/listing_text.json"), "utf8")) as Record<string, string>;
  const jobsOf = new Map<string, string[]>();
  for await (const l of jsonl(need("step5/listing_jobs.jsonl"))) {
    const js = ((l.jobs as Row[] | undefined) ?? []).map((j) => String(j.job));
    if (js.length) jobsOf.set(keyOf(l.catalog, l.endpoint_id), js);
  }
  const jobIntent = new Map<string, { intent: string | null; why: string | null }>();
  for await (const j of jsonl(need("step8/job_intents.jsonl"))) jobIntent.set(j.job, { intent: j.intent, why: j.no_intent_reason });
  const monidNames = JSON.parse(await readFile(need("step3/monid_names.json"), "utf8")) as Record<string, string | null>;
  const monidHosted = JSON.parse(await readFile(need("step3/monid_hosted.json"), "utf8")) as Record<string, Row>;
  const jev = new Map<string, Row>();
  for await (const j of jsonl(need("step8/jev_call_intents.jsonl"))) jev.set(j.call_id, j);

  // step 7: per call, the catalogs, the default, and each listing's rank/score/block
  const ranked = new Map<string, { call: Row; listing: Row }>();
  // per call: the distinct category sets its listings' own jobs map to (key: sorted ids), with those jobs
  const callJobSets = new Map<string, Map<string, string[]>>();
  for await (const c of jsonl(need("step7/calls.jsonl"))) {
    for (const l of c.listings as Row[]) {
      const k = keyOf(l.catalog, l.endpoint_id);
      ranked.set(k, { call: c, listing: l });
      const js = jobsOf.get(k);
      if (js?.length) {
        const key = [...new Set(js.map((j) => jobIntent.get(j)?.intent ?? `none:${j}`))].sort().join(",");
        const sets = callJobSets.get(c.call_id) ?? callJobSets.set(c.call_id, new Map()).get(c.call_id)!;
        if (!sets.has(key)) sets.set(key, js);
      }
    }
  }

  const seedFromJobs = (jobs: Iterable<string>): Pick<CatalogListing, "intent_seed"> => {
    const intents = new Set<string>();
    const why = new Set<string>();
    for (const job of jobs) {
      const m = jobIntent.get(job);
      if (m?.intent) intents.add(m.intent);
      else if (m?.why) why.add(m.why);
    }
    return intents.size
      ? { intent_seed: { intents: [...intents].sort(), from: "job" } }
      : { intent_seed: { intents: [], from: "job", ...(why.size ? { note: [...why].sort().join("; ") } : {}) } };
  };
  // A listing's own jobs first: one upstream call can carry several presets (Valyu's search serves crypto,
  // forex, trials and papers through one endpoint), and pooling them would give every preset every category.
  // A listing with no jobs of its own takes its siblings' categories only when they all agree; when they
  // differ the call is a bundle of presets, and the binder decides from the listing's own text. Jev was
  // asked per call, only about calls with no job at all.
  const seedFor = (callId: string, listingKey: string): Pick<CatalogListing, "intent_seed" | "intent_candidate"> => {
    const own = jobsOf.get(listingKey);
    if (own?.length) return seedFromJobs(own);
    const siblings = callJobSets.get(callId);
    if (siblings?.size === 1) return seedFromJobs([...siblings.values()][0]!);
    if (siblings?.size) return {};
    const j = jev.get(callId);
    if (j?.intent) return { intent_seed: { intents: [j.intent], from: "jev" } };
    if (j?.candidate) return { intent_candidate: j.candidate };
    return {};
  };

  const schemas = new SchemaCollector();
  const records = new Map<string, EndpointRecord>();
  const stats: Record<string, number> = { rows: 0, duplicate_rows: 0, unranked: 0, seeded_job: 0, seeded_jev: 0, no_intent_by_review: 0, candidates: 0 };
  for await (const row of jsonl(need("step0/endpoints.jsonl"))) {
    stats.rows += 1;
    const k = keyOf(row.catalog, row.endpoint_id);
    const catalog = row.catalog as CatalogId;
    const monidName = catalog === "monid" ? monidNames[String(row.endpoint_id)] : undefined;
    const hosted = monidName ? monidHosted[monidName] : undefined;
    const addr = catalogAddress(
      row,
      catalog === "monid" ? { name: (hosted?.hosted_as as string | undefined) ?? monidName, hosted: monidName ? !hosted?.error : undefined } : undefined,
    );
    const id = endpointId(addr.origin, addr.method, addr.path);
    const prior = records.get(id);
    if (prior) {
      // Alexandria lists some capabilities under several categories: one record, every category kept
      stats.duplicate_rows += 1;
      if (row.category && !prior.service?.categories?.includes(row.category)) {
        prior.service = { ...prior.service, categories: [...(prior.service?.categories ?? []), row.category] };
        prior.tags = [...new Set([...(prior.tags ?? []), row.category])];
      }
      continue;
    }
    const lc = listingCall.get(k);
    const r7 = ranked.get(k);
    if (!r7) stats.unranked += 1;
    const callId: string = lc?.call_id ?? r7?.call.call_id ?? k;
    const vendor: string = lc?.vendor ?? r7?.call.vendor ?? String(row.source);
    const price = prices.get(k);
    const norm = (price?.norm ?? {}) as Row;
    const l7 = r7?.listing ?? {};
    const call = r7?.call;
    const usdMin: number | undefined = l7.usd_min_call ?? norm.usd_min_call ?? undefined;
    const jobs = jobsOf.get(k);
    const seed = seedFor(callId, k);
    if (seed.intent_seed?.from === "job") stats[seed.intent_seed.intents.length ? "seeded_job" : "no_intent_by_review"] += 1;
    if (seed.intent_seed?.from === "jev") stats.seeded_jev += 1;
    if (seed.intent_candidate) stats.candidates += 1;

    const listing: CatalogListing = {
      catalog,
      listing_id: String(row.endpoint_id),
      vendor,
      call_id: callId,
      catalogs: ((call?.catalogs as CatalogId[] | undefined) ?? [catalog]).slice().sort(),
      ...(jobs?.length ? { jobs } : {}),
      call: (() => {
        const cv = payCaveat(catalog, String(row.endpoint_id), usdMin);
        return cv ? { ...addr.call, paid_from: cv.paid_from, note: cv.note } : addr.call;
      })(),
      ...(row.catalog_url ? { catalog_url: String(row.catalog_url) } : {}),
      ...(l7.unit_class ?? norm.unit_class ? { unit_class: String(l7.unit_class ?? norm.unit_class) } : {}),
      ...(norm.unit ? { unit: String(norm.unit) } : {}),
      ...(typeof norm.usd_per_unit === "number" ? { usd_per_unit: norm.usd_per_unit } : {}),
      ...(typeof usdMin === "number" ? { usd_min_call: usdMin } : {}),
      ...(call?.default === k ? { is_default: true } : {}),
      ...(typeof l7.rank === "number" ? { rank: l7.rank } : {}),
      ...(typeof l7.score === "number" ? { score: l7.score } : {}),
      ...(l7.blocked ? { blocked: String(l7.blocked) } : {}),
      ...seed,
    };

    let inSchema: JsonSchema | undefined;
    try {
      inSchema = catalogInputSchema(row.input_schema);
      if (catalog === "treg" && vendor === "dataforseo.com") inSchema = dataForSeoTaskArray(inSchema);
    } catch {
      inSchema = undefined;
    }
    let outSchema: JsonSchema | undefined;
    try {
      if (row.output_schema?.schema) outSchema = normalizeSchema(row.output_schema.schema as JsonSchema).schema;
      else if (row.output_example?.body !== undefined) {
        outSchema = { $schema: DIALECT_2020_12, ...schemaFromExample(row.output_example.body), "x-inferred-from": "example" };
      }
    } catch {
      outSchema = undefined;
    }
    const input_schema_ref = inSchema ? schemas.add(inSchema) : undefined;
    const output_schema_ref = outSchema ? schemas.add(outSchema) : undefined;

    const body = (text[k] ?? "").replace(/\s+/g, " ").trim() || `${vendor} ${row.path ?? row.endpoint_id}`;
    const title = vendors.get(vendor) ?? vendor;
    const tags = [catalog, ...(row.category ? [String(row.category)] : []), ...(jobs ?? [])];
    records.set(id, {
      id,
      origin: addr.origin,
      method: addr.method as EndpointRecord["method"],
      path: addr.path,
      operation_id: String(row.endpoint_id),
      summary: summaryOf(body),
      description: body,
      tags,
      provider_fqn: `${catalog}/${row.source}`,
      provider_title: title,
      ...(row.category ? { category: String(row.category) } : {}),
      inputs: inputNames(inSchema),
      payment: {
        paid: true,
        ...(typeof usdMin === "number" ? { price_usd: usdMin } : {}),
        rails: railsFor(catalog, price),
        currency: "USD",
      },
      service: {
        ...(row.category ? { categories: [String(row.category)] } : {}),
        ...(row.api_reference && /^https?:/.test(String(row.api_reference)) ? { docs: { apiReference: String(row.api_reference) } } : {}),
      },
      search_text: [title, vendor, body, (jobs ?? []).join(" "), catalog, row.category, row.path]
        .filter(Boolean)
        .join(" ")
        .toLowerCase(),
      input_schema_ref,
      output_schema_ref,
      schema_source: input_schema_ref || output_schema_ref ? "catalog" : undefined,
      schema_captured_at: input_schema_ref || output_schema_ref ? builtAt : undefined,
      catalog: listing,
      built_at: builtAt,
    });
  }
  stats.records = records.size;
  return { records: [...records.values()], schemas, stats };
}
