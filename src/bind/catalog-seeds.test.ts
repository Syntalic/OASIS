import assert from "node:assert/strict";
import { test } from "node:test";
import type { CatalogListing, EndpointRecord } from "../core/types.js";
import { applyCatalogSeeds } from "./catalog-seeds.js";

const listing = (seed?: CatalogListing["intent_seed"]): CatalogListing => ({
  catalog: "treg", listing_id: "x", vendor: "v", call_id: "v|GET /x", catalogs: ["treg"],
  call: { via: "http", how: "GET https://treg.to/call/x", address: { tool: "x" }, paid_from: ["account"] },
  ...(seed ? { intent_seed: seed } : {}),
});
const ep = (capabilities: string[], catalog?: CatalogListing): EndpointRecord => ({
  id: "a".repeat(64), origin: "https://treg.to", method: "GET", path: "/call/x", summary: "x",
  payment: { paid: true, rails: [] }, search_text: "x", built_at: "2026-12-11T00:00:00.000Z",
  capabilities, ...(catalog ? { catalog } : {}),
});
const known = new Set(["web.search", "social.ad_library"]);

test("catalog seeds: a job seed replaces the binder's guess", () => {
  const e = ep(["web.search"], listing({ intents: ["social.ad_library"], from: "job" }));
  assert.deepEqual(applyCatalogSeeds([e], known), { seeded: 1, cleared: 0, unknown: 0 });
  assert.deepEqual(e.capabilities, ["social.ad_library"]);
});

test("catalog seeds: a reviewed job that fits nothing clears the guess", () => {
  const e = ep(["web.search"], listing({ intents: [], from: "job", note: "account admin" }));
  assert.equal(applyCatalogSeeds([e], known).cleared, 1);
  assert.deepEqual(e.capabilities, []);
});

test("catalog seeds: no seed, crawl records and unknown ids leave the binder's result", () => {
  const none = ep(["web.search"], listing());
  const crawl = ep(["web.search"]);
  const stale = ep(["web.search"], listing({ intents: ["agent.marketplace"], from: "jev" }));
  assert.deepEqual(applyCatalogSeeds([none, crawl, stale], known), { seeded: 0, cleared: 0, unknown: 1 });
  for (const e of [none, crawl, stale]) assert.deepEqual(e.capabilities, ["web.search"]);
});
