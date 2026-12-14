// Score recipe matching (recommended_workflows) on a blind battery: which recipe, if any, each query gets.
// The battery (eval/workflows/blind-battery.json) was written by an agent shown only each recipe's goal, never its
// aliases or steps: positives, single-step asks, near-miss pairs and unrelated asks. See eval/workflows/README.md.
// Usage: node scripts/eval-workflows.mjs [battery.json] [out.json]   (OASIS_RERANK=0 scores the cosine gate)
import { readFileSync, writeFileSync } from "node:fs";
const root = process.cwd();
const { matchWorkflow } = await import(`${root}/mcp/tools.mjs`);
const { embedText } = await import(`${root}/dist/embed/embedder.js`);
const { rerankSpend } = await import(`${root}/mcp/rerank.mjs`);
const known = new Set(JSON.parse(readFileSync(`${root}/dist/workflows.json`, "utf8")).map((w) => w.id));
const items = JSON.parse(readFileSync(process.argv[2] ?? `${root}/eval/workflows/blind-battery.json`, "utf8"));
const rows = [];
const pool = 8;
for (let i = 0; i < items.length; i += pool) {
  rows.push(...await Promise.all(items.slice(i, i + pool).map(async (it) => {
    const m = await matchWorkflow(await embedText(it.query), it.query);
    return { ...it, got: m?.w.id ?? null, score: m ? +m.score.toFixed(3) : null, fit: m?.fit != null ? +m.fit.toFixed(2) : null };
  })));
}
const scope = rows.filter((r) => r.expect == null || known.has(r.expect)); // a recipe this build has
const by = {};
for (const r of scope) {
  const k = r.kind; by[k] ??= { n: 0, right: 0, wrong_recipe: 0, missed: 0, false_fire: 0 };
  const b = by[k]; b.n++;
  if (r.got === r.expect) b.right++;
  else if (r.expect == null) b.false_fire++;
  else if (r.got == null) b.missed++;
  else b.wrong_recipe++;
}
console.log(JSON.stringify(by, null, 0).replace(/\},/g, "},\n"));
const pos = scope.filter((r) => r.expect), neg = scope.filter((r) => !r.expect);
const fired = scope.filter((r) => r.got);
console.log(`recipes in build ${known.size} | positives right ${pos.filter((r) => r.got === r.expect).length}/${pos.length} | negatives silent ${neg.filter((r) => !r.got).length}/${neg.length} | precision of fired ${fired.filter((r) => r.got === r.expect).length}/${fired.length} | jev $${rerankSpend().toFixed(4)}`);
if (process.argv[3]) writeFileSync(process.argv[3], JSON.stringify(rows, null, 1));
