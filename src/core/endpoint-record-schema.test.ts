import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const Ajv = require("ajv") as typeof import("ajv").default;
const addFormats = require("ajv-formats") as (a: InstanceType<typeof Ajv>) => void;
const SPEC = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "spec", "endpoint-record.schema.json");

function validator() {
  // validateSchema:false — the record schema declares draft-2020-12; AJV v8's default class is
  // draft-07 and would throw on the unknown meta-schema at compile. Matches the repo pattern
  // (src/ingest/payment-spec.ts:19, src/ontology/validate.ts:24). Our keywords (type/enum/pattern/
  // additionalProperties/format) validate identically under draft-07 semantics.
  const ajv = new Ajv({ strict: false, validateSchema: false });
  addFormats(ajv);
  return ajv.compile(JSON.parse(readFileSync(SPEC, "utf8")));
}
const base = {
  id: "a".repeat(64), origin: "https://x.com", method: "POST", path: "/p",
  summary: "s", payment: { paid: true, rails: [] }, search_text: "s",
  built_at: "2026-01-01T00:00:00.000Z",
};

describe("endpoint-record schema", () => {
  it("accepts schema refs", () => {
    const v = validator();
    assert.ok(v({ ...base, input_schema_ref: "b".repeat(64), output_schema_ref: "c".repeat(64), schema_source: "openapi", schema_captured_at: "2026-01-01T00:00:00.000Z", schema_truncated: false }), JSON.stringify(v.errors));
  });
  it("still accepts a schema-less record (backward compat)", () => {
    assert.ok(validator()(base));
  });
  it("rejects an unknown schema_source", () => {
    assert.equal(validator()({ ...base, schema_source: "made-up" }), false);
  });
});

describe("endpoint-record schema: catalog listings", () => {
  const listing = {
    catalog: "treg", listing_id: "adyntel.google.ads.transparency", vendor: "adyntel.com",
    call_id: "adyntel.com|POST /google-ads", catalogs: ["treg", "alexandria"],
    call: { via: "http", how: "POST https://treg.to/call/adyntel.google.ads.transparency", address: { tool: "adyntel.google.ads.transparency" }, paid_from: ["account", "wallet"] },
    usd_min_call: 0.022, unit_class: "call", is_default: true, rank: 1,
    intent_seed: { intents: ["social.ad_library"], from: "job" },
  };
  it("accepts a catalog listing", () => {
    const v = validator();
    assert.ok(v({ ...base, schema_source: "catalog", catalog: listing }), JSON.stringify(v.errors));
  });
  it("rejects an unknown catalog", () => {
    assert.equal(validator()({ ...base, catalog: { ...listing, catalog: "nope" } }), false);
  });
  it("rejects a listing with no way to pay", () => {
    assert.equal(validator()({ ...base, catalog: { ...listing, call: { ...listing.call, paid_from: [] } } }), false);
  });
});
