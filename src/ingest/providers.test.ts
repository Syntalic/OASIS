import assert from "node:assert/strict";
import { mkdtemp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { buildProviderRecords } from "./providers.js";

const offer = (amount: string) => ({
  amount, currency: "0x20c000000000000000000000b9537d11c60e8b50", intent: "charge", method: "tempo",
  price: { mode: "fixed", currency: "USD", amount: (Number(amount) / 1e6).toFixed(6) },
  protocols: [{ x402: {} }, { mpp: { method: "tempo", intent: "charge", currency: "USDC", amount } }],
});
const op = (summary: string, pay?: object) => ({
  summary, description: `${summary}, for any category of products sold online.`,
  parameters: [{ name: "subject", in: "query", schema: { type: "string" } }],
  responses: { "200": { description: "ok", content: { "application/json": { schema: { type: "object" } } } }, ...(pay ? { "402": { description: "Payment required" } } : {}) },
  ...(pay ? { "x-payment-info": pay } : {}),
});

test("direct providers: paid operations of a published spec become `direct` listings", async () => {
  const dir = await mkdtemp(path.join(tmpdir(), "oasis-providers-"));
  const spec = {
    openapi: "3.1.0", info: { title: "Shelf data", version: "1" }, servers: [{ url: "https://api.example.com" }],
    paths: {
      "/v1/prices": { get: op("The price level and spread of a shelf of products", offer("20000")) },
      "/v1/public/brands": { get: op("List the brands in the catalog") },
    },
  };
  await writeFile(path.join(dir, "spec.json"), JSON.stringify(spec));
  await writeFile(path.join(dir, "providers.json"), JSON.stringify({ providers: [{ vendor: "example.com", title: "Example", origin: "https://api.example.com", spec: "spec.json" }] }));
  const { records, stats } = await buildProviderRecords(dir, "2026-12-13T00:00:00Z");
  assert.equal(stats.unpaid, 1, "free operations are left out");
  assert.equal(records.length, 1);
  const [r] = records;
  assert.equal(r.catalog?.catalog, "direct");
  assert.equal(r.catalog?.vendor, "example.com");
  assert.equal(r.catalog?.call_id, "example.com|GET /v1/prices");
  assert.equal(r.catalog?.call.how, "GET https://api.example.com/v1/prices?<inputs>");
  assert.deepEqual(r.catalog?.call.paid_from, ["wallet"]);
  assert.equal(r.catalog?.usd_min_call, 0.02);
  assert.equal(r.payment?.price_usd, 0.02);
  assert.ok(r.payment?.rails?.some((x) => x.protocol === "x402"));
  assert.ok(r.tags?.includes("direct"));
});

test("direct providers: no providers.json means no records", async () => {
  const dir = await mkdtemp(path.join(tmpdir(), "oasis-providers-"));
  const { records } = await buildProviderRecords(dir, "x");
  assert.equal(records.length, 0);
});
