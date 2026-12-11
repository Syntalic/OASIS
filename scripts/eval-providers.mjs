// Mixed catalogs against one catalog alone, step by step through every workflow recipe.
// For each step's `do` text: the 10 nearest calls each catalog sells (Treg, Orthogonal, Monid, Alexandria),
// judged by Jev the way discover judges them (mcp/rerank.mjs). A catalog covers a step when one of its calls
// has fit >= 0.5. The mixed plan may take each step's call from any catalog. Per plan: the steps it covers,
// the recipes it can run end to end (every required step), the mean fit of its best calls, and what one
// run costs (each step's cheapest call that fits, at the cheapest listing the plan can buy it from).
// Needs AI_GATEWAY_API_KEY (Jev) and GOOGLE_API_KEY (query embeddings), and a built dist/ with workflows.json.
// Usage: node scripts/eval-providers.mjs [out.json]   (about $0.15 of Jev calls; see eval/workflows/README.md)
import { readFileSync, writeFileSync } from "node:fs";
const root = process.cwd();
const { bundle } = await import(`${root}/mcp/tools.mjs`);
const { loadEndpointArm } = await import(`${root}/dist/bind/endpoint-arm.js`);
const { embedText } = await import(`${root}/dist/embed/embedder.js`);
const { buildCallTexts, judgeCalls, rerankSpend, rerankAvailable } = await import(`${root}/mcp/rerank.mjs`);
if (!rerankAvailable()) throw new Error("needs AI_GATEWAY_API_KEY (Jev): every number here is Jev's fit");

const CATALOGS = ["treg", "orthogonal", "monid", "alexandria"];
const PLANS = ["mixed", ...CATALOGS];
const YES = 0.5; // discover's "does the task" line (rerankCfg().yes)
const PER_CATALOG = 10; // nearest calls judged per catalog per step
const POOL = 2000; // nearest listings read to find each catalog's 10

const workflows = JSON.parse(readFileSync(`${root}/dist/workflows.json`, "utf8"));
const arm = loadEndpointArm(`${root}/dist`, bundle.endpoints);
const texts = buildCallTexts(bundle.endpoints);
// call_id -> { vendor, price: catalog -> cheapest per-call USD it lists (null: usage-priced, no per-call floor) }
const calls = new Map();
for (const e of bundle.endpoints) {
  const c = e.catalog;
  if (!c) continue;
  const call = calls.get(c.call_id) ?? { vendor: c.vendor, price: {} };
  const usd = c.usd_min_call ?? null;
  const prev = call.price[c.catalog];
  call.price[c.catalog] = prev === undefined ? usd : prev == null ? usd : usd == null ? prev : Math.min(prev, usd);
  calls.set(c.call_id, call);
}
const idToCall = new Map(bundle.endpoints.filter((e) => e.catalog).map((e) => [e.id, e.catalog.call_id]));
const thin = (ep) => !((ep.responses && ep.responses.has200) || (ep.inputs && ep.inputs.length)); // discover drops these
const priceIn = (callId, plan) => {
  const p = calls.get(callId).price;
  if (plan !== "mixed") return p[plan];
  const known = Object.values(p).filter((x) => x != null);
  return known.length ? Math.min(...known) : null;
};

const steps = new Map(); // do text -> per-plan picks
async function judgeStep(task) {
  const hits = arm.topK(await embedText(task), POOL).filter((a) => a.ep.catalog && !thin(a.ep));
  const order = []; // call ids, nearest first
  for (const a of hits) if (!order.includes(a.ep.catalog.call_id)) order.push(a.ep.catalog.call_id);
  const pick = {};
  for (const cat of CATALOGS) pick[cat] = order.filter((id) => calls.get(id).price[cat] !== undefined).slice(0, PER_CATALOG);
  const union = [...new Set(CATALOGS.flatMap((c) => pick[c]))].filter((id) => texts.has(id));
  const fit = await judgeCalls(task, union.map((id) => ({ call_id: id, ...texts.get(id) })), { timeoutMs: 30000 });
  const out = {};
  for (const plan of PLANS) {
    const ids = plan === "mixed" ? union : pick[plan].filter((id) => fit.has(id));
    const judged = ids.filter((id) => fit.has(id)).map((id) => ({ id, fit: fit.get(id), usd: priceIn(id, plan) }));
    const best = judged.sort((x, y) => y.fit - x.fit)[0] ?? null;
    const fits = judged.filter((x) => x.fit >= YES);
    // cheapest call that does the step; a usage-priced call (no per-call floor) only when nothing has a price
    const cheap = [...fits].sort((x, y) => (x.usd ?? Infinity) - (y.usd ?? Infinity) || y.fit - x.fit)[0] ?? null;
    out[plan] = {
      fit: best ? +best.fit.toFixed(2) : 0,
      best: best ? `${calls.get(best.id).vendor}` : null,
      covered: !!cheap,
      call: cheap ? calls.get(cheap.id).vendor : null,
      usd: cheap?.usd ?? null,
      sellers: cheap ? Object.keys(calls.get(cheap.id).price) : [],
    };
  }
  out.judged = union.length;
  out.unanswered = union.length - fit.size;
  return out;
}

const tasks = [...new Set(workflows.flatMap((w) => w.steps.map((s) => s.do)))];
const pool = 4;
for (let i = 0; i < tasks.length; i += pool) {
  const batch = tasks.slice(i, i + pool);
  const got = await Promise.all(batch.map(judgeStep));
  batch.forEach((t, j) => steps.set(t, got[j]));
  process.stderr.write(`\r${Math.min(i + pool, tasks.length)}/${tasks.length} steps, jev $${rerankSpend().toFixed(4)}`);
}
process.stderr.write("\n");

// The plan a workflow serves today: each step's top vetted candidate (scripts/build-workflows.mjs), and which
// catalogs sell that call.
const servedCatalogs = (s) => {
  const id = s.candidates?.[0]?.id;
  const call = id && idToCall.get(id);
  return call ? Object.keys(calls.get(call).price) : [];
};

const recipes = workflows.map((w) => {
  const rows = w.steps.map((s) => ({ do: s.do, optional: !!s.optional, served: servedCatalogs(s), ...steps.get(s.do) }));
  const req = rows.filter((r) => !r.optional);
  const plan = {};
  for (const p of PLANS) {
    const cov = req.filter((r) => r[p].covered);
    plan[p] = {
      required_covered: cov.length,
      required: req.length,
      complete: cov.length === req.length,
      all_covered: rows.filter((r) => r[p].covered).length,
      mean_fit: +(rows.reduce((s, r) => s + r[p].fit, 0) / rows.length).toFixed(2),
      usd: +cov.reduce((s, r) => s + (r[p].usd ?? 0), 0).toFixed(4),
      usage_priced: cov.filter((r) => r[p].usd == null).length,
    };
  }
  // Catalogs the served plan needs: per required step, the catalogs that sell its call; count the fewest that
  // cover every step (greedy is exact enough for four).
  const need = req.map((r) => r.served).filter((s) => s.length);
  const used = [];
  let left = need;
  while (left.length) {
    const best = CATALOGS.map((c) => [c, left.filter((s) => s.includes(c)).length]).sort((a, b) => b[1] - a[1])[0];
    used.push(best[0]);
    left = left.filter((s) => !s.includes(best[0]));
  }
  return { id: w.id, steps: rows, plan, served_needs: used };
});

const allSteps = recipes.flatMap((r) => r.steps);
const req = allSteps.filter((s) => !s.optional);
const summary = {};
for (const p of PLANS) {
  summary[p] = {
    steps_covered: `${allSteps.filter((s) => s[p].covered).length}/${allSteps.length}`,
    required_covered: `${req.filter((s) => s[p].covered).length}/${req.length}`,
    recipes_complete: `${recipes.filter((r) => r.plan[p].complete).length}/${recipes.length}`,
    mean_fit: +(allSteps.reduce((s, x) => s + x[p].fit, 0) / allSteps.length).toFixed(2),
  };
}
// Price, like for like: recipes a catalog can run end to end, its cost against the mixed plan's on the same recipes.
for (const p of CATALOGS) {
  const both = recipes.filter((r) => r.plan[p].complete);
  summary[p].usd_on_its_complete_recipes = +both.reduce((s, r) => s + r.plan[p].usd, 0).toFixed(4);
  summary[p].mixed_usd_on_same = +both.reduce((s, r) => s + r.plan.mixed.usd, 0).toFixed(4);
}
summary.mixed.usd_all_complete = +recipes.filter((r) => r.plan.mixed.complete).reduce((s, r) => s + r.plan.mixed.usd, 0).toFixed(4);
const needs = recipes.map((r) => r.served_needs.length);
summary.served = {
  recipes_needing_catalogs: needs.reduce((m, n) => ((m[n] = (m[n] ?? 0) + 1), m), {}),
  steps_sold_by: Object.fromEntries(CATALOGS.map((c) => [c, req.filter((s) => s.served.includes(c)).length])),
  steps_sold_by_one_catalog_only: Object.fromEntries(CATALOGS.map((c) => [c, req.filter((s) => s.served.length === 1 && s.served[0] === c).length])),
};
summary.jev_usd = +rerankSpend().toFixed(4);
summary.unanswered = allSteps.reduce((s, x) => s + (x.unanswered ?? 0), 0);

console.log(JSON.stringify(summary, null, 1));
console.log("\nrecipe".padEnd(34) + PLANS.map((p) => p.padEnd(15)).join(""));
for (const r of recipes) {
  console.log(r.id.replace("workflow.", "").padEnd(33) + PLANS.map((p) => {
    const x = r.plan[p];
    return `${x.required_covered}/${x.required} $${x.usd.toFixed(3)}${x.complete ? "*" : " "}`.padEnd(15);
  }).join(""));
}
if (process.argv[2]) writeFileSync(process.argv[2], JSON.stringify({ summary, recipes }, null, 1) + "\n");
