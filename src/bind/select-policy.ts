import { endpointId } from "../core/id.js";
import { providerKeyOf, sourceTextOf } from "../core/provider-key.js";
import { rankEndpointsNeutral, scoreEndpointNeutral } from "./score-endpoint.js";
import type { CapabilityIntent, EndpointRecord, SatisfiesRef } from "../core/types.js";
import {
  DEFAULT_QUERY_WEIGHT, DEFAULT_VOCAB_WEIGHT, DEFAULT_ID_WEIGHT, DEFAULT_NEUTRAL_SCALE,
  DEFAULT_KEYPHRASE_WEIGHT, DEFAULT_SEMRANK_WEIGHT, DEFAULT_SEMRANK_FLOOR,
  DEFAULT_BREADTH_PENALTY, BREADTH_THRESHOLD,
  DEFAULT_DOMAIN_PENALTY, DEFAULT_ACTION_PENALTY, DEFAULT_ENTITY_PENALTY, GATED_INTENTS,
  DEFAULT_QUALITY_WEIGHT, DEFAULT_PRICE_OUTLIER_PENALTY, DEFAULT_USAGE_WEIGHT,
  WORKFLOW_BASE_SCALE, WORKFLOW_SEMANTIC_WEIGHT, WORKFLOW_SOURCE_WEIGHT,
} from "../tuning.js";

export function satisfiesRefsToEndpoints(
  refs: SatisfiesRef[],
  endpoints: EndpointRecord[],
): EndpointRecord[] {
  const byKey = new Map(
    endpoints.map((e) => [`${e.origin}|${e.method}|${e.path}`, e]),
  );
  const out: EndpointRecord[] = [];
  for (const ref of refs) {
    const key = `${ref.origin}|${ref.method.toUpperCase()}|${ref.path.startsWith("/") ? ref.path : `/${ref.path}`}`;
    const ep = byKey.get(key);
    if (ep) out.push(ep);
  }
  return out;
}

/** Rank candidate endpoints for an intent using neutral quality signals only. */
export function selectEndpointsForIntent(
  intent: CapabilityIntent,
  endpoints: EndpointRecord[],
  max = 10,
): EndpointRecord[] {
  const candidates = satisfiesRefsToEndpoints(intent.satisfies, endpoints);
  // Pass the intent so its typed ports drive the per-relevance term, not just
  // the neutral quality prior.
  return rankEndpointsNeutral(candidates, max, intent);
}

export function selectRank(
  intent: CapabilityIntent,
  expectedEndpointId: string,
  endpoints: EndpointRecord[],
): number | null {
  const ranked = selectEndpointsForIntent(intent, endpoints);
  const idx = ranked.findIndex((ep) => ep.id === expectedEndpointId);
  return idx >= 0 ? idx + 1 : null;
}

const QUERY_STOP = new Set([
  "the", "and", "for", "with", "from", "this", "that", "you", "your", "what",
  "are", "how", "get", "give", "need", "want", "find", "into", "out", "now",
  "can", "should", "would", "could", "please", "tell", "show", "make", "have",
  "use", "let", "know", "any", "some", "one", "all", "than", "then", "they",
  // generic API/web filler that pollutes intent label/alias vocab (e.g. weather
  // aliases "get current weather", "air quality index" leak get/current/api/today)
  "api", "current", "today", "new", "app", "via", "using", "per", "data", "info",
  "service", "request", "response", "returns", "return", "will", "live", "real",
]);

function queryTokens(query: string): string[] {
  return [
    ...new Set(
      query
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, " ")
        .split(/\s+/)
        .filter((t) => t.length > 2 && !QUERY_STOP.has(t)),
    ),
  ];
}

// Match against the endpoint's OWN description, not search_text — the latter folds
// in the origin/provider title, so a reverse-geocode endpoint at host "openweather"
// or a market-cap endpoint at "crypto.*" spuriously matched the id tokens
// weather/crypto. Summary + path + inputs is the clean task signal.
function endpointText(ep: EndpointRecord): string {
  return `${ep.summary ?? ""} ${ep.description ?? ""} ${ep.path} ${(ep.inputs ?? []).join(" ")}`.toLowerCase();
}

/** Fraction of the given content tokens present in the endpoint's text. */
function lexicalScore(ep: EndpointRecord, tokens: string[]): number {
  if (tokens.length === 0) return 0;
  const text = endpointText(ep);
  let hits = 0;
  for (const t of tokens) if (text.includes(t)) hits += 1;
  return hits / tokens.length;
}

/** Absolute count of the given tokens present in the endpoint's text. Used for the
 *  id term so a long id (`crypto_spot_price`) isn't diluted: matching the head noun
 *  ("price") counts fully rather than as 1/3. */
function matchCount(ep: EndpointRecord, tokens: string[]): number {
  const text = endpointText(ep);
  let hits = 0;
  for (const t of tokens) if (text.includes(t)) hits += 1;
  return hits;
}

/**
 * The intent id's own tokens (minus the domain prefix) — the cleanest, lowest-noise
 * task discriminator: `data.weather_forecast` → [weather, forecast],
 * `finance.stock_quote` → [stock, quote]. Unlike the alias list, it carries no
 * generic filler, so an endpoint that mentions these words is almost certainly
 * on-task. This is the PRIMARY resolve-ranking signal.
 */
function intentIdTokens(intent: CapabilityIntent): string[] {
  const local = intent.id.split(".").slice(1).join(" ");
  return queryTokens(local.replace(/[_-]+/g, " "));
}

/** Broader task vocabulary (label + aliases, generic filler stopped out) — recall
 *  for cases where the id tokens don't literally appear in a good endpoint's text
 *  (e.g. speech_to_text vs a "transcribe audio" endpoint). */
function intentVocabTokens(intent: CapabilityIntent): string[] {
  return queryTokens([intent.label, ...(intent.aliases ?? [])].join(" "));
}

// Ranking weights, floors, and gate penalties are centralized in src/tuning.ts (imported above).
// The neutral quality prior (DEFAULT_NEUTRAL_SCALE) is a TIEBREAKER, not a ranker.
// NOTE: a popularity / usage signal (on-chain volume, revenue, recent uptick) is the
// intended PRIMARY quality ranker — among endpoints that do the same task, prefer the
// heavily-used and trending one. It is deliberately NOT implemented: per-endpoint usage
// could not be sourced cleanly at the time of writing (mppscan exposes it, x402scan does
// not). The goal, the data-source investigation, and concrete contributor steps live in
// docs/proposals/onchain-usage-ranking.md. Until it lands, resolve ranks on task fit +
// structural quality, with only a guard against absurd prices.

/** Keyword-relevance against PRE-COMPUTED endpoint keyphrases (ingest-time spaCy; serve = string
 *  match only). Counts query content-tokens present in the endpoint's keyphrase vocabulary — this
 *  surfaces on-task endpoints described by model/brand name (DALL-E, FLUX) that the id-token term
 *  misses, and de-weights bucket noise (QR/solar) whose keyphrases don't overlap the query.
 *  Env-gated (default 0 = off) so it's a safe, A/B-able addition. */
function keyphraseOverlap(ep: EndpointRecord, qTokens: string[]): number {
  const kp = ep.keyphrases;
  if (!kp || !kp.length || !qTokens.length) return 0;
  const vocab = new Set(kp.join(" ").split(/\s+/));
  let c = 0;
  for (const t of qTokens) if (vocab.has(t)) c++;
  return c;
}

/**
 * CONDITIONAL semantic rerank — the within-bucket fix for the rank-1 gap (correct-P@3 is 100%
 * but correct-P@1 lags: the right endpoint is in the bucket, lexical ranking just buries it on
 * a synonym gap the keyphrase/id terms can't bridge). `semanticOf` returns the query↔endpoint
 * cosine from the PRECOMPUTED endpoint vectors (ingest-time gemini), scored against the SAME
 * live query embedding already computed for routing — so this adds NO new live model, honoring
 * "all NLP at ingest, only the query embedding live".
 *
 * The FLOOR is the conditional gate, not a blend: cosine below it contributes 0, so only an
 * endpoint the query is *confidently* about gets promoted. That's what separates this from the
 * naive query↔endpoint fusion that regressed every time (−27 queries): a flat additive cosine
 * term lifts every mid-similarity sibling equally and dilutes the lexical wins; the floor makes
 * the term fire sparsely, as a rescue, leaving confident lexical buckets untouched. Env-gated
 * (weight default 0 = off) for clean A/B. Floor calibrated like the sparse-floor (embed-once,
 * rebind-many): high enough to ignore bucket noise, low enough to catch the real synonym cases.
 */
function semanticRescue(cos: number): number {
  return DEFAULT_SEMRANK_WEIGHT * Math.max(0, cos - DEFAULT_SEMRANK_FLOOR);
}

/** Catch-all penalty: down-weight endpoints whose host is bound to many intents. A host at
 *  50+ intents (2s.io 54, agentutility 53) is a generic multi-tool whose broad endpoints win
 *  rank-1 over specialist providers on lexical/semantic coincidence (the dominant rank-1 failure
 *  mode: 5/7 misses are a mega-host beating the correct specialist at rank 2-3). Linear above a
 *  threshold so specialists (breadth ~1-10) are untouched. Env-gated for A/B. */
function breadthPenalty(ep: EndpointRecord): number {
  const b = ep.host_breadth ?? 0;
  return b > BREADTH_THRESHOLD ? -DEFAULT_BREADTH_PENALTY * (b - BREADTH_THRESHOLD) : 0;
}

/* ---- Facet-compatibility gates (AUTHORED facets only; absence = pass) ----
 * Regex-derived endpoint facets are too noisy / vocab-misaligned to gate on corpus-wide (median
 * ~60-97% false mismatch — docs/proposals/binding-precision.md §metric). So these gates act ONLY on
 * AUTHORED facets (the labeled override set): `action` is never emitted by the deriver, and the
 * domain gate additionally requires `facets.authored`. Unlabeled endpoints are untouched. Env-gated
 * (default 0 = off) for clean A/B. */

/** Domains that legitimately serve one another (symmetric; deliberately tight). */
const DOMAIN_COMPAT: Record<string, readonly string[]> = {
  travel: ["maps"], maps: ["travel"], finance: ["blockchain"], blockchain: ["finance"],
};
const domainCompatible = (ed: string, id: string): boolean =>
  ed === id || (DOMAIN_COMPAT[id] ?? []).includes(ed);

/** intent action → endpoint actions that also satisfy it (permissive near-synonyms; identity ok). */
const ACTION_COMPAT: Record<string, readonly string[]> = {
  lookup: ["search"], search: ["lookup"],
};
const actionCompatible = (ea: string, ia: string): boolean =>
  ea === ia || (ACTION_COMPAT[ia] ?? []).includes(ea);

/** Per-intent scope for the facet gates. With OASIS_GATED_INTENTS set, the gates fire ONLY for those
 *  intent ids (the validated collision buckets); empty = every intent (global, the calibration
 *  default). This is how the gate ships its proven wins without the collateral it causes on intents
 *  whose facets don't cleanly separate good from decoy. */
const intentGated = (intent: CapabilityIntent): boolean =>
  GATED_INTENTS.size === 0 || GATED_INTENTS.has(intent.id);

function domainPenalty(ep: EndpointRecord, intent: CapabilityIntent): number {
  if (!DEFAULT_DOMAIN_PENALTY || !intentGated(intent) || !ep.facets?.authored) return 0;
  const ed = ep.facets?.domain, id = intent.facets?.domain;
  if (!ed || !id) return 0; // absence = pass
  return domainCompatible(ed, id) ? 0 : -DEFAULT_DOMAIN_PENALTY;
}
function actionPenalty(ep: EndpointRecord, intent: CapabilityIntent): number {
  if (!DEFAULT_ACTION_PENALTY || !intentGated(intent)) return 0;
  const ea = ep.facets?.action, ia = intent.facets?.action;
  if (!ea || !ia) return 0; // action is authored-only → presence implies a trusted label
  return actionCompatible(ea, ia) ? 0 : -DEFAULT_ACTION_PENALTY;
}

/** Entity gate: an endpoint whose produced entity contradicts what the intent produces is off-task
 *  even when action+domain agree (e.g. an `agentmail` Mailbox vs a registrable `Domain` under
 *  cloud.domains). Authored output_entity only; absence = pass. */
function entityPenalty(ep: EndpointRecord, intent: CapabilityIntent): number {
  if (!DEFAULT_ENTITY_PENALTY || !intentGated(intent) || !ep.facets?.authored) return 0;
  const produced = intent.produces?.[0]?.entity, out = ep.facets?.output_entity;
  if (!produced || !out) return 0;
  return produced === out ? 0 : -DEFAULT_ENTITY_PENALTY;
}

/** Weak INTERIM quality proxy — documented + a real input schema. Structural (harder to
 *  game than self-description), but a placeholder until popularity lands. */
function qualityScore(ep: EndpointRecord, weight: number): number {
  let q = 0;
  if (ep.guidance_available) q += 0.5;
  if ((ep.inputs?.length ?? 0) > 0) q += 0.5;
  return weight * q;
}

/**
 * On-chain demand term — log-compressed volume_usd (preferred) or transaction count.
 * Zero when usage is absent. Hard to game; never overrides task-fit (additive only).
 * Exported for unit tests.
 */
export function usageScore(ep: EndpointRecord, weight: number = DEFAULT_USAGE_WEIGHT): number {
  if (weight <= 0) return 0;
  const u = ep.usage;
  if (!u || u.active === false) return 0;
  // Stage "activity" only asserts non-zero traffic — no ranking gradient yet.
  if (u.stage === "activity") return 0;
  const vol = typeof u.volume_usd === "number" && u.volume_usd > 0 ? u.volume_usd : 0;
  const txs = typeof u.transactions === "number" && u.transactions > 0 ? u.transactions : 0;
  // Prefer USD volume; fall back to tx count as a weaker proxy (Solana free path).
  const raw = vol > 0 ? vol : txs > 0 ? txs * 0.01 : 0; // treat each bare tx as ~1¢ proxy
  if (raw <= 0) return 0;
  // log10(1+x): $0→0, $9→1, $99→2, $999→3 … caps mega-hosts without zeroing long tail.
  return weight * Math.log10(1 + raw);
}

/** Price is NOT an optimization target — only a guard against the absurd. An endpoint
 *  priced far above the candidate median is pushed down; otherwise price is ignored. */
function priceMedian(candidates: EndpointRecord[]): number | null {
  const ps = candidates
    .map((e) => e.payment?.price_usd)
    .filter((p): p is number => typeof p === "number" && p > 0)
    .sort((a, b) => a - b);
  return ps.length ? ps[Math.floor(ps.length / 2)] : null;
}
function priceOutlierGuard(ep: EndpointRecord, median: number | null, penalty: number): number {
  const p = ep.payment?.price_usd;
  if (median == null || typeof p !== "number") return 0;
  return p > 20 * median ? -penalty : 0; // "insanely expensive" → deprioritize; don't prefer cheapest
}

/**
 * Query-AWARE resolve: rank an intent's candidate endpoints by task fit — relevance
 * to the intent id (primary, per-token) + label/alias vocabulary (recall) + the
 * actual user query (disambiguation) — with the neutral quality prior as a scaled
 * tiebreaker. The id term is the workhorse: it surfaces endpoints that actually do
 * the task regardless of how oblique the query is.
 */
export function resolveEndpointsForQuery(
  intent: CapabilityIntent,
  endpoints: EndpointRecord[],
  query: string,
  max = 10,
  // Returns the query↔endpoint cosine for the conditional semantic rescue (see semanticRescue).
  // Undefined (no vectors available, e.g. oasisResolve) → the term is simply absent.
  semanticOf?: (ep: EndpointRecord) => number,
  queryWeight = DEFAULT_QUERY_WEIGHT,
  vocabWeight = DEFAULT_VOCAB_WEIGHT,
  idWeight = DEFAULT_ID_WEIGHT,
  neutralScale = DEFAULT_NEUTRAL_SCALE,
  qualityWeight = DEFAULT_QUALITY_WEIGHT,
  priceOutlierPenalty = DEFAULT_PRICE_OUTLIER_PENALTY,
  keyphraseWeight = DEFAULT_KEYPHRASE_WEIGHT,
  usageWeight = DEFAULT_USAGE_WEIGHT,
): EndpointRecord[] {
  const candidates = satisfiesRefsToEndpoints(intent.satisfies, endpoints);
  const qTokens = queryTokens(query);
  const idTokens = intentIdTokens(intent);
  const vocabTokens = intentVocabTokens(intent);
  const median = priceMedian(candidates);

  return [...candidates]
    .map((ep) => {
      const idHits = matchCount(ep, idTokens);
      return {
        ep,
        // Task fit (id/vocab/query) GATES; among comparably on-task endpoints, weak
        // structural quality + on-chain demand break ties, with an outlier guard against
        // absurd prices. Usage is log-compressed payTo volume (docs/proposals/ranking-signals.md).
        // The breadth (catch-all) penalty fires ONLY when the endpoint has ZERO id-token match —
        // i.e. a mega-host generic crowding a specialist bucket (agentutility "Domain availability"
        // in whois). A catch-all that DOES match the intent id (agentutility's crypto endpoint in
        // crypto_spot_price) keeps full score — so we demote noise without demoting the cases where
        // the multi-tool is genuinely the right answer (the net-zero failure of a blanket penalty).
        score:
          neutralScale * scoreEndpointNeutral(ep, intent) +
          idWeight * idHits +
          vocabWeight * lexicalScore(ep, vocabTokens) +
          queryWeight * lexicalScore(ep, qTokens) +
          keyphraseWeight * keyphraseOverlap(ep, qTokens) +
          // Semantic rescue lifts SPECIALISTS buried by a lexical/synonym gap — not mega-host
          // catch-alls (whose high cosine to everything would let them ride the rescue into a
          // specialist's bucket, e.g. agentutility boosted into social_data). Gate it on low
          // breadth so the rescue can't promote a catch-all.
          (semanticOf && (ep.host_breadth ?? 0) <= BREADTH_THRESHOLD ? semanticRescue(semanticOf(ep)) : 0) +
          (idHits === 0 ? breadthPenalty(ep) : 0) +
          domainPenalty(ep, intent) +
          actionPenalty(ep, intent) +
          entityPenalty(ep, intent) +
          qualityScore(ep, qualityWeight) +
          usageScore(ep, usageWeight) +
          priceOutlierGuard(ep, median, priceOutlierPenalty),
      };
    })
    .sort((a, b) => b.score - a.score)
    .slice(0, max)
    .map((x) => x.ep);
}

/**
 * Diversity for a multi-step workflow PLAN: pick the highest-ranked candidate for a step that does not
 * repeat an endpoint OR a host already claimed by an earlier step — UNLESS the endpoint matches a source
 * the user named. That exception keeps coherent same-provider source coverage ("according to yelp" → yelp
 * business-search for places AND yelp business-reviews for reviews, both from one host) while still breaking
 * up an INCIDENTAL mega-host sweep (a generic multi-tool winning three steps). Falls back to the top
 * candidate when every option collides, so a step is never dropped. Pure; call once per step in order,
 * threading the `usedIds`/`usedHosts` sets. See buildRecommendedWorkflows.
 */
export function pickDiverseStepEndpoint(
  ranked: EndpointRecord[],
  usedIds: Set<string>,
  usedHosts: Set<string>,
  sourceTokens: string[] = [],
): EndpointRecord | undefined {
  if (!ranked.length) return undefined;
  const matchesSource = (e: EndpointRecord): boolean =>
    sourceTokens.length > 0 &&
    sourceTokens.some((s) => sourceTextOf(e).includes(s));
  // 1) fresh endpoint AND (fresh provider OR it is the user's named source). A provider is the host, or
  //    the vendor for a catalog listing (see providerKeyOf); callers add providerKeyOf(e) to usedHosts.
  for (const e of ranked) if (!usedIds.has(e.id) && (!usedHosts.has(providerKeyOf(e)) || matchesSource(e))) return e;
  // 2) at minimum, never repeat the literal same endpoint
  for (const e of ranked) if (!usedIds.has(e.id)) return e;
  // 3) unavoidable collision — keep the best
  return ranked[0];
}

/**
 * Resolve ONE workflow step's intent to a live endpoint — the source-aware path for
 * mcp/buildRecommendedWorkflows. Differs from resolveEndpointsForQuery in three ways proven on a blind
 * battery (24%→96% recall, 0 false pins on no-source controls):
 *
 *   ① Candidacy is the FULL ep→intent binding (`ep.capabilities` includes the intent), NOT the capped
 *      `satisfies` list — so a platform specialist (glim.sh/reddit/search, bound but outside the curated
 *      top-N) is eligible at all.
 *   ③ The rank is LED by query↔endpoint semantics. Inside a single intent's bound pool task-fit is already
 *      uniform (every candidate does the task), so the base id/vocab terms are a flat generic bias — scaled
 *      down (WORKFLOW_BASE_SCALE) so the semantic cosine (WORKFLOW_SEMANTIC_WEIGHT) decides among siblings.
 *   ⑤ A source bonus (WORKFLOW_SOURCE_WEIGHT) lifts endpoints whose host/path matches a platform the user
 *      named ("according to reddit" → reddit endpoints). `sourceTokens` comes from source-extract.ts.
 *
 * `semanticOf` returns the query↔endpoint cosine (from the endpoint arm); null/absent → the semantic term
 * is 0 and the step degrades to base+source (dev/offline without the gemini arm). Returns endpoints best-first.
 */
export function resolveWorkflowStep(
  intent: CapabilityIntent,
  endpoints: EndpointRecord[],
  query: string,
  opts: {
    semanticOf?: (ep: EndpointRecord) => number | null;
    sourceTokens?: string[];
    baseScale?: number;
    semanticWeight?: number;
    sourceWeight?: number;
    max?: number;
  } = {},
): EndpointRecord[] {
  const {
    semanticOf,
    sourceTokens = [],
    baseScale = WORKFLOW_BASE_SCALE,
    semanticWeight = WORKFLOW_SEMANTIC_WEIGHT,
    sourceWeight = WORKFLOW_SOURCE_WEIGHT,
    max = 10,
  } = opts;
  const candidates = endpoints.filter((e) => (e.capabilities ?? []).includes(intent.id));
  const qTokens = queryTokens(query);
  const idTokens = intentIdTokens(intent);
  const vocabTokens = intentVocabTokens(intent);
  const median = priceMedian(candidates);
  const srcSet = sourceTokens.filter(Boolean);

  return [...candidates]
    .map((ep) => {
      const idHits = matchCount(ep, idTokens);
      const base =
        DEFAULT_NEUTRAL_SCALE * scoreEndpointNeutral(ep, intent) +
        DEFAULT_ID_WEIGHT * idHits +
        DEFAULT_VOCAB_WEIGHT * lexicalScore(ep, vocabTokens) +
        DEFAULT_QUERY_WEIGHT * lexicalScore(ep, qTokens) +
        (idHits === 0 ? breadthPenalty(ep) : 0) +
        qualityScore(ep, DEFAULT_QUALITY_WEIGHT) +
        priceOutlierGuard(ep, median, DEFAULT_PRICE_OUTLIER_PENALTY);
      const cos = semanticOf ? Math.max(0, semanticOf(ep) ?? 0) : 0;
      const url = sourceTextOf(ep);
      const srcBonus = srcSet.length && srcSet.some((s) => url.includes(s)) ? sourceWeight : 0;
      return { ep, score: baseScale * base + semanticWeight * cos + srcBonus };
    })
    .sort((a, b) => b.score - a.score)
    .slice(0, max)
    .map((x) => x.ep);
}
/**
 * Price as a tie-breaker among a recipe step's vetted calls: each call loses `weight` for every tenfold its
 * price is above the cheapest priced call (10x → weight, 100x → 2·weight). A free call loses nothing; a call
 * with no listed price is scored at the median listed price, so an unknown price is neither a reward nor a
 * punishment. Small next to fit, so a call that does the step clearly better still wins; among calls judged
 * about equally fit, the much cheaper one leads. Live runs (2026-12-13) found top picks costing 36x (TikTok
 * search) and 42x (salary benchmark) an equally fitting call. Returns one penalty per price.
 */
export function stepPricePenalties(prices: (number | null | undefined)[], weight: number): number[] {
  const known = prices.filter((p): p is number => typeof p === "number" && p > 0).sort((a, b) => a - b);
  if (!weight || !known.length) return prices.map(() => 0);
  const floor = known[0];
  const mid = known.length % 2 ? known[(known.length - 1) / 2] : Math.sqrt(known[known.length / 2 - 1] * known[known.length / 2]);
  const pen = (p: number) => weight * Math.log10(p / floor);
  return prices.map((p) => (typeof p !== "number" || Number.isNaN(p) ? pen(mid) : p > 0 ? pen(p) : 0));
}
