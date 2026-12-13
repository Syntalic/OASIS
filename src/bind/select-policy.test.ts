import { test } from "node:test";
import assert from "node:assert/strict";
import { stepPricePenalties } from "./select-policy.js";

const r = (xs: number[]) => xs.map((x) => +x.toFixed(6));

test("step price penalty: weight per tenfold over the cheapest priced call; a free call loses nothing", () => {
  assert.deepEqual(r(stepPricePenalties([0.001, 0.01, 0.1, 0], 0.01)), [0, 0.01, 0.02, 0]);
});

test("step price penalty: an unlisted price scores at the median listed price, not as free", () => {
  assert.deepEqual(r(stepPricePenalties([0.001, 0.01, 0.1, null, undefined], 0.01)), [0, 0.01, 0.02, 0.01, 0.01]);
  assert.deepEqual(r(stepPricePenalties([0.001, 0.1, null], 0.01)), [0, 0.02, 0.01]); // even count: geometric middle
});

test("step price penalty: off at weight 0, and with no listed price", () => {
  assert.deepEqual(stepPricePenalties([0.001, 0.25], 0), [0, 0]);
  assert.deepEqual(stepPricePenalties([null, undefined], 0.01), [0, 0]);
});
