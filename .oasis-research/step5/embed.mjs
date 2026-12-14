// Embed step5/listing_text.json with the local all-MiniLM-L6-v2 model, the same keyless
// model and settings OASIS uses as its fallback (src/embed/embedder.ts: mean pooling,
// normalized). No network: the model must already be in the transformers cache.
//
//   TRANSFORMERS_DIR=<repo>/node_modules/@xenova/transformers node embed.mjs <out.bin>
//
// Writes <out.bin> (float32, 384 per text, in the sorted key order of listing_text.json)
// and <out.bin>.keys.json. The vectors are rebuildable and stay out of git.
import fs from "node:fs";
import path from "node:path";
import url from "node:url";

const here = path.dirname(url.fileURLToPath(import.meta.url));
const dir = process.env.TRANSFORMERS_DIR ?? path.join(here, "../../node_modules/@xenova/transformers");
const out = process.argv[2];
if (!out) throw new Error("usage: node embed.mjs <out.bin>");

const tf = await import(url.pathToFileURL(path.join(dir, "src/transformers.js")).href);
tf.env.allowRemoteModels = false;
const extractor = await tf.pipeline("feature-extraction", "Xenova/all-MiniLM-L6-v2");

const texts = JSON.parse(fs.readFileSync(path.join(here, "listing_text.json"), "utf8"));
const keys = Object.keys(texts).sort();
const buf = new Float32Array(keys.length * 384);
const B = 64;
for (let i = 0; i < keys.length; i += B) {
  const batch = keys.slice(i, i + B).map((k) => texts[k] || k);
  const res = await extractor(batch, { pooling: "mean", normalize: true });
  buf.set(res.data, i * 384);
  if ((i / B) % 40 === 0) console.error(`${i}/${keys.length}`);
}
fs.writeFileSync(out, Buffer.from(buf.buffer));
fs.writeFileSync(out + ".keys.json", JSON.stringify(keys));
console.error(`wrote ${keys.length} vectors to ${out}`);
