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

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const SRC = path.join(ROOT, "ontology", "workflows");
const OUT = path.join(ROOT, "dist", "workflows.json");

const files = (await readdir(SRC).catch(() => [])).filter((f) => f.endsWith(".yaml") || f.endsWith(".yml"));
const { handleTool } = await import("../mcp/tools.mjs");
const YES = 0.5; // the fit at which discover counts a call as doing the task (rerankCfg().yes)
const vetted = new Map(); // do text -> candidates (the same step wording recurs across recipes)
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
    steps.push({ ...st, candidates: v.candidates });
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
