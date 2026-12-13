// Shared OASIS tool definitions + handlers, used by both the MCP server
// (server.mjs) and the automated agent probe (probe.mjs). Wraps the built OASIS
// dist — hybrid discovery + query-aware resolve — as two agent-facing tools.
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { searchHybridWithFallback } from "../dist/search/search-hybrid.js";
import { resolveEndpointsForQuery, resolveWorkflowStep, pickDiverseStepEndpoint, stepPricePenalties } from "../dist/bind/select-policy.js";
import { buildPlatformGazetteer, extractSource } from "../dist/bind/source-extract.js";
import { makeHealthGate } from "../dist/bind/health-gate.js";
import { walletCannotPay } from "../dist/ingest/catalogs.js";
import { loadEndpointArm, endpointKey } from "../dist/bind/endpoint-arm.js";
import { embedText } from "../dist/embed/embedder.js";
import { relatedOptions } from "../dist/search/related.js";
import { loadEntityFlowRuntime, suggestFollowUps } from "../dist/entity/entity-flow-traverse.js";
import { extractEntities } from "../dist/entity/entity-extract.js";
import { curatedCapabilitiesForSearch } from "../dist/search/curated-search.js";
import { defaultLanceDir } from "../dist/embed/lance-index.js";
import { getTaxonomy } from "../dist/ontology/taxonomy.js";
import { validateSourceIntent } from "../dist/ontology/validate-source.js";
import { validateBinding } from "../dist/bind/binding.js";
import { resolveEndpointSchemas } from "../dist/ingest/schema-store.js";
import { providerKeyOf, sourceTextOf } from "../dist/core/provider-key.js";
import { buildNameIndex } from "../dist/search/named-scope.js";
import { rerankAvailable, buildCallTexts, judgeCalls, judgeRecipes } from "./rerank.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DIST = path.join(__dirname, "..", "dist");

const bundle = JSON.parse(readFileSync(path.join(DIST, "index.json"), "utf8"));
// The content-addressed ref→schema map beside the index. Fail-soft to {} — the pinned snapshot may
// predate schema capture (schemas.json absent), and refs/schemas are advisory extras, never required.
let schemaStore = {};
try {
  schemaStore = JSON.parse(readFileSync(path.join(DIST, "schemas.json"), "utf8"));
} catch {
  schemaStore = {};
}

// Contributed workflow recipes (dist/workflows.json): validated recipes + a goal-embedding for
// query→workflow matching. Steps name intent IDs; endpoints resolve at serve time. Fail-soft to []
// (the sidecar is absent on a pre-workflows snapshot — recommended_workflows is an additive extra).
let workflows = [];
try {
  const w = JSON.parse(readFileSync(path.join(DIST, "workflows.json"), "utf8"));
  workflows = Array.isArray(w) ? w : [];
} catch {
  workflows = [];
}
// Gemini embeddings have a high baseline cosine (unrelated queries reach ~0.55), so the match gate
// sits well above it: measured true-positives land 0.78–0.82, false-positives ≤0.55. Env-tunable.
const WF_THRESHOLD = Number(process.env.OASIS_WORKFLOW_THRESHOLD ?? 0.68);

// Pull only the PRESENT schema-ref fields off a record/hit, for spreading onto an endpoint object.
// Progressive disclosure: discover/resolve carry refs only; the full schema is served at the schema
// step (oasis_schema / include_schema). Fields stay absent when the record has none (old snapshots).
function schemaRefsOf(rec) {
  const r = {};
  if (rec?.input_schema_ref) r.input_schema_ref = rec.input_schema_ref;
  if (rec?.output_schema_ref) r.output_schema_ref = rec.output_schema_ref;
  if (rec?.schema_source) r.schema_source = rec.schema_source;
  return r;
}
// OASIS_GATE=1 — spec-completeness quality bar: drop endpoints with NO real published surface
// (no declared 200, no captured inputs) — the thin aggregator-only rows that
// pollute rank-1 (e.g. billboard "Get Price"). Env-gated to A/B the precision/distinct tradeoff.
if (process.env.OASIS_GATE === "1") {
  const before = bundle.endpoints.length;
  const specComplete = (e) =>
    (e.responses && e.responses.has200) || (e.inputs && e.inputs.length);
  bundle.endpoints = bundle.endpoints.filter(specComplete);
  console.error(`[oasis] GATE on: ${before} → ${bundle.endpoints.length} endpoints (dropped ${before - bundle.endpoints.length} thin)`);
}
// ── Catalog listings (the index's source since 2026-12-11: Treg, Orthogonal, Monid, Alexandria). One vendor
// call is often listed on several catalogs. A call takes ONE result slot, shows its default listing, and lists
// every place to buy it with the price and how to place the call. Crawl records (no `catalog`) are unchanged.
const recordByKey = new Map(bundle.endpoints.map((e) => [`${e.method} ${e.origin}${e.path}`, e]));
const recordById = new Map(bundle.endpoints.map((e) => [e.id, e]));
const listingsByCall = new Map();
for (const e of bundle.endpoints) {
  if (!e.catalog) continue;
  const k = e.catalog.call_id;
  if (!listingsByCall.has(k)) listingsByCall.set(k, []);
  listingsByCall.get(k).push(e);
}
// Default first, then rank, then unblocked, then cheapest per call, then catalog name (stable).
const listingOrder = (a, b) =>
  (b.catalog.is_default ? 1 : 0) - (a.catalog.is_default ? 1 : 0) ||
  (a.catalog.rank ?? 99) - (b.catalog.rank ?? 99) ||
  (a.catalog.blocked ? 1 : 0) - (b.catalog.blocked ? 1 : 0) ||
  (a.catalog.usd_min_call ?? 1e9) - (b.catalog.usd_min_call ?? 1e9) ||
  a.catalog.catalog.localeCompare(b.catalog.catalog);
for (const ls of listingsByCall.values()) ls.sort(listingOrder);
/** The listing to show for a matched catalog listing: its call's default when the default does the same job
 *  (shares a category with the match, or the match has none). Otherwise the match itself: a catalog may join
 *  presets of one upstream API into one call (Alexandria's Valyu clinical-trials preset and Treg's generic Valyu
 *  web search), and the default of the broad call is not what the agent searched for. */
function primaryListing(ep) {
  const def = (listingsByCall.get(ep.catalog.call_id) ?? []).find((l) => l.catalog.is_default);
  if (!def || def === ep) return ep;
  return sameJob(def, ep) ? def : ep;
}
/** Two listings of one call do the same job when they share a category, or either has none (unknown). */
function sameJob(a, b) {
  const ac = a.capabilities ?? [];
  const bc = b.capabilities ?? [];
  return !ac.length || !bc.length || ac.some((c) => bc.includes(c));
}
/** A result slot: one per vendor call for catalog listings, one per address otherwise. */
const slotOf = (ep) => (ep.catalog ? `call:${ep.catalog.call_id}` : `${ep.method} ${ep.origin}${ep.path}`);
/** One catalog listing, as the agent needs it: where it is sold, what it costs, how to place and pay for it.
 *  `url` only when the call is plain HTTP (Treg, Orthogonal, a direct provider); Monid and Alexandria are called by `how`. */
function presentListing(l) {
  const c = l.catalog;
  return {
    catalog: c.catalog,
    method: l.method,
    ...(c.call.via === "http" ? { url: `${l.origin}${l.path}` } : {}),
    price_usd: c.usd_min_call ?? l.payment?.price_usd,
    ...(c.unit_class && c.unit_class !== "call" ? { priced_per: c.unit_class } : {}),
    // usage-priced with no per-call minimum (per token, per second): give the rate itself
    // (only with its unit: a bare rate cannot be compared)
    ...(c.usd_min_call == null && c.usd_per_unit != null && c.unit ? { usd_per_unit: c.usd_per_unit, unit: c.unit } : {}),
    how: c.call.how,
    ...(c.call.also?.length ? { also: c.call.also } : {}),
    paid_from: c.call.paid_from,
    ...(c.is_default ? { default: true } : {}),
    ...(c.blocked ? { not_ranked: c.blocked } : {}),
    ...(c.call.note ? { note: c.call.note } : {}),
    endpoint_id: l.id,
  };
}
/** A discover result. A crawl record keeps its old shape. A catalog listing becomes its CALL: the listing to
 *  use up top (the default, see primaryListing), and `listings` with every catalog that sells it for this job,
 *  the default marked; `only_on` names the catalog when just one does; `other_presets` counts the call's
 *  listings for other jobs. */
function presentEndpoint(ep, via) {
  const c = ep.catalog;
  if (!c) {
    return { method: ep.method, url: `${ep.origin}${ep.path}`, summary: ep.summary, price_usd: ep.payment?.price_usd, rails: (ep.payment?.rails ?? []).map((r) => r.protocol), via, endpoint_id: ep.id, ...schemaRefsOf(ep) };
  }
  const primary = primaryListing(ep);
  // The call's listings that do the matched job. A bundled call (one upstream endpoint behind several presets)
  // also lists presets for other jobs; they stay in the index and are counted, not shown.
  const all = listingsByCall.get(c.call_id) ?? [ep];
  const same = all.filter((l) => sameJob(l, primary));
  const catalogs = new Set(same.map((l) => l.catalog.catalog));
  return {
    vendor: c.vendor,
    summary: primary.summary,
    ...presentListing(primary),
    rails: (primary.payment?.rails ?? []).map((r) => r.protocol),
    via,
    call_id: c.call_id,
    ...(catalogs.size === 1 ? { only_on: primary.catalog.catalog } : {}),
    ...(same.length > 1 ? { listings: same.map(presentListing) } : {}),
    ...(same.length < all.length ? { other_presets: all.length - same.length } : {}),
    ...schemaRefsOf(primary),
  };
}
/** The one-line target for a next_steps / lead endpoint ({method, origin, path}): the call line for a
 *  catalog listing (its default when the call has one), else "METHOD url". */
function callTarget(te) {
  if (!te) return undefined;
  const rec = recordByKey.get(`${te.method} ${te.origin}${te.path}`);
  if (!rec?.catalog) return `${te.method} ${te.origin}${te.path}`;
  const l = primaryListing(rec);
  return `${l.catalog.catalog}: ${l.catalog.call.how}`;
}
const lanceDir = defaultLanceDir(DIST);
const curatedCaps = curatedCapabilitiesForSearch(bundle);
const capById = new Map(curatedCaps.map((c) => [c.id, c]));

let entityFlowRuntime = null;
async function getEntityFlowRuntime() {
  if (entityFlowRuntime) return entityFlowRuntime;
  try {
    entityFlowRuntime = await loadEntityFlowRuntime(DIST, curatedCaps);
    return entityFlowRuntime;
  } catch {
    return null;
  }
}

// Direct endpoint-embedding arm — a confidence-GATED fallback consulted only when the
// router is unsure (see oasisFind). Reuses the build-time endpoint-vector cache; reports
// notReady() (→ pure concentration) when the cache is absent, so this is safe before the
// vectors ship. The routing-margin threshold below which the arm takes over is tunable.
const endpointArm = loadEndpointArm(DIST, bundle.endpoints);
// The arm fires when (1) the router was a near-tie — top-two intents within MARGIN_GATE —
// OR (2) the router was moderately unsure (margin < ARM_CONSIDER_MARGIN) AND the arm finds
// an endpoint whose query-cosine beats concentration's best by ARM_BEATS_DELTA. (1) catches
// routing mis-picks (whois, onchain); (2) catches mis-bindings the margin alone misses
// (domain_register, social_data) without disturbing the working low-margin routes.
const MARGIN_GATE = Number(process.env.OASIS_MARGIN_GATE ?? "0.011");
const ARM_CONSIDER_MARGIN = Number(process.env.OASIS_ARM_CONSIDER ?? "0.05");
const ARM_BEATS_DELTA = Number(process.env.OASIS_ARM_BEATS ?? "0.08");
// Conditional semantic rerank of the concentrated top bucket (see select-policy semanticRescue).
// On = weight>0 AND the endpoint vectors loaded. Reuses the live query embedding (memoized below).
const SEMRANK_ON = Number(process.env.OASIS_SEMRANK_WEIGHT ?? "60") > 0;
// The endpoint arm ranks by pure query↔endpoint cosine, BYPASSING select-policy — so its
// rank-1 can be a catch-all (agentutility, breadth 53) or a thin row (billboard "Get Price").
// Apply the SAME quality signals here: drop thin (no 200/inputs) when gated, and a
// cosine-scale breadth penalty so specialists beat mega-host catch-alls. Env-gated for A/B.
const ARM_BREADTH = Number(process.env.OASIS_ARM_BREADTH ?? "0");
const armThin = (ep) => !((ep.responses && ep.responses.has200) || (ep.inputs && ep.inputs.length));
function armRerank(hits) {
  // Always drop thin/no-spec rows from the arm — it ranks by pure cosine and otherwise surfaces
  // contentless endpoints (billboard "Get Price", "Send feedback to a human") above real specialists.
  let h = hits.filter((a) => !armThin(a.ep));
  if (ARM_BREADTH > 0) {
    h = [...h]
      .map((a) => ({ ...a, score: a.score - ARM_BREADTH * Math.max(0, (a.ep.host_breadth ?? 0) - 12) }))
      .sort((x, y) => y.score - x.score);
  }
  return h;
}
// Names in the query (src/search/named-scope.ts), on the cosine scale; 0 turns a term off. + vendor: the
// query names the listing's vendor ("odds on Polymarket", "UK Companies House"). + mention: the listing
// mentions a vendor the query names. − mismatch: the query names a country or sport and the listing names
// only others ("NBA scores" against an NFL schedule). − unasked: the listing names a country the query
// does not ("federal court cases" against the Federal Court of Canada). Applied to the arm's candidates
// only, never to pull a named vendor in: a name can be the subject ("a John Smith at OpenAI").
const envNum = (k, d) => Number(process.env[k] ?? d);
// Read on every call, so an eval can try several settings in one process (scripts/eval-catalog.mjs sweep).
// Defaults tuned on the catalog answer key's dev half and checked on its test half (eval/catalog/README.md).
const rankCfg = () => ({
  names: {
    vendor: envNum("OASIS_NAME_VENDOR", "0.03"),
    mention: envNum("OASIS_NAME_MENTION", "0.01"),
    mismatch: envNum("OASIS_SCOPE_MISMATCH", "0.03"),
    unasked: envNum("OASIS_SCOPE_UNASKED", "0.01"),
  },
  // A vendor may take up to vendorSlots places when its further calls score within vendorGap of its first:
  // one slot per vendor hid Companies House's company search behind its name-availability check.
  vendorSlots: envNum("OASIS_VENDOR_SLOTS", "2"),
  vendorGap: envNum("OASIS_VENDOR_GAP", "0.02"),
  // Candidates scoring more than floor below the first are dropped instead of padding the list (0 = off).
  // The top score does not tell a task no listed API does from one some do (their spreads overlap), so the
  // list is never marked as thin.
  floor: envNum("OASIS_ARM_FLOOR", "0.05"),
});
// Jev rerank of the nearest calls (mcp/rerank.mjs), on when AI_GATEWAY_API_KEY is set (OASIS_RERANK=0 turns it
// off). top: how many distinct calls Jev reads; yes: the probability at which a call counts as doing the task
// (the answer key's cutoff, eval/catalog/spot-check.md); drop: calls under it are left out.
const rerankCfg = () => ({
  on: (task) => rerankAvailable(task),
  top: Math.min(envNum("OASIS_RERANK_TOP", "25"), 50), // 25 calls: about $0.0006 and 0.3 s a query, in parallel
  timeoutMs: envNum("OASIS_RERANK_TIMEOUT_MS", "3000"),
  yes: envNum("OASIS_RERANK_YES", "0.5"),
  drop: envNum("OASIS_RERANK_DROP", "0.3"),
});
let callTextMap = null;
const callTexts = () => (callTextMap ??= buildCallTexts(bundle.endpoints));
let nameIndex = null;
const getNameIndex = () => (nameIndex ??= buildNameIndex(bundle.endpoints));
if (Object.values(rankCfg().names).some((w) => w > 0)) getNameIndex(); // build at start, not on the first query
if (endpointArm.ready) {
  console.error(`[oasis] endpoint arm ready (${endpointArm.size} endpoints, ${endpointArm.source}); gate: margin<${MARGIN_GATE} or (margin<${ARM_CONSIDER_MARGIN} & arm beats conc by ${ARM_BEATS_DELTA})`);
}

// The PUBLIC tool surface: 1 core (oasis_discover) + oasis_schema (the schema step) + 3 utilities
// (search/taxonomy/validate). Derived into MCP / Anthropic / OpenAI shapes below. oasis_find /
// oasis_next / oasis_resolve / oasis_validate_binding remain in handleTool as deprecated aliases but
// are intentionally NOT exposed here. See docs/proposals/oasis-discover.md.
const ENTITY_ITEMS = {
  type: "object",
  properties: {
    entity: { type: "string" },
    value: { type: "string" },
    kind: { type: "string", enum: ["identity", "observation"] },
    role: { type: "string", enum: ["identifier", "payload"] },
  },
  required: ["entity"],
};
const TOOLS = [
  {
    name: "oasis_discover",
    description:
      "Find the paid HTTP API endpoints for a task — and what to do next — in ONE call. Returns `endpoints` (a ranked list, one per vendor call, from four curated catalogs of paid APIs (Treg, Orthogonal, Monid, Alexandria) and from providers that sell their calls themselves from a published, priced spec (catalog `direct`)). Each gives the vendor, summary, price_usd, the catalog, `how` to place the call (an HTTP URL, the Monid CLI, or Firecrawl's alexandria_library_read tool) and `paid_from` (wallet over x402/MPP, a catalog account, or credits); when several catalogs sell the call, the default is shown and `listings` gives every catalog with its price and call line, and `only_on` names the catalog when only one sells it (`other_presets` counts listings of the same upstream call that do other jobs). Results are ordered by `fit` when present: a model's estimate (0–1) that the call does your task; calls it judges do not are left out, so the list can be shorter than `limit`. When no call clearly does the task, `note` says so and the nearest are shown by description. Also returns `next_steps` — adjacent and cross-domain capabilities to chain into, each with a `why` and, where available, a callable endpoint. When your task matches a known multi-step recipe, `recommended_workflows` also returns an ordered plan — each step resolved to a live call judged to do it (with its `fit` and up to two `alternatives`; a step no listed API does carries a `note`; a `tip` says how to run a step well, learned from running it), with prices and any gates — for your agent to run (OASIS suggests; you execute). Start here whenever you're unsure which API to call.\n\nFor a multi-step task, run a loop: (1) call discover with your task as `query`; (2) invoke one of the returned endpoints; (3) call discover again with `finding` set to a plain-text note of what you just learned (e.g. \"registered acme.com for Acme Corp\") — it extracts the entities you now hold and folds cross-domain follow-ups into `next_steps`. Only `query` is needed on the first call; add `finding` on every follow-up.",
    schema: {
      type: "object",
      properties: {
        query: { type: "string", description: "The task in natural language." },
        finding: { type: "string", description: "What you just learned from the last endpoint you called — plain text; pass it on every follow-up call to get cross-domain next steps about what you now hold." },
        entities: { type: "array", description: "Typed entities you hold (structured alternative to `finding`, for programmatic callers).", items: ENTITY_ITEMS },
        limit: { type: "number", description: "Max endpoints (default 12, at most 50)." },
        include_schema: { type: "boolean", description: "Inline each endpoint's full input/output JSON Schema (default false — only content-addressed refs are returned; fetch the full schema at the schema step via `oasis_schema`)." },
      },
      required: ["query"],
    },
  },
  {
    name: "oasis_schema",
    description:
      "The discovery `schema` step: fetch one endpoint's normalized request/response JSON Schema (2020-12). Pass the `endpoint_id` from a discover/search/resolve result; returns the full inlined `input_schema` (location-keyed: path/query/headers/body) + `output_schema` alongside their content-addressed refs and `schema_source`. Advisory — captured from the provider spec, may be stale; the runtime 402 is authoritative, so validate the live response at the boundary.",
    schema: {
      type: "object",
      properties: {
        endpoint_id: { type: "string", description: "The endpoint's SHA-256 id (from a discover/search/resolve result)." },
      },
      required: ["endpoint_id"],
    },
  },
  {
    name: "oasis_search",
    description:
      "Utility: classify a natural-language task to its OASIS capability intents (the task-type) — routing/introspection only, NO endpoint resolution. Returns ranked capability intents. Use `oasis_discover` to actually find endpoints; reach for this only when you want the classification itself (routing, analytics, categorizing a query).",
    schema: {
      type: "object",
      properties: {
        query: { type: "string", description: "The task in natural language." },
        limit: { type: "number", description: "Max results (default 8)." },
      },
      required: ["query"],
    },
  },
  {
    name: "oasis_taxonomy",
    description:
      "Utility: return the OASIS controlled vocabulary to bind a service INTO — existing task capabilities (+aliases), facet enums (domain/action/modality/freshness), and the closed entity vocab. Call before authoring or updating a capability.",
    schema: { type: "object", properties: {} },
  },
  {
    name: "oasis_validate",
    description:
      "Utility: validate a contribution against the taxonomy — either a task-intent capability (`intent`) or an endpoint→capability binding (`binding`). Returns { valid, errors, warnings }. The SAME checks CI runs on the PR.",
    schema: {
      type: "object",
      properties: {
        intent: { type: "object", description: "A capability intent object to validate." },
        binding: { type: "object", description: "A service binding: { bindings: [{ origin, method, path, capabilities }] }." },
      },
    },
  },
];

// Arm-derived routing (OASIS_ARM_ROUTING=1): the robust query→ENDPOINT arm disambiguates homonyms the
// thin query→INTENT match can't ("place an AI phone call" → voice_call, NOT blockchain_rpc whose LABEL
// is "Call blockchain JSON RPC"). Read the intents the arm's top endpoints BIND to, then RRF-fuse with
// the hybrid caps — arm-derived as the precision primary (×2), hybrid for recall on oblique queries.
// Returns a ranked list of intent_ids. See docs/proposals/unified-find.md.
function armDerivedRouting(armHits, hybridCapIds, k = 12) {
  // Thin endpoints (no documented 200, no inputs) are stubs — their BINDINGS are unreliable, the very
  // noise that lets "book a flight" pick up a book-metadata endpoint from the deep tail. Tally only the
  // substantive top endpoints (the clean signal the arm-routing proof used).
  const thin = (ep) => !((ep.responses && ep.responses.has200) || (ep.inputs && ep.inputs.length));
  const armScore = new Map();
  armHits.filter((h) => !thin(h.ep)).slice(0, 8).forEach((h, rank) => {
    for (const c of (h.ep.capabilities ?? [])) armScore.set(c, (armScore.get(c) ?? 0) + 1 / (rank + 1));
  });
  const armRanked = [...armScore.entries()].sort((a, b) => b[1] - a[1]).map(([id]) => id);
  const K0 = 60, fused = new Map();
  armRanked.forEach((id, r) => fused.set(id, (fused.get(id) ?? 0) + 2 / (K0 + r)));    // precision primary
  hybridCapIds.forEach((id, r) => fused.set(id, (fused.get(id) ?? 0) + 1 / (K0 + r))); // recall
  return [...fused.entries()].sort((a, b) => b[1] - a[1]).map(([id]) => id).slice(0, k);
}

// Per-intent magnitude of arm support: Σ 1/(rank+1) over the substantive top-8 arm endpoints bound to
// each intent. The clean signal — stubs (thin) excluded — used by both the router and the guard.
function armSupportScores(armHits) {
  const thin = (ep) => !((ep.responses && ep.responses.has200) || (ep.inputs && ep.inputs.length));
  const s = new Map();
  armHits.filter((h) => !thin(h.ep)).slice(0, 8).forEach((h, rank) => {
    for (const c of (h.ep.capabilities ?? [])) s.set(c, (s.get(c) ?? 0) + 1 / (rank + 1));
  });
  return s;
}

// Surgical homonym GUARD (OASIS_ARM_GUARD=1): keep hybrid routing as-is, override its #1 ONLY when the
// arm FLATLY rejects it — hybrid's #1 has zero support among the arm's clean top-8 endpoints, the arm
// instead strongly backs a different intent (its #1 endpoint binds to it), and that intent is already a
// hybrid candidate. Catches "book a flight"→book_lookup / homonym noise without disturbing on-task #1s.
function armGuard(armHits, hybridOrder) {
  if (hybridOrder.length < 2) return hybridOrder;
  const sc = armSupportScores(armHits);
  const armTop = [...sc.entries()].sort((a, b) => b[1] - a[1])[0];
  if (!armTop) return hybridOrder;
  const [armTopId, armTopVal] = armTop;
  const h1 = hybridOrder[0];
  if ((sc.get(h1) ?? 0) === 0 && armTopVal >= 1.0 && armTopId !== h1 && hybridOrder.includes(armTopId)) {
    return [armTopId, ...hybridOrder.filter((id) => id !== armTopId)];
  }
  return hybridOrder;
}

async function oasisSearch({ query, limit = 8 }) {
  if (!query || !String(query).trim()) return { error: "query is required" };
  const hits = await searchHybridWithFallback(query, bundle, lanceDir, Math.max(limit, 12));
  const capHits = hits.filter((h) => h.kind === "capability");
  let order = capHits.map((h) => h.capability_id);
  // Homonym guard is ON by default (validated +2/broke-0 on the 240; set OASIS_ARM_GUARD=0 to disable).
  // OASIS_ARM_ROUTING=1 is the experimental full arm-derived router (net −8 on the 240 — kept for A/B,
  // not shipped). See docs/proposals/unified-find.md.
  const routeOn = process.env.OASIS_ARM_ROUTING === "1";
  const guardOn = process.env.OASIS_ARM_GUARD !== "0";
  if ((routeOn || guardOn) && endpointArm.ready) {
    const armHits = armRerank(endpointArm.topK(await embedText(query), 40));
    order = routeOn ? armDerivedRouting(armHits, order, limit) : armGuard(armHits, order);
  }
  const capabilities = order.slice(0, limit).map((id) => {
    const h = capHits.find((x) => x.capability_id === id), c = capById.get(id);
    return (h || c) ? { intent_id: id, label: h?.label ?? c?.label, summary: h?.summary ?? c?.summary } : null;
  }).filter(Boolean);
  const endpoints = hits
    .filter((h) => h.kind === "endpoint")
    .slice(0, 3)
    .map((h) => ({ intent_id: h.capability_id, endpoint_id: h.endpoint_id, summary: h.label, target: callTarget(h), price_usd: h.price_usd }));
  return { capabilities, endpoints };
}

function oasisResolve({ intent_id, query, limit = 8 }) {
  const intent = capById.get(intent_id);
  if (!intent) return { error: `unknown intent_id: ${intent_id}` };
  const endpoints = resolveEndpointsForQuery(intent, bundle.endpoints, query, limit).map(
    (e) => ({
      endpoint_id: e.id,
      method: e.method,
      target: e.catalog ? callTarget(e) : `${e.origin}${e.path}`,
      summary: e.summary,
      price_usd: e.payment?.price_usd,
      inputs: (e.inputs ?? []).slice(0, 8),
      rails: (e.payment?.rails ?? []).map((r) => r.protocol),
      ...schemaRefsOf(e),
    }),
  );
  const related = relatedOptions(intent, bundle).map((r) => ({
    relation: r.relation_label,
    intent_id: r.intent_id,
    label: r.label,
  }));
  return { intent: { id: intent.id, label: intent.label }, endpoints, related };
}

// The schema step: resolve one endpoint's normalized input/output JSON Schema (2020-12) against the
// content-addressed store — full inlined schemas + refs + source. Advisory; runtime 402 is authoritative.
function oasisSchema({ endpoint_id }) {
  if (!endpoint_id || !String(endpoint_id).trim()) return { error: "endpoint_id is required" };
  const rec = bundle.endpoints.find((e) => e.id === endpoint_id);
  if (!rec) return { error: `unknown endpoint_id: ${endpoint_id}` };
  return resolveEndpointSchemas(rec, schemaStore);
}

// Unified next_steps for oasis_find: the data-driven entity-flow CLUSTER (everything that consumes an
// entity the task involves — Place=Japan → weather/reviews/places — with LOOSE caps + act-steps
// included) UNIONED with the curated authored links. Same entity-flow engine as oasis_next, but
// cluster-shaped instead of a-few-leads-shaped. See docs/proposals/unified-find.md.
// The unified "what's next" list. The FORWARD cluster is seeded from entities extracted from the QUERY
// (works on the first call — no held results). When the caller passes `held` (entities it now holds, from
// discover's finding/entities — i.e. call 2+), INVESTIGATIVE leads about what it holds are folded into the
// SAME list. One list out; `why` on each item carries the relationship. See docs/proposals/oasis-discover.md.
async function buildNextSteps(caps, query, held = null) {
  const topIntent = caps[0] ? capById.get(caps[0].capability_id) : null;
  if (!topIntent) return [];
  const toStep = (l) => ({ intent_id: l.intent_id, do: l.label, why: l.why,
    endpoint: callTarget(l.top_endpoint),
    price_usd: l.top_endpoint?.price_usd });
  let cluster = [], heldLeads = [];
  const runtime = await getEntityFlowRuntime();
  if (runtime) {
    const topicalScores = new Map(caps.map((c) => [c.capability_id, c.score]));
    // forward cluster — entities extracted from the QUERY; fall back to the routed intent's consumed TYPES
    const extraction = extractEntities({ finding: query, source_intent_id: topIntent.id, bundle, capabilitiesById: capById });
    let qHeld = (extraction.entities ?? []).filter((e) => e.kind !== "observation");
    if (!qHeld.length) qHeld = (topIntent.consumes ?? []).map((c) => ({ entity: c.entity, kind: "identity", role: c.role }));
    if (qHeld.length) {
      const r = suggestFollowUps(
        { source_intent_id: topIntent.id, entities: qHeld, finding: query },
        runtime,
        { capabilities: curatedCaps, endpoints: bundle.endpoints, topicalScores, limit: 8,
          shape: { perEntityCap: 99, perDomainCap: 99, relevanceFloor: 0.25, includeAct: true } },
      );
      cluster = (r.investigative ?? []).map(toStep);
    }
    // investigative leads — what consumes the identity the agent now HOLDS (discover call 2+ only)
    if (held && held.length) {
      const r2 = suggestFollowUps(
        { source_intent_id: topIntent.id, entities: held, exclude: [topIntent.id], finding: query },
        runtime,
        { capabilities: curatedCaps, endpoints: bundle.endpoints, topicalScores, limit: 8 },
      );
      heldLeads = (r2.investigative ?? []).map(toStep);
    }
  }
  const rel = legacyRelatedGroups(topIntent);
  const links = [...rel.next_steps, ...rel.alternatives, ...rel.drill_down]
    .map((s) => ({ intent_id: s.intent_id, do: s.label, why: s.why, endpoint: s.endpoint, price_usd: s.price_usd }));
  // held-leads first (specific to what you hold), then the forward cluster, then curated links; dedup, cap
  const cap = held && held.length ? 8 : 6;
  const out = []; const seen = new Set([topIntent.id]);
  for (const s of [...heldLeads, ...cluster, ...links]) { if (!s.intent_id || seen.has(s.intent_id)) continue; seen.add(s.intent_id); out.push(s); if (out.length >= cap) break; }
  return out;
}

function cosine(a, b) {
  if (!a || !b || a.length !== b.length) return 0;
  let dot = 0, na = 0, nb = 0;
  for (let i = 0; i < a.length; i++) { dot += a[i] * b[i]; na += a[i] * a[i]; nb += b[i] * b[i]; }
  return na && nb ? dot / (Math.sqrt(na) * Math.sqrt(nb)) : 0;
}

// Hybrid-match signals for COMPOSITIONAL recipes (e.g. community local recs), where whole-query
// embedding can't separate positives from near-miss negatives ("sushi near me" vs "sushi per reddit").
// Such a recipe declares match.mode:"hybrid" + require:[source_lens, place]; we then gate on a LOW
// embedding floor AND the presence of those structural parts. Sharp recipes keep the cosine gate.
const SRC_LENS = /(reddit|r\/|subreddit|yelp|google review|tripadvisor|trip advisor|\bforum|according to|recommend|\breview|rated|rating|twitter| on x\b|instagram|tiktok|nextdoor|foursquare|tabelog|facebook|the internet|people online|\bonline\b|everyone|crowd|\brave|quora|hacker ?news|\blocals?\b|swear by|people (say|go|love)|favou?rite)/i;
const hasSourceLens = (q) => SRC_LENS.test(String(q || ""));
function hasPlace(q) {
  const finding = String(q || "");
  try {
    if ((extractEntities({ finding, bundle, capabilitiesById: capById }).entities ?? []).some((e) => e.entity === "Place")) return true;
  } catch { /* fail-soft */ }
  return /\bnear me\b|\bnearby\b/i.test(finding);
}
// A recipe may declare `requires` — applicability preconditions the QUERY must satisfy (a place, a
// community source). Those names are the recipe's DECLARATIVE contract; everything technical (which
// detector runs, the recall floor) lives HERE in the serving, never in the recipe YAML. Recipes with
// no `requires` match on plain goal-embedding cosine.
const HYBRID_FLOOR = 0.55; // recall bar for precondition-gated recipes — tuning lives in serving, not YAML.
// Set to 0.55 (not 0.5) to err toward precision: below it, place+source can co-occur without a genuine
// recommendation intent ("read the top comment on the r/nyc thread"). We'd rather not show than show a
// low-confidence match — next_steps is the fallback. With the gateway, it is also the recall bar for every
// recipe Jev reads (matchWorkflow).
const REQUIRE_DETECTORS = { place: hasPlace, community_source: hasSourceLens };
function workflowGate(w, score, query) {
  const requires = w.requires ?? [];
  if (requires.length) {
    return score >= HYBRID_FLOOR && requires.every((sig) => REQUIRE_DETECTORS[sig]?.(query));
  }
  return score >= WF_THRESHOLD;
}

// Source-aware workflow STEP resolution: pick each step's endpoint from the FULL ep→intent binding, led
// by query↔endpoint semantics, with a bonus for endpoints whose URL matches a community source the user
// named ("according to reddit"). Validated 24%→96% recall on a blind battery. Default ON; set
// OASIS_WF_LEGACY_STEP=1 to revert to the legacy do-text/satisfies path for A/B.
const WF_SOURCE_AWARE = process.env.OASIS_WF_LEGACY_STEP !== "1";
const WF_DEDUP = process.env.OASIS_WF_NO_DEDUP !== "1"; // plan-level provider diversity (default on)
// Price breaks near-ties among a step's vetted calls (stepPricePenalties): the score loses this much per tenfold
// over the cheapest priced candidate. OASIS_WF_PRICE_WEIGHT=0 turns it off.
const WF_PRICE_WEIGHT = Number(process.env.OASIS_WF_PRICE_WEIGHT ?? 0.01);
const isPlatform = buildPlatformGazetteer(bundle.endpoints);

// Liveness / host-health gate: dist/endpoint-health.json (built by scripts/build-health.mjs — an unpaid
// liveness probe rolled up per host). Drops endpoints on DEAD hosts + confirmed-dead routes so a dead
// endpoint never surfaces. Fail-soft: no sidecar → no gating. Disable with OASIS_HEALTH_GATE=0.
let HEALTH = null;
try { HEALTH = JSON.parse(readFileSync(path.join(DIST, "endpoint-health.json"), "utf8")); } catch { /* no sidecar → gate off */ }
const healthGate = makeHealthGate(HEALTH, { disabled: process.env.OASIS_HEALTH_GATE === "0" });
const HEALTH_GATE = healthGate.enabled;
const isDead = (ep) => healthGate.isDead(ep);
if (HEALTH) console.error(`[oasis] health gate ${HEALTH_GATE ? "ON" : "off"} — ${HEALTH.stats?.hosts_dead} dead hosts, ${HEALTH.stats?.endpoints_on_dead_hosts} endpoints gated`);

// Which recipe, if any, the request asks for. Recall: recipes whose goal embedding is near the query (at least
// HYBRID_FLOOR) and whose declared `requires` hold, nearest first. Precision: Jev reads the request against the
// nearest few recipes' goals and steps and says whether the user wants the whole plan rather than one step of
// it or something that only shares words. Without the gateway, or when it gives no answer, the cosine gate
// decides as before (workflowGate).
const WF_JUDGE_TOP = 3;
export async function matchWorkflow(queryVec, query) {
  const scored = workflows.map((w) => ({ w, score: cosine(queryVec, w.vector) })).sort((a, b) => b.score - a.score);
  const rr = rerankCfg();
  if (rr.on(query)) {
    const cands = scored
      .filter((x) => x.score >= HYBRID_FLOOR && (x.w.requires ?? []).every((sig) => REQUIRE_DETECTORS[sig]?.(query)))
      .slice(0, WF_JUDGE_TOP);
    if (!cands.length) return null;
    const judged = await judgeRecipes(query, cands.map((x) => ({ id: x.w.id, goal: x.w.goal, steps: x.w.steps.map((st) => st.do) })), { timeoutMs: rr.timeoutMs });
    if (judged.size) {
      const best = cands.map((x) => ({ ...x, fit: judged.get(x.w.id) ?? -1 })).sort((a, b) => b.fit - a.fit)[0];
      return best.fit >= rr.yes ? best : null;
    }
  }
  return scored.find((x) => workflowGate(x.w, x.score, query)) ?? null;
}

// A step vetted when the recipes were built (scripts/build-workflows.mjs) carries `candidates`: the calls
// discover returned for the step's own `do` text, each with Jev's fit for it. Pick among them for THIS request:
// fit, plus closeness to the request (it names a role, a city, a platform), plus the platform the user named,
// less a small price term so that among calls about equally fit the cheaper one leads. A call a wallet paying
// over x402 cannot place (walletCannotPay: Treg's own tools, Orthogonal under x402's minimum; or a live call
// refused it, wallet_refused_ids in the health sidecar) goes after every call it can.
function rankVettedStep(step, queryVec, srcTokens) {
  const sem = (ep) => (endpointArm.ready ? Math.max(0, endpointArm.cosineToEndpoint(queryVec, endpointKey(ep)) ?? 0) : 0);
  const named = (ep) => (srcTokens.some((t) => sourceTextOf(ep).includes(t)) ? 1 : 0);
  const rows = step.candidates.map((c) => ({ ep: recordById.get(c.id), fit: c.fit })).filter((x) => x.ep)
    .map((x) => ({ ...x, call: stepCall(x.ep) }));
  const pricePen = stepPricePenalties(rows.map((x) => x.call.price_usd), WF_PRICE_WEIGHT);
  const refused = (x) => (walletCannotPay(x.call.catalog, x.ep.catalog?.listing_id, x.call.price_usd) || healthGate.walletRefused(x.ep) ? 1 : 0);
  return rows
    .map((x, i) => ({ ...x, refused: refused(x), score: (x.fit ?? 0) + sem(x.ep) + named(x.ep) - pricePen[i] }))
    .sort((a, b) => a.refused - b.refused || b.score - a.score);
}

const stepCall = (e, fit) => {
  if (!e.catalog) return { method: e.method, url: `${e.origin}${e.path}`, summary: e.summary, price_usd: e.payment?.price_usd, rails: (e.payment?.rails ?? []).map((r) => r.protocol), endpoint_id: e.id };
  const p = presentEndpoint(e, "workflow");
  return fit == null ? p : { ...p, fit: +fit.toFixed(2) };
};

// The matched recipe with each step resolved to a live call. Additive to next_steps: OASIS suggests the
// route, the agent decides whether to run it.
async function buildRecommendedWorkflows(queryVec, query) {
  if (!workflows.length || !queryVec) return [];
  const top = await matchWorkflow(queryVec, query);
  if (!top) return [];
  const { w, score } = top;
  let total = 0;
  // Source-aware: extract the platform the user named (empty when none) once for all steps.
  const srcTokens = WF_SOURCE_AWARE ? extractSource(query, isPlatform) : [];
  // Plan-level diversity: a provider isn't reused across steps unless it's the named source. Set
  // OASIS_WF_NO_DEDUP=1 to disable.
  const usedIds = new Set(), usedHosts = new Set();
  const steps = w.steps.map((s, i) => {
    const intent = capById.get(s.intent);
    let e, fit, alternatives = [], unresolved = false;
    if (Array.isArray(s.candidates)) {
      // Vetted at build time: only calls judged to do the step are eligible. None → say so, never guess.
      let ranked = rankVettedStep(s, queryVec, srcTokens);
      if (HEALTH_GATE) { const live = ranked.filter((x) => !isDead(x.ep)); if (live.length) ranked = live; }
      e = WF_DEDUP ? pickDiverseStepEndpoint(ranked.map((x) => x.ep), usedIds, usedHosts, srcTokens) : ranked[0]?.ep;
      fit = ranked.find((x) => x.ep === e)?.fit;
      alternatives = ranked.filter((x) => x.ep !== e).slice(0, 2).map((x) => ({
        vendor: x.ep.catalog?.vendor ?? x.ep.origin, price_usd: x.ep.catalog ? stepCall(x.ep).price_usd : x.ep.payment?.price_usd,
        ...(x.fit != null ? { fit: +x.fit.toFixed(2) } : {}), endpoint_id: x.ep.id,
      }));
      unresolved = !e;
    } else if (intent && WF_SOURCE_AWARE) {
      // Resolve the step's intent to a live endpoint FROM THE USER'S QUERY (a workflows.json built before
      // step vetting): full binding + semantic lead + source bonus, then dedup for plan diversity.
      let ranked = resolveWorkflowStep(intent, bundle.endpoints, query, {
        semanticOf: endpointArm.ready ? (ep) => endpointArm.cosineToEndpoint(queryVec, endpointKey(ep)) : undefined,
        sourceTokens: srcTokens,
        max: (WF_DEDUP || HEALTH_GATE) ? 10 : 1,
      });
      if (HEALTH_GATE) { const live = ranked.filter((x) => !isDead(x)); if (live.length) ranked = live; } // drop dead, keep best if all dead
      e = WF_DEDUP ? pickDiverseStepEndpoint(ranked, usedIds, usedHosts, srcTokens) : ranked[0];
    } else if (intent) {
      const legacy = resolveEndpointsForQuery(intent, bundle.endpoints, s.do || intent.label, HEALTH_GATE ? 10 : 1);
      const live = HEALTH_GATE ? legacy.filter((x) => !isDead(x)) : legacy;
      e = (live.length ? live : legacy)[0];
    }
    if (e) { usedIds.add(e.id); usedHosts.add(providerKeyOf(e)); }
    const call = e ? stepCall(e, fit) : null;
    if (call?.price_usd != null) total += call.price_usd;
    return {
      n: i + 1,
      intent_id: s.intent,
      do: s.do,
      ...(s.optional ? { optional: true } : {}),
      ...(s.gate ? { gate: s.gate } : {}),
      ...(s.tip ? { tip: s.tip } : {}),
      endpoint: call,
      ...(alternatives.length ? { alternatives } : {}),
      ...(unresolved ? { note: "No listed API clearly does this step; the agent has to cover it another way." } : {}),
    };
  });
  return [{
    id: w.id,
    goal: w.goal,
    shape: w.shape,
    match_score: Number(score.toFixed(4)),
    ...(top.fit != null ? { fit: +top.fit.toFixed(2) } : {}),
    source: "community",
    steps,
    total_price_usd: Number(total.toFixed(6)),
    produces: w.produces,
    note: "OASIS suggests this route; your agent executes it. Steps resolve to fresh endpoints each call.",
  }];
}

// One-hop prototype: collapse search→resolve SERVER-side. Hybrid discovery (capability
// vectors give recall on oblique queries) is expanded into a single FLAT, ranked endpoint
// list with payment metadata inline, PLUS a next_steps map (buildNextSteps) — the agent
// makes ONE call and gets "here's an endpoint, and here's what you can do next".
async function oasisDiscover({ query, finding, entities, limit = 12, include_schema = false }) {
  if (!query || !String(query).trim()) return { error: "query is required" };
  limit = Math.min(Math.max(1, Math.trunc(Number(limit)) || 12), 50);
  const hits = await searchHybridWithFallback(query, bundle, lanceDir, 12);
  // The query embedding is the ONE live model call (memoized) — shared by the semantic
  // rerank, the gated arm, and condfuse so no path embeds the query twice.
  let _qv = null;
  const getQueryVec = async () => (_qv ??= await embedText(query));
  // Conditional semantic rescue for the concentrated top bucket: precompute the cosine lookup
  // once (sync, over in-memory endpoint vectors) so resolveEndpointsForQuery can call it per ep.
  let semanticOf;
  if (SEMRANK_ON && endpointArm.ready) {
    const sv = await getQueryVec();
    semanticOf = (ep) => endpointArm.cosineToEndpoint(sv, endpointKey(ep)) ?? 0;
  }
  // The recipe match runs beside the endpoint ranking: it embeds nothing new and its Jev calls overlap the rerank's.
  const wfPromise = getQueryVec().then((qv) => buildRecommendedWorkflows(qv, query)).catch(() => []);
  const out = [];
  const seen = new Set();
  // One slot per vendor call (catalog listings) or per address (crawl records); see presentEndpoint.
  const addRec = (ep, via) => {
    const k = slotOf(ep);
    if (seen.has(k)) return;
    seen.add(k);
    out.push(presentEndpoint(ep, via));
  };
  for (const h of hits) {
    if (h.kind !== "endpoint" || (HEALTH_GATE && isDead(h))) continue;
    const rec = recordById.get(h.endpoint_id);
    if (rec) addRec(rec, "match");
    else {
      const k = `${h.method} ${h.origin}${h.path}`;
      if (!seen.has(k)) { seen.add(k); out.push({ method: h.method, url: `${h.origin}${h.path}`, summary: h.label, price_usd: h.price_usd, via: "match", endpoint_id: h.endpoint_id, ...schemaRefsOf(h) }); }
    }
  }
  // Concentrate on the TOP-routed intent — return many of ITS providers — and pull only
  // a couple from each subsequent intent as a fallback (mainly when the top is thin).
  // Resolving 3 from every routed intent padded the list with adjacent-capability
  // endpoints, diluting precision (dogfooding tail-drift: ~38% vs ~72%).
  // For the top intent, prefer one endpoint per DISTINCT host first, so the flat list
  // maximizes distinct relevant providers instead of stacking several paths on one host.
  const caps = hits.filter((h) => h.kind === "capability");
  // Build concentration (out) — its #1 is the intent-path's pick, pinned below when routing is confident.
  caps.forEach((h, i) => {
    if (out.length >= limit) return;
    const intent = capById.get(h.capability_id);
    if (!intent) return;
    // Semantic rescue applies to the concentrated top bucket only — where the rank-1 gap lives.
    const pool = resolveEndpointsForQuery(intent, bundle.endpoints, query, i === 0 ? limit * 3 : 4, i === 0 ? semanticOf : undefined);
    const addEp = (e) => {
      if (HEALTH_GATE && isDead(e)) return;
      addRec(e, h.capability_id);
    };
    if (i === 0) {
      const seenHost = new Set();
      for (const e of pool) { if (out.length >= limit) break; const ho = providerKeyOf(e); if (seenHost.has(ho)) continue; seenHost.add(ho); addEp(e); }
      for (const e of pool) { if (out.length >= limit) break; addEp(e); } // fill remaining (allow same-host)
    } else {
      for (const e of pool.slice(0, 2)) { if (out.length >= limit) break; addEp(e); }
    }
  });
  // ── UNIFIED FIND: the query→endpoint vector ARM is the base — pure query-first retrieval, which
  // scores ~80% P@1 (vs ~69% for the old intent-first concentration and ~78% for a vector-search baseline). A confident
  // intent-#1 "pin" to recover the ~17 moat cases the arm distracts on (e.g. "voice"→TTS not a
  // script-writer) was tried but regressed more than it recovered (net −23/240 — even with arm
  // corroboration), so the base is pure arm; moat recovery needs a smarter fusion (TODO —
  // docs/proposals/unified-find.md). Degrades to concentration when the vector cache is absent.
  let endpoints;
  let note; // set when the rerank finds no call that does the task
  let routedCaps = caps; // hybrid order; guarded below when the arm is available
  let armSupport = null; // capability_id → arm support; prunes the matched_capabilities tail (see below)
  if (endpointArm.ready) {
    const qv = await getQueryVec();
    const cfg = rankCfg();
    let armHits = armRerank(endpointArm.topK(qv, limit * 8));
    if (Object.values(cfg.names).some((w) => w > 0)) {
      const ni = getNameIndex();
      const qn = ni.queryNames(query);
      armHits = armHits.map((a) => ({ ...a, score: a.score + ni.adjust(qn, a.ep, cfg.names) })).sort((x, y) => y.score - x.score);
    }
    armSupport = armSupportScores(armHits); // which intents the arm's clean top-8 endpoints actually bind to
    const floor = cfg.floor > 0 && armHits.length ? armHits[0].score - cfg.floor : -Infinity;
    let order = armHits.filter((a) => a.score >= floor);
    // Rerank: Jev reads the nearest distinct calls and says whether each does the task. Text closeness alone
    // put the right call 2nd to 12th in 34 of the 48 dev tasks it got wrong (eval/catalog/README.md).
    const rr = rerankCfg();
    let fit = null; // call_id -> Jev's probability that the call does the task
    let reranked = false;
    if (rr.on(query) && armHits.length > 1) {
      const firstOf = new Map(); // call slot -> its best hit, in vector order
      for (const a of armHits) {
        if (!a.ep.catalog || !callTexts().has(a.ep.catalog.call_id) || firstOf.has(slotOf(a.ep))) continue;
        firstOf.set(slotOf(a.ep), a);
        if (firstOf.size >= rr.top) break; // a hard ceiling on paid calls, whatever `limit` asks for
      }
      const cands = [...firstOf.values()];
      const judged = await judgeCalls(query, cands.map((a) => ({ call_id: a.ep.catalog.call_id, ...callTexts().get(a.ep.catalog.call_id) })), { timeoutMs: rr.timeoutMs });
      if (judged.size >= Math.ceil(cands.length / 2)) { // too few answers (gateway down or slow): keep the vector order
        fit = judged;
        if (Math.max(...judged.values()) >= rr.yes) {
          const p = (a) => judged.get(a.ep.catalog.call_id) ?? -1;
          order = cands.filter((a) => p(a) >= rr.drop).sort((x, y) => p(y) - p(x) || y.score - x.score);
          reranked = true;
        }
      }
    }
    const list = [];
    const slots = new Set(); // one per vendor call / address
    const byProvider = new Map(); // provider (host, or vendor for a catalog listing) -> { n shown, first score }
    const take = (a, firstPass) => {
      const s = slotOf(a.ep), pv = providerKeyOf(a.ep);
      const seen = byProvider.get(pv);
      if (slots.has(s)) return;
      // After a rerank every call shown was judged to do the task, so only the slot cap applies.
      if (firstPass && seen && (seen.n >= cfg.vendorSlots || (!reranked && a.score < seen.first - cfg.vendorGap))) return;
      slots.add(s);
      byProvider.set(pv, seen ? { n: seen.n + 1, first: seen.first } : { n: 1, first: a.score });
      const e = presentEndpoint(a.ep, "arm");
      const pf = fit?.get(a.ep.catalog?.call_id);
      list.push(pf == null ? e : { ...e, fit: +pf.toFixed(2) });
    };
    for (const a of order) { if (list.length >= limit) break; if (HEALTH_GATE && isDead(a.ep)) continue; take(a, true); }
    for (const a of order) { if (list.length >= limit) break; if (HEALTH_GATE && isDead(a.ep)) continue; take(a, false); } // same-provider backfill if short
    endpoints = list.slice(0, limit);
    if (fit && !reranked) note = "No listed API clearly does this task (every `fit` is under 0.5); these are the nearest by description.";
    // Seed next_steps from the GUARDED top intent (default-on): when the arm flatly rejects hybrid's #1
    // (a homonym), reorder so the cluster grows from the right capability. Reuses these arm hits.
    if (process.env.OASIS_ARM_GUARD !== "0") {
      const ordered = armGuard(armHits, caps.map((c) => c.capability_id));
      routedCaps = ordered.map((id) => caps.find((c) => c.capability_id === id)).filter(Boolean);
    }
  } else {
    endpoints = out.slice(0, limit); // no vectors → concentration
  }
  // next_steps: the "what can you do next" map a pure-vector engine can't return — the entity-flow CLUSTER
  // from the QUERY (e.g. Place=Japan → weather/reviews/places) + curated links, plus (when the caller passes
  // finding/entities, i.e. call 2+) investigative leads about what it now HOLDS.
  let held = null;
  if ((finding && String(finding).trim()) || (Array.isArray(entities) && entities.length)) {
    const ex = extractEntities({ finding, explicitEntities: entities, source_intent_id: routedCaps[0]?.capability_id, bundle, capabilitiesById: capById });
    held = (ex.entities ?? []).filter((e) => e.kind !== "observation");
  }
  const next_steps = await buildNextSteps(routedCaps, query, held);
  // recommended_workflows: a contributed recipe matching this goal, with each step resolved to a live
  // endpoint. Additive — the agent picks: run the workflow, hit one endpoint, or explore next_steps.
  const recommended_workflows = await wfPromise;
  // matched_capabilities: the capabilities the RETURNED endpoints actually serve — a summary of what
  // discover found, NOT a parallel intent guess. The hybrid classifier pads its tail with homonym noise
  // (a real-estate query pulls in commerce.find_deals / commerce.compare_price on "$400K"/"deal"/"price" tokens);
  // those intents have ZERO backing among the arm's clean top-8 endpoints. Keep the routed #1 (the anchor
  // next_steps grows from) and drop tail intents with no arm support, preserving hybrid order among the
  // survivors. Degrades to the raw hybrid order when the arm is absent (no vectors). oasis_search stays the
  // unpruned classifier — it's a classify-only utility where the full ranked list is the point.
  const shortlist = armSupport
    ? routedCaps.filter((c, i) => i === 0 || (armSupport.get(c.capability_id) ?? 0) > 0)
    : routedCaps;
  const matched_capabilities = shortlist.slice(0, 8)
    .map((c) => {
      const cap = capById.get(c.capability_id);
      if (!cap) return null;
      const m = { intent_id: c.capability_id, label: cap.label };
      // Real strength signal for callers + the dashboard bars: arm support = Σ 1/(rank+1) over the
      // arm's clean top-8 endpoints bound to this capability. Omitted when the arm is absent (no vectors).
      if (armSupport) m.score = Number((armSupport.get(c.capability_id) ?? 0).toFixed(4));
      return m;
    })
    .filter(Boolean);
  // Opt-in progressive disclosure: inline each endpoint's full input/output schema (default off — the
  // returned objects carry only refs; the schema step / oasis_schema serves the full document).
  if (include_schema) {
    endpoints = endpoints.map((e) => {
      const r = resolveEndpointSchemas(e, schemaStore);
      return {
        ...e,
        ...(r.input_schema ? { input_schema: r.input_schema } : {}),
        ...(r.output_schema ? { output_schema: r.output_schema } : {}),
      };
    });
  }
  return { endpoints, ...(note ? { note } : {}), next_steps, matched_capabilities, ...(recommended_workflows.length ? { recommended_workflows } : {}) };
}

// oasis_find is a deprecated alias retained for back-compat; oasis_discover supersedes it (+ oasis_next).
async function oasisFind(args) {
  const { endpoints, next_steps } = await oasisDiscover(args ?? {});
  return { endpoints, next_steps };
}

function fmtFollowUp(lead) {
  return {
    intent_id: lead.intent_id,
    label: lead.label,
    bridging_entity: lead.bridging_entity,
    match_kind: lead.match_kind,
    why: lead.why,
    score: lead.score,
    forward: [],
    endpoint: lead.top_endpoint
      ? {
          method: lead.top_endpoint.method,
          url: `${lead.top_endpoint.origin}${lead.top_endpoint.path}`,
          price_usd: lead.top_endpoint.price_usd,
          rails: lead.top_endpoint.rails,
          ...(recordByKey.get(`${lead.top_endpoint.method} ${lead.top_endpoint.origin}${lead.top_endpoint.path}`)?.catalog
            ? { how: callTarget(lead.top_endpoint) }
            : {}),
        }
      : undefined,
  };
}

function legacyRelatedGroups(intent) {
  const options = relatedOptions(intent, bundle).slice(0, 12);
  const fmt = (o) => ({
    intent_id: o.intent_id,
    label: o.label,
    why: o.note,
    endpoint: callTarget(o.top_endpoint),
    price_usd: o.top_endpoint?.price_usd,
  });
  const byRel = (rels) => options.filter((o) => rels.includes(o.relation)).map(fmt);
  return {
    next_steps: byRel(["pipes_to"]),
    drill_down: byRel(["broader_of"]),
    generalize: byRel(["narrower_of"]),
    alternatives: byRel(["alternative_of", "sibling_of"]),
    prior_steps: byRel(["fed_by"]),
  };
}

// oasis_next v1: cross-domain investigative leads from held identity entities.
async function oasisNext({
  finding,
  entities: explicitEntities,
  intent_id,
  query,
  exclude_intent_ids = [],
  limit = 8,
} = {}) {
  const runtime = await getEntityFlowRuntime();
  if (!runtime) {
    if (intent_id || query) {
      let intent;
      if (intent_id) {
        intent = capById.get(intent_id);
        if (!intent) return { error: `unknown intent_id: ${intent_id}` };
      } else {
        const hits = await searchHybridWithFallback(query, bundle, lanceDir, 5);
        const top = hits.find((h) => h.kind === "capability");
        if (!top) return { error: "no capability matched the query" };
        intent = capById.get(top.capability_id);
      }
      const legacy = legacyRelatedGroups(intent);
      return {
        source: { intent_id: intent.id, label: intent.label },
        forward: [],
        investigative: [],
        entity_context: { method: "legacy_fallback", held: [] },
        ...legacy,
        hint: "entity-flow index not built — rebuild with pnpm run build",
      };
    }
    return { error: "entity-flow index not available — run pnpm run build" };
  }

  let source_intent_id = intent_id;
  if (!source_intent_id && query) {
    const hits = await searchHybridWithFallback(query, bundle, lanceDir, 5);
    const top = hits.find((h) => h.kind === "capability");
    if (!top) return { error: "no capability matched the query" };
    source_intent_id = top.capability_id;
  }

  const extraction = extractEntities({
    finding,
    explicitEntities,
    source_intent_id,
    bundle,
    capabilitiesById: capById,
  });

  if (!extraction.entities.length) {
    return {
      error: "no entities held — pass entities[] or a finding with extractable typed nouns",
    };
  }

  const source = source_intent_id ? capById.get(source_intent_id) : undefined;

  // Topical relevance of the finding → intents: reuse oasis_find's hybrid search over the SAME
  // intent vectors, so oasis_next ranks bridges by relevance to the finding, not just by type.
  let topicalScores;
  const topicalText = finding || query;
  if (topicalText) {
    const hits = await searchHybridWithFallback(topicalText, bundle, lanceDir, 200);
    topicalScores = new Map();
    for (const h of hits) {
      if (h.kind === "capability" && !topicalScores.has(h.capability_id)) {
        topicalScores.set(h.capability_id, h.score);
      }
    }
  }

  const result = suggestFollowUps(
    {
      source_intent_id,
      entities: extraction.entities,
      exclude: exclude_intent_ids,
      finding,
    },
    runtime,
    { limit, capabilities: curatedCaps, endpoints: bundle.endpoints, topicalScores },
  );

  const out = {
    source: source ? { intent_id: source.id, label: source.label } : undefined,
    entity_context: { method: extraction.method, held: extraction.entities },
    forward: [],
    forward_note: "v2 — forward (process-output chaining) is always [] in v1",
    investigative: result.investigative.map(fmtFollowUp),
  };

  if (!out.investigative.length && extraction.entities.some((e) => e.kind === "observation")) {
    out.hint = "pass identity entities (e.g. Place, Company) for cross-domain leads";
  }

  if (process.env.OASIS_NEXT_LEGACY === "1" && source) {
    Object.assign(out, legacyRelatedGroups(source));
  }

  return out;
}

export async function handleTool(name, args) {
  // Public surface: 1 core + oasis_schema (schema step) + 3 utilities.
  if (name === "oasis_discover") return oasisDiscover(args ?? {});
  if (name === "oasis_schema") return oasisSchema(args ?? {});
  if (name === "oasis_search") return oasisSearch(args ?? {});
  if (name === "oasis_taxonomy") return getTaxonomy();
  if (name === "oasis_validate") {
    // accepts either a capability intent ({intent}) or an endpoint→capability binding ({binding})
    if (args?.binding) return validateBinding(args.binding, bundle.endpoints);
    return validateSourceIntent(args?.intent ?? args ?? {});
  }
  // Deprecated aliases — superseded by oasis_discover / oasis_validate; still routed for back-compat.
  if (name === "oasis_find") return oasisFind(args ?? {});
  if (name === "oasis_next") return oasisNext(args ?? {});
  if (name === "oasis_resolve") return oasisResolve(args ?? {});
  if (name === "oasis_validate_binding") return validateBinding(args?.binding ?? args ?? {}, bundle.endpoints);
  return { error: `unknown tool: ${name}` };
}

/** The loaded index bundle + curated-capability lookup, for harnesses (compare.mjs). */
export { bundle, capById };

/** Anthropic Messages API tool shape ({ input_schema }). */
export const ANTHROPIC_TOOLS = TOOLS.map((t) => ({
  name: t.name,
  description: t.description,
  input_schema: t.schema,
}));

/** MCP tool shape ({ inputSchema }) — derived from the public surface (TOOLS): oasis_discover + the
 *  three utilities. The deprecated aliases (find/next/resolve/validate_binding) are routed by handleTool
 *  but intentionally not advertised here. */
export const MCP_TOOLS = TOOLS.map((t) => ({
  name: t.name,
  description: t.description,
  inputSchema: t.schema,
}));

/** OpenAI Chat Completions tool shape ({ type:"function", function:{ parameters } }).
 *  Works with any OpenAI-compatible provider (OpenAI, OpenRouter, Together, Groq,
 *  Ollama, LM Studio, vLLM, ...). */
export const OPENAI_TOOLS = TOOLS.map((t) => ({
  type: "function",
  function: { name: t.name, description: t.description, parameters: t.schema },
}));
