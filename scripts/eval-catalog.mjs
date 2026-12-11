#!/usr/bin/env node
// The catalog answer key: which vendor calls in the four-catalog index do each eval task, as Jev judged
// them, and a scorer for oasis_discover against it. See eval/catalog/README.md.
//
//   node scripts/eval-catalog.mjs queries --showcase <file>  writes eval/catalog/queries.json (run once)
//   node scripts/eval-catalog.mjs pools [--match <id part>]  writes dist/eval-catalog/pairs.jsonl for label.py
//   node scripts/eval-catalog.mjs run [--split dev|test|all] [--limit 6] [--save <file>] [--compare <file>] [--show]
//   node scripts/eval-catalog.mjs sweep --grid <file> [--split dev] [--limit 6] [--save-dir <dir>]   one row per setting
//
// pools and run embed each query (GOOGLE_API_KEY), as oasis_discover does. run also writes the results it
// could not score to dist/eval-catalog/unjudged.jsonl, in the pairs format, so label.py can judge them.
import { readFileSync, writeFileSync, mkdirSync, existsSync, readdirSync } from "node:fs";
import { createHash } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const DIST = path.join(ROOT, "dist");
const KEY_DIR = path.join(ROOT, "eval", "catalog");
const OUT_DIR = path.join(DIST, "eval-catalog");
const QUERIES = path.join(KEY_DIR, "queries.json");
const LABELS = path.join(KEY_DIR, "labels.jsonl");

// Jev's does_task at or above YES: the call does the task; under NO it does not; between, unsure. 0.5 agreed
// best with a blind hand check (59 of 68 firm calls; eval/catalog/spot-check.md), better than the docs' 0.7.
const YES = 0.5;
const NO = 0.3;

const args = process.argv.slice(2);
const cmd = args[0];
const opt = (name, dflt) => {
  const i = args.indexOf(`--${name}`);
  return i < 0 ? dflt : args[i + 1];
};
const flag = (name) => args.includes(`--${name}`);
const norm = (q) => q.toLowerCase().replace(/\s+/g, " ").trim();
const hash = (s) => createHash("sha1").update(s).digest("hex");
const readJson = (f) => JSON.parse(readFileSync(f, "utf8"));
const readJsonl = (f) => (existsSync(f) ? readFileSync(f, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l)) : []);

// ------------------------------------------------------------------ queries

function buildQueries() {
  const showcaseFile = opt("showcase");
  if (!showcaseFile) throw new Error("queries needs --showcase <file> (the 42 asks of the results page)");
  const ids = new Set(
    readdirSync(path.join(ROOT, "ontology", "intents"))
      .filter((f) => f.endsWith(".yaml"))
      .map((f) => readFileSync(path.join(ROOT, "ontology", "intents", f), "utf8").match(/^id:\s*(\S+)/m)[1]),
  );
  const remap = readJson(path.join(ROOT, "eval", "intent-remap.json"));
  // An old intent's place in the 104-intent list: itself, its remap, or none (OUT_OF_SCOPE).
  const toNew = (i) => (ids.has(i) ? [i] : [remap[i]].flat().filter((x) => x && x !== "OUT_OF_SCOPE"));
  const out = [];
  const seen = new Set();
  const add = (q) => {
    const k = norm(q.query);
    if (seen.has(k)) return;
    seen.add(k);
    // The results page's asks tune the fixes (dev); the rest split by a hash of their id.
    const split = q.source === "showcase" ? "dev" : parseInt(hash(q.id).slice(0, 8), 16) % 2 ? "test" : "dev";
    out.push({ ...q, split });
  };
  readJson(showcaseFile).forEach((q, i) =>
    add({ id: `show-${String(i + 1).padStart(2, "0")}`, query: q.query, source: "showcase", group: q.group, expect_intents: [] }),
  );
  // eval/queries.json: up to 3 per old intent it expects (the file lists them in order). Of the intents the
  // rebuilt list dropped, only these asks read as a task (the rest are product names such as "Alibaba Cloud
  // Goods Tech" or crawl text); they show what discover returns when no category fits.
  const KEEP_RETIRED = new Set([
    "use for creating and shipping custom shirts or mugs",
    "use for resize image",
    "object and face detection",
    "create a sandbox for code execution",
    "generate lyrics",
    "tip or hire an x user with usdc",
    "write and send an agent-penned postcard",
    "create postgres or redis addon",
  ]);
  const perOld = new Map();
  for (const q of readJson(path.join(ROOT, "eval", "queries.json"))) {
    const mapped = toNew(q.expect_intent);
    if (!mapped.length && !KEEP_RETIRED.has(norm(q.query))) continue;
    const n = perOld.get(q.expect_intent) ?? 0;
    if (n >= (mapped.length ? 3 : 1)) continue;
    perOld.set(q.expect_intent, n + 1);
    add({ id: q.id, query: q.query, source: "queries", expect_intents: mapped, old_intent: q.expect_intent });
  }
  for (const f of ["messy-queries", "heldout-queries", "multi-label-queries"]) {
    for (const q of readJson(path.join(ROOT, "eval", `${f}.json`))) {
      const old = q.expect_intents ?? [q.expect_intent];
      add({ id: q.id, query: q.query, source: f, expect_intents: [...new Set(old.flatMap(toNew))] });
    }
  }
  mkdirSync(KEY_DIR, { recursive: true });
  writeFileSync(QUERIES, JSON.stringify(out, null, 1) + "\n");
  const by = (k) => out.reduce((m, q) => ((m[q[k]] = (m[q[k]] ?? 0) + 1), m), {});
  console.log(`${out.length} queries`, by("source"), by("split"));
}

// ------------------------------------------------------------------ shared: the index, discover, call text

async function loadRuntime() {
  const tools = await import(path.join(ROOT, "mcp", "tools.mjs"));
  const { loadEndpointArm, endpointKey } = await import(path.join(DIST, "bind", "endpoint-arm.js"));
  const { embedText } = await import(path.join(DIST, "embed", "embedder.js"));
  const { searchHybridWithFallback } = await import(path.join(DIST, "search", "search-hybrid.js"));
  const { defaultLanceDir } = await import(path.join(DIST, "embed", "lance-index.js"));
  const bundle = tools.bundle;
  // One text per vendor call, exactly as discover's reranker reads it (mcp/rerank.mjs).
  const { buildCallTexts, rerankSpend } = await import(path.join(path.dirname(DIST), "mcp", "rerank.mjs"));
  const calls = buildCallTexts(bundle.endpoints);
  const discover = async (query, limit) => {
    const r = await tools.handleTool("oasis_discover", { query, limit });
    return typeof r === "string" ? JSON.parse(r) : r?.content?.[0]?.text ? JSON.parse(r.content[0].text) : r;
  };
  return { tools, bundle, calls, rerankSpend, discover, embedText, endpointKey, searchHybridWithFallback, lanceDir: defaultLanceDir(DIST), arm: loadEndpointArm(DIST, bundle.endpoints) };
}

const pair = (q, callId, calls) => {
  const c = calls.get(callId);
  return c ? { qid: q.id, query: q.query, call_id: callId, vendor: c.vendor, text: c.text } : null;
};

// ------------------------------------------------------------------ pools

// Each query's candidates, from every way discover could reach a call, so the key judges more than
// today's top results: the vector arm's 40 nearest calls, discover's own 12, the hybrid search's
// endpoint hits, and the 10 nearest calls bound to the categories the old eval expected.
async function buildPools() {
  const rt = await loadRuntime();
  const match = opt("match");
  const queries = readJson(QUERIES).filter((q) => !match || q.id.includes(match));
  const recordById = new Map(rt.bundle.endpoints.map((e) => [e.id, e]));
  mkdirSync(OUT_DIR, { recursive: true });
  const lines = [];
  let i = 0;
  for (const q of queries) {
    const qv = await rt.embedText(q.query);
    const ids = new Set();
    const addCall = (id, cap) => {
      if (id && ids.size < cap) ids.add(id);
    };
    for (const h of rt.arm.topK(qv, 200)) {
      if (ids.size >= 40) break;
      addCall(h.ep.catalog?.call_id, 40);
    }
    const d = await rt.discover(q.query, 12);
    for (const e of d.endpoints ?? []) addCall(e.call_id, 200);
    for (const h of await rt.searchHybridWithFallback(q.query, rt.bundle, rt.lanceDir, 20)) {
      if (h.kind === "endpoint") addCall(recordById.get(h.endpoint_id)?.catalog?.call_id, 200);
    }
    if (q.expect_intents.length) {
      const bound = rt.bundle.endpoints
        .filter((e) => e.catalog && (e.capabilities ?? []).some((c) => q.expect_intents.includes(c)))
        .map((e) => ({ id: e.catalog.call_id, s: rt.arm.cosineToEndpoint(qv, rt.endpointKey(e)) ?? -1 }))
        .sort((a, b) => b.s - a.s);
      const before = ids.size;
      for (const b of bound) {
        if (ids.size >= before + 10) break;
        ids.add(b.id);
      }
    }
    for (const id of ids) {
      const p = pair(q, id, rt.calls);
      if (p) lines.push(p);
    }
    if (++i % 25 === 0) process.stderr.write(`  ${i}/${queries.length} queries\n`);
  }
  const f = path.join(OUT_DIR, "pairs.jsonl");
  writeFileSync(f, lines.map((l) => JSON.stringify(l)).join("\n") + "\n");
  console.log(`${lines.length} pairs for ${queries.length} queries -> ${path.relative(ROOT, f)}`);
}

// ------------------------------------------------------------------ run and score

function loadLabels() {
  const m = new Map();
  for (const l of readJsonl(LABELS)) if (l.does_task != null) m.set(`${norm(l.query)}\t${l.call_id}`, l);
  return m;
}

const grade = (l) => (!l ? null : l.does_task >= YES ? 1 : l.does_task >= NO ? 0.5 : 0);

function scoreQuery(q, ids, labels, poolSize) {
  const g = ids.map((id) => grade(labels.get(`${norm(q.query)}\t${id}`)));
  // Every judged call for this query, best first: the ideal list nDCG compares with.
  const judged = [...labels.values()].filter((l) => norm(l.query) === norm(q.query)).map(grade).sort((a, b) => b - a);
  const relevant = judged.filter((x) => x === 1).length;
  const k = poolSize;
  const dcg = (xs) => xs.slice(0, k).reduce((s, x, i) => s + (x ?? 0) / Math.log2(i + 2), 0);
  const firstHit = g.findIndex((x) => x === 1);
  return {
    id: q.id,
    query: q.query,
    split: q.split,
    relevant,
    shown: ids.length,
    p1: g[0] === 1 ? 1 : 0,
    hit3: g.slice(0, 3).includes(1) ? 1 : 0,
    rr: firstHit < 0 ? 0 : 1 / (firstHit + 1),
    ndcg: relevant ? dcg(g) / (dcg(judged) || 1) : null,
    good: g.filter((x) => x === 1).length,
    unsure: g.filter((x) => x === 0.5).length,
    junk: g.filter((x) => x === 0).length,
    unjudged: g.filter((x) => x === null).length,
    ids,
    grades: g,
  };
}

function summarize(rows) {
  const ans = rows.filter((r) => r.relevant > 0);
  const none = rows.filter((r) => r.relevant === 0);
  const mean = (xs, f) => (xs.length ? xs.reduce((s, x) => s + f(x), 0) / xs.length : 0);
  const shown = rows.reduce((s, r) => s + r.shown, 0);
  return {
    queries: rows.length,
    answerable: ans.length,
    "P@1": +mean(ans, (r) => r.p1).toFixed(3),
    "Hit@3": +mean(ans, (r) => r.hit3).toFixed(3),
    MRR: +mean(ans, (r) => r.rr).toFixed(3),
    nDCG: +mean(ans, (r) => r.ndcg).toFixed(3),
    // Of everything shown: how much does the task, and how much is padding that does not.
    good_share: +(rows.reduce((s, r) => s + r.good, 0) / (shown || 1)).toFixed(3),
    junk_share: +(rows.reduce((s, r) => s + r.junk, 0) / (shown || 1)).toFixed(3),
    // Queries no judged call does: everything shown there is padding.
    no_answer_queries: none.length,
    shown_when_no_answer: +mean(none, (r) => r.shown).toFixed(2),
    // discover's "nothing clearly does this" note: on tasks no judged call does, and (wrongly) on the rest.
    flagged_no_answer: none.filter((r) => r.none_fits).length,
    flagged_answerable: ans.filter((r) => r.none_fits).length,
    ms_p50: [...rows].map((r) => r.ms).sort((a, b) => a - b)[Math.floor(rows.length / 2)] ?? 0,
    unjudged: rows.reduce((s, r) => s + r.unjudged, 0),
  };
}

async function evaluate(rt, queries, limit, labels) {
  const rows = [];
  const unjudged = [];
  for (const q of queries) {
    const t0 = performance.now();
    const d = await rt.discover(q.query, limit);
    const ms = performance.now() - t0;
    const ids = (d.endpoints ?? []).map((e) => e.call_id).filter(Boolean);
    const r = scoreQuery(q, ids, labels, limit);
    r.ms = Math.round(ms);
    r.none_fits = !!d.note; // discover said no listed API clearly does the task
    rows.push(r);
    ids.forEach((id, i) => {
      if (r.grades[i] === null) {
        const p = pair(q, id, rt.calls);
        if (p) unjudged.push(p);
      }
    });
  }
  return { rows, unjudged };
}

const splitOf = (split) => readJson(QUERIES).filter((q) => split === "all" || q.split === split);

async function run() {
  const rt = await loadRuntime();
  const split = opt("split", "all");
  const limit = Number(opt("limit", "6"));
  const { rows, unjudged } = await evaluate(rt, splitOf(split), limit, loadLabels());
  mkdirSync(OUT_DIR, { recursive: true });
  writeFileSync(path.join(OUT_DIR, "unjudged.jsonl"), unjudged.map((l) => JSON.stringify(l)).join("\n") + (unjudged.length ? "\n" : ""));
  const sum = { all: summarize(rows), dev: summarize(rows.filter((r) => r.split === "dev")), test: summarize(rows.filter((r) => r.split === "test")) };
  if (split !== "all") delete sum[split === "dev" ? "test" : "dev"];
  console.table(sum);
  if (rt.rerankSpend()) console.log(`rerank spend $${rt.rerankSpend().toFixed(4)}`);
  if (unjudged.length) console.log(`${unjudged.length} results not yet judged -> dist/eval-catalog/unjudged.jsonl (label them with eval/catalog/label.py)`);
  const save = opt("save");
  if (save) writeFileSync(save, JSON.stringify({ limit, env: envFlags(), summary: sum, rows }, null, 1));
  const cmp = opt("compare");
  if (cmp) compare(readJson(cmp), rows, sum);
  if (flag("show")) for (const r of rows) console.log(`${r.p1 ? "✓" : "✗"} ${r.query}  [${r.grades.map((g) => (g === null ? "?" : g)).join(" ")}]`);
}

// Try several ranking settings in one process (discover reads them per call; query embeddings are cached
// in-process), one table row each. --grid is a JSON file: [{"name": "...", "env": {"OASIS_ARM_FLOOR": "0.05"}}, ...].
// Every unjudged result across the grid goes to dist/eval-catalog/unjudged.jsonl.
async function sweep() {
  const rt = await loadRuntime();
  const split = opt("split", "dev");
  const limit = Number(opt("limit", "6"));
  const grid = readJson(opt("grid"));
  const queries = splitOf(split);
  const labels = loadLabels();
  const table = {};
  const unjudged = new Map();
  const base = { ...process.env };
  for (const g of grid) {
    for (const k of Object.keys(process.env)) if (k.startsWith("OASIS_") && !(k in base)) delete process.env[k];
    Object.assign(process.env, g.env);
    const { rows, unjudged: u } = await evaluate(rt, queries, limit, labels);
    for (const p of u) unjudged.set(`${p.qid}\t${p.call_id}`, p);
    table[g.name] = summarize(rows);
    const dir = opt("save-dir");
    if (dir) {
      mkdirSync(dir, { recursive: true });
      writeFileSync(path.join(dir, `${g.name.replace(/[^a-z0-9.]+/gi, "_")}.json`), JSON.stringify({ limit, env: g.env, summary: { [split]: table[g.name] }, rows }, null, 1));
    }
    for (const k of Object.keys(g.env)) if (k in base) process.env[k] = base[k]; else delete process.env[k];
    process.stderr.write(`  ${g.name} done\n`);
  }
  console.table(table);
  if (rt.rerankSpend()) console.log(`rerank spend $${rt.rerankSpend().toFixed(4)}`);
  mkdirSync(OUT_DIR, { recursive: true });
  writeFileSync(path.join(OUT_DIR, "unjudged.jsonl"), [...unjudged.values()].map((l) => JSON.stringify(l)).join("\n") + (unjudged.size ? "\n" : ""));
  if (unjudged.size) console.log(`${unjudged.size} results across the grid not yet judged -> dist/eval-catalog/unjudged.jsonl`);
}

const envFlags = () => Object.fromEntries(Object.entries(process.env).filter(([k]) => k.startsWith("OASIS_")));

function compare(base, rows, sum) {
  const prev = new Map(base.rows.map((r) => [r.id, r]));
  console.log("\nChange against", base.env, "->", envFlags());
  for (const k of Object.keys(sum)) {
    const b = base.summary[k];
    if (!b) continue;
    const delta = Object.fromEntries(Object.entries(sum[k]).filter(([, v]) => typeof v === "number").map(([m, v]) => [m, +(v - (b[m] ?? 0)).toFixed(3)]));
    console.log(k, delta);
  }
  for (const r of rows) {
    const p = prev.get(r.id);
    if (!p) continue;
    if (p.p1 !== r.p1 || p.hit3 !== r.hit3 || p.junk !== r.junk) {
      console.log(`${r.p1 > p.p1 ? "+" : r.p1 < p.p1 ? "-" : "~"} ${r.query}  P@1 ${p.p1}->${r.p1}  hit3 ${p.hit3}->${r.hit3}  junk ${p.junk}->${r.junk}`);
    }
  }
}

if (cmd === "queries") buildQueries();
else if (cmd === "pools") await buildPools();
else if (cmd === "run") await run();
else if (cmd === "sweep") await sweep();
else {
  console.error("usage: eval-catalog.mjs queries --showcase <file> | pools [--match <id part>] | run [--split dev|test|all] [--limit 6] [--save f] [--compare f] [--show]");
  process.exit(1);
}
process.exit(0);
