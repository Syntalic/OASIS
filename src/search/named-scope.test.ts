import assert from "node:assert/strict";
import { test } from "node:test";
import type { EndpointRecord } from "../core/types.js";
import { buildNameIndex } from "./named-scope.js";

let n = 0;
const ep = (vendor: string, title: string, summary: string): EndpointRecord => ({
  id: String(++n).padStart(64, "0"), origin: "https://alexandria.firecrawl.dev", method: "POST", path: `/${n}`,
  summary, description: summary, provider_title: title,
  payment: { paid: true, rails: [] }, search_text: summary, built_at: "2026-12-11T00:00:00.000Z",
  catalog: {
    catalog: "alexandria", listing_id: String(n), vendor, call_id: `${vendor}|alexandria x${n}`, catalogs: ["alexandria"],
    call: { via: "mcp", how: "alexandria_library_read", address: { tool: "x" }, paid_from: ["credits"] },
  },
});

const polymarket = ep("polymarket", "Polymarket", "events latest. Newest open Polymarket events with outcome prices.");
const surf = ep("asksurf.ai", "Surf API", "Polymarket Markets: Returns Polymarket markets with prices from the Polymarket feed.");
const canada = ep("decisions.fct.cf.gc.ca", "Federal Court of Canada Decisions", "court cases list decisions. Federal Court of Canada decisions in one year.");
const courtlistener = ep("courtlistener.com", "CourtListener", "opinions search opinions. Search published case law from federal and state courts on CourtListener.");
const nba = ep("nba.com", "NBA.com", "box scores list games. NBA games of one date with scores, from the NBA stats feed.");
const nfl = ep("nfl.com", "NFL.com", "sports league data schedule. NFL games of one week with kickoff times, from the NFL.");
const espn = ep("espn.com", "ESPN", "sports data scoreboard. Events for one league (NFL, NBA, MLB, NHL) on one date.");
const weather = ep("api.weather.gov", "Weather", "weather forecast daily. The daily weather forecast for a US point from the weather service.");
const chicago = ep("data.cityofchicago.org", "Chicago Data Portal", "permits list. Building permits issued in Chicago.");
const all = [polymarket, surf, canada, courtlistener, nba, nfl, espn, weather, chicago];
const idx = buildNameIndex(all);
const W = { vendor: 0.05, mention: 0.02, mismatch: 0.04, unasked: 0.01 };
const adj = (query: string, e: EndpointRecord): number => +idx.adjust(idx.queryNames(query), e, W).toFixed(4);

test("named scope: a vendor the query names gets the vendor boost, listings mentioning it the smaller one", () => {
  const q = idx.queryNames("odds on polymarket for the next election");
  assert.deepEqual([...q.vendors], ["polymarket"]);
  assert.equal(adj("odds on polymarket for the next election", polymarket), 0.05);
  assert.equal(adj("odds on polymarket for the next election", surf), 0.02);
  assert.equal(adj("odds on polymarket for the next election", nba), 0);
});

test("named scope: a listing naming a country the query does not is marked down; one naming none is not", () => {
  assert.equal(adj("federal court cases involving a company", canada), -0.01);
  assert.equal(adj("federal court cases involving a company", courtlistener), 0);
  // A query naming that country keeps it.
  assert.equal(adj("federal court of canada decisions on immigration", canada), 0.05);
});

test("named scope: a sport the query names marks down listings about other sports only", () => {
  assert.equal(adj("live NBA scores today", nfl), -0.04);
  assert.equal(adj("live NBA scores today", espn), 0.02); // covers the NBA among others: mentions it, no mismatch
  assert.equal(adj("live NBA scores today", nba), 0.05);
});

test("named scope: a vendor title that is an ordinary word, and a city, are not names", () => {
  // "Weather" is written in lower case through the listings, so it does not fire on a weather query.
  assert.equal(idx.queryNames("weather forecast for tomorrow").vendors.size, 0);
  assert.equal(idx.queryNames("weather forecast for tomorrow in Chicago").vendors.size, 0);
  assert.equal(adj("weather forecast for tomorrow in Chicago", chicago), 0);
});

test("named scope: US counts as a country only in capitals, or as USA / U.S.", () => {
  assert.deepEqual([...idx.queryNames("is this US mobile number real").countries], ["US"]);
  assert.deepEqual([...idx.queryNames("tell us the weather").countries], []);
  assert.deepEqual([...idx.queryNames("is this company registered in the uk").countries], ["GB"]);
});
