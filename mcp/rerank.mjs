// Rerank discover's nearest calls with Jev (TypeSafe's System One model) through the Vercel AI Gateway.
// One Noul per (task, call), as in TypeSafe's reranking cookbook: the probability that the call does the
// task. The question is the catalog answer key's own (mcp/jev-does-task.json, also read by
// eval/catalog/label.py), and the call's text is built the same way, so discover's order is the key's.
// Needs AI_GATEWAY_API_KEY; without it, or when the gateway fails, discover keeps the vector order.
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";

const GATEWAY = "https://ai-gateway.vercel.sh/v4/ai/evaluation-model";
const QUESTION = JSON.parse(readFileSync(new URL("./jev-does-task.json", import.meta.url), "utf8"));
const RECIPE_QUESTION = JSON.parse(readFileSync(new URL("./jev-fits-recipe.json", import.meta.url), "utf8"));
const CACHE_MAX = 20000;
const MAX_TASK_CHARS = 500; // a longer query is not reranked: every character is paid for once per call
const cache = new Map(); // sha1(task) + call_id (or recipe id) -> probability; the hash keeps each entry small
let spent = 0;
// Spend cap per clock hour (OASIS_RERANK_MAX_USD_HOUR, default $1, about 1,600 queries): past it, discover
// keeps the vector order until the hour turns, so a flood of queries cannot run up the gateway bill.
// Each request is charged an estimate when it is sent (more than a call has cost so far) and settled to the
// reported cost when one arrives, so concurrent queries and failed or aborted calls count against the cap.
const EST_USD = 0.00006;
const MAX_IN_FLIGHT = 200; // gateway requests open at once, across all queries
const PAUSE_MS = 60e3; // after three batches in a row with no answer, skip the rerank for a minute
let hour = -1, hourSpent = 0, inFlight = 0, failedBatches = 0, pausedUntil = 0;
const hourBudget = () => Number(process.env.OASIS_RERANK_MAX_USD_HOUR ?? "1");
const thisHour = () => Math.floor(Date.now() / 3600e3);
const rollHour = () => { if (thisHour() !== hour) { hour = thisHour(); hourSpent = 0; } };

export function rerankAvailable(task) {
  if (!process.env.AI_GATEWAY_API_KEY || process.env.OASIS_RERANK === "0") return false;
  if (task != null && String(task).length > MAX_TASK_CHARS) return false;
  if (Date.now() < pausedUntil) return false;
  rollHour();
  return hourSpent < hourBudget();
}
export const rerankSpend = () => spent;
const cacheKey = (task, callId) => createHash("sha1").update(task).digest("hex") + "\t" + callId;

// What the reranker (and the answer key) reads for one listing: its longest description, as the catalog
// lists it. A call sold by several catalogs is read through its longest listing.
export function listingText(ep) {
  const t = [ep.summary, ep.description].filter(Boolean).sort((a, b) => b.length - a.length)[0] ?? "";
  return t.replace(/\s+/g, " ").trim().slice(0, 600);
}

// call_id -> { vendor, text } over the whole index, built once.
export function buildCallTexts(endpoints) {
  const calls = new Map();
  for (const ep of endpoints) {
    const c = ep.catalog;
    if (!c) continue;
    const text = listingText(ep);
    const prev = calls.get(c.call_id);
    if (!prev || text.length > prev.text.length) calls.set(c.call_id, { vendor: c.vendor, text });
  }
  return calls;
}

async function ask(state, question, signal) {
  const res = await fetch(GATEWAY, {
    method: "POST",
    signal,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${process.env.AI_GATEWAY_API_KEY}`,
      "ai-gateway-protocol-version": "0.0.1",
      "ai-evaluation-model-specification-version": "4",
      "ai-model-id": process.env.OASIS_RERANK_MODEL ?? "typesafe-ai/jev-1.14.0",
    },
    body: JSON.stringify({ state, questions: { q: question } }),
  });
  if (!res.ok) throw new Error(`gateway HTTP ${res.status}`);
  const j = await res.json();
  const cost = Number(j?.providerMetadata?.gateway?.cost);
  if (Number.isFinite(cost) && cost > 0) { spent += cost; hourSpent += cost - EST_USD; } // settle the estimate
  else spent += EST_USD;
  const p = j?.answers?.q?.probability;
  if (typeof p !== "number") throw new Error("gateway answer has no probability");
  return p;
}

// call_id -> probability that the call does `task`, for each call answered within timeoutMs. Calls the gateway
// failed on are left out; the caller decides what an unjudged call means.
export function judgeCalls(task, calls, { timeoutMs = 3000 } = {}) {
  return judgeBatch(task, calls.map((c) => ({
    id: c.call_id,
    state: { task, api_call: { vendor: c.vendor, listing: c.text } },
  })), QUESTION, timeoutMs);
}

// recipe id -> probability that `request` asks for what the recipe delivers (its whole goal, not one step).
// A recipe is { id, goal, steps: [what each step does] }. Same budget, cache and failure rules as judgeCalls.
export function judgeRecipes(request, recipes, { timeoutMs = 3000 } = {}) {
  return judgeBatch(request, recipes.map((r) => ({
    id: `recipe:${r.id}`,
    out: r.id,
    state: { request, recipe: { goal: r.goal, steps: r.steps } },
  })), RECIPE_QUESTION, timeoutMs);
}

async function judgeBatch(task, items, question, timeoutMs) {
  const out = new Map();
  const todo = [];
  for (const c of items) {
    const k = cacheKey(task, c.id);
    if (cache.has(k)) out.set(c.out ?? c.id, cache.get(k));
    else todo.push(c);
  }
  if (!todo.length) return out;
  rollHour();
  // Reserve before sending: refuse (the caller keeps the vector order) when the batch would pass the cap.
  if (hourSpent + todo.length * EST_USD > hourBudget() || inFlight + todo.length > MAX_IN_FLIGHT) return out;
  hourSpent += todo.length * EST_USD;
  inFlight += todo.length;
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  let answers;
  try {
    answers = await Promise.allSettled(todo.map((c) => ask(c.state, question, ctl.signal)));
  } finally {
    clearTimeout(timer);
    inFlight -= todo.length;
  }
  if (answers.every((a) => a.status !== "fulfilled")) {
    if (++failedBatches >= 3) { pausedUntil = Date.now() + PAUSE_MS; failedBatches = 0; }
  } else failedBatches = 0;
  answers.forEach((a, i) => {
    if (a.status !== "fulfilled") return;
    const k = cacheKey(task, todo[i].id);
    cache.set(k, a.value);
    if (cache.size > CACHE_MAX) cache.delete(cache.keys().next().value);
    out.set(todo[i].out ?? todo[i].id, a.value);
  });
  return out;
}
