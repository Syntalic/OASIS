#!/usr/bin/env node
// Materialize ontology/workflows/*.yaml -> dist/workflows.json: each VALID recipe plus a goal+aliases
// embedding used for query->workflow matching at serve time. Needs GOOGLE_API_KEY (gemini) like embed.
//
// Each step is also VETTED here: discover runs on the step's own `do` text, and the calls it returns become
// the step's `candidates` (with Jev's fit when AI_GATEWAY_API_KEY is set, which is what makes the vetting
// worth having: about $0.05 for every recipe). At serve time a step is resolved only from its candidates,
// chosen for the request at hand; a step with none says so instead of guessing. Run after the index, the
// endpoint index and (ideally) the health sidecar are built: discover reads them.
import { readdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parse as parseYaml } from "yaml";
import { validateWorkflow } from "../dist/ontology/validate-workflow.js";
import { embedText } from "../dist/embed/embedder.js";
import { stepPricePenalties } from "../dist/bind/select-policy.js";
import { walletCannotPay } from "../dist/ingest/catalogs.js";
import { makeHealthGate } from "../dist/bind/health-gate.js";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const SRC = path.join(ROOT, "ontology", "workflows");
const OUT = path.join(ROOT, "dist", "workflows.json");

const files = (await readdir(SRC).catch(() => [])).filter((f) => f.endsWith(".yaml") || f.endsWith(".yml"));
// A build can wait for Jev: discover's 3 s serve-time limit would store a slow step's calls unjudged.
process.env.OASIS_RERANK_TIMEOUT_MS ??= "15000";
const { handleTool, bundle } = await import("../mcp/tools.mjs");
const YES = 0.5; // the fit at which discover counts a call as doing the task (rerankCfg().yes)
const vetted = new Map(); // do text -> candidates (the same step wording recurs across recipes)
// REUSE=1: keep the Jev-judged candidates already in dist/workflows.json for every step whose `do` text is
// unchanged, and vet only new or reworded steps (vetting all of them costs about $1 of Jev calls).
if (process.env.REUSE === "1") {
  const prior = JSON.parse(await readFile(OUT, "utf8").catch(() => "[]"));
  for (const w of prior) for (const st of w.steps ?? []) {
    // A judged step keeps calls with a fit, or none at all when Jev found no call that does it; an unjudged
    // one (no gateway key) holds up to five calls without a fit and is vetted again.
    const judged = st.candidates && (st.candidates.length === 0 || st.candidates.some((c) => c.fit != null));
    if (judged) vetted.set(st.do, { candidates: st.candidates, judged: true, top: "(reused)" });
  }
  console.error(`  reusing the judged candidates of ${vetted.size} step texts from ${path.relative(ROOT, OUT)}`);
}
// Candidates are stored best first: Jev's fit, less the same small price term the server uses to rank a step
// (stepPricePenalties), so that among calls about equally fit the cheaper leads. The server re-ranks per request.
const PRICE_WEIGHT = Number(process.env.OASIS_WF_PRICE_WEIGHT ?? 0.01);
const byId = new Map(bundle.endpoints.map((e) => [e.id, e]));
// The health sidecar's wallet_refused_ids (live calls that refused a wallet), when built; fail-soft without it.
const health = makeHealthGate(JSON.parse(await readFile(path.join(ROOT, "dist", "endpoint-health.json"), "utf8").catch(() => "null")), { disabled: process.env.OASIS_HEALTH_GATE === "0" });
function orderCandidates(cands) {
  const price = (e) => e?.catalog?.usd_min_call ?? e?.payment?.price_usd;
  const pen = stepPricePenalties(cands.map((c) => price(byId.get(c.id))), PRICE_WEIGHT);
  // As at serve time: a call a wallet cannot pay over x402 goes after every call it can.
  const refused = (c) => { const e = byId.get(c.id); return walletCannotPay(e?.catalog?.catalog, e?.catalog?.listing_id, price(e)) || health.walletRefused({ id: c.id }) ? 1 : 0; };
  return cands.map((c, i) => ({ c, s: (c.fit ?? 0) - pen[i], r: refused(c), i })).sort((a, b) => a.r - b.r || b.s - a.s || a.i - b.i).map((x) => x.c);
}
async function vetStep(task) {
  if (vetted.has(task)) return vetted.get(task);
  const r = await handleTool("oasis_discover", { query: task, limit: 10 });
  const res = r?.content?.[0]?.text ? JSON.parse(r.content[0].text) : r;
  const eps = res?.endpoints ?? [];
  const judged = eps.some((e) => e.fit != null);
  // Judged: keep the calls Jev says do the step; none when it found none. Unjudged (no gateway key): the
  // nearest five by description, without a fit.
  const candidates = judged
    ? (res.note ? [] : eps.filter((e) => (e.fit ?? 0) >= YES).map((e) => ({ id: e.endpoint_id, fit: e.fit })))
    : eps.slice(0, 5).map((e) => ({ id: e.endpoint_id }));
  const top = eps[0];
  vetted.set(task, { candidates, judged, top: top ? `${top.vendor ?? top.url}${top.fit != null ? ` ${top.fit}` : ""}` : "-" });
  return vetted.get(task);
}
const out = [];
let skipped = 0;
for (const f of files) {
  const src = parseYaml(await readFile(path.join(SRC, f), "utf8"));
  const v = await validateWorkflow(src);
  if (!v.valid) { console.error(`  skip ${f}: ${v.errors.join("; ")}`); skipped++; continue; }
  const vector = await embedText([src.goal, ...(src.aliases ?? [])].join(" \n "));
  const steps = [];
  for (const st of src.steps) {
    const v = await vetStep(st.do);
    steps.push({ ...st, candidates: orderCandidates(v.candidates) });
    console.error(`      ${v.candidates.length ? String(v.candidates.length).padStart(2) : " !"} ${st.do.slice(0, 70).padEnd(70)} ${v.top}`);
  }
  out.push({ id: src.id, goal: src.goal, shape: src.shape, aliases: src.aliases ?? [], steps, produces: src.produces, vector, ...(Array.isArray(src.requires) && src.requires.length ? { requires: src.requires } : {}) });
  console.error(`  + ${src.id} (${src.steps.length} steps, dim ${vector.length})`);
}
await writeFile(OUT, JSON.stringify(out));
const bare = out.flatMap((w) => w.steps.filter((st) => !st.candidates.length).map((st) => `${w.id}: ${st.do}`));
console.error(`workflows: ${out.length} materialized${skipped ? `, ${skipped} skipped (invalid)` : ""} -> dist/workflows.json`);
if (bare.length) console.error(`  ${bare.length} step(s) with no call that does them (served with a note):\n    ${bare.join("\n    ")}`);
if (![...vetted.values()].some((v) => v.judged)) console.error("  steps vetted by description only (set AI_GATEWAY_API_KEY to have Jev judge them)");
