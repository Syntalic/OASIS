// Names in the query: the vendors, proper names, countries and sports a task names, and a score adjustment
// for each catalog listing against them.
//
// oasis_discover ranks listings by how close their text is to the query's. Text closeness misses what the
// query names: "live NBA scores" sits as close to an NFL schedule as to an NBA scoreboard, "federal court
// cases" as close to the Federal Court of Canada as to CourtListener, and a query that names Companies House
// gets other UK registers beside it. This module reads those names and returns a small adjustment:
//   + vendor   the query names the listing's vendor (its title, such as "Companies House", or domain label)
//   + mention  the listing's text mentions a vendor the query names ("Polymarket", "NBA", "Walmart")
//   - mismatch the query names a country or sport and the listing names only others
//   - unasked  the query names no country and the listing names one (a single-country source for a general ask)
// Vendor names come from the index: each vendor's title and domain label. A one-word name counts only when
// the listings write it capitalised mid-sentence nearly every time ("Polymarket", "NBA"), so a title that
// is also a word ("Weather", "Surf") does not fire on every query that uses the word. Cities and people
// are not vendor names, so "in Chicago" boosts nothing.
import type { EndpointRecord } from "../core/types.js";

export interface NameWeights {
  vendor: number;
  mention: number;
  mismatch: number;
  unasked: number;
}

export interface QueryNames {
  vendors: Set<string>; // catalog vendor ids the query names
  names: Set<string>; // vendor names the query mentions (lowercase phrases)
  countries: Set<string>;
  sports: Set<string>;
}

export interface NameIndex {
  queryNames(query: string): QueryNames;
  /** The adjustment for one listing. Apply it only to listings text closeness already found: a vendor the
   *  query names can be its subject rather than its source ("a John Smith who works at OpenAI"). */
  adjust(q: QueryNames, ep: EndpointRecord, w: NameWeights): number;
  readonly nameCount: number;
}

// ── countries ───────────────────────────────────────────────────────────────────────────────────────
// Query side: names, demonyms and codes. Listing side: names and codes only (demonyms such as "French" or
// "Japanese" are also languages, which a listing may name without being about the country).
const COUNTRIES: Record<string, { names: string[]; demonyms?: string[]; codes?: string[] }> = {
  US: { names: ["united states", "united states of america", "usa", "u.s.", "u.s.a."], demonyms: ["american"], codes: ["US"] },
  GB: { names: ["united kingdom", "great britain", "britain", "england", "scotland", "wales", "northern ireland"], demonyms: ["british", "english", "scottish", "welsh"], codes: ["UK", "GB"] },
  CA: { names: ["canada"], demonyms: ["canadian"] },
  AU: { names: ["australia"], demonyms: ["australian"] },
  NZ: { names: ["new zealand"], demonyms: ["kiwi"] },
  IE: { names: ["ireland"], demonyms: ["irish"] },
  DE: { names: ["germany"], demonyms: ["german"] },
  FR: { names: ["france"], demonyms: ["french"] },
  ES: { names: ["spain"], demonyms: ["spanish"] },
  PT: { names: ["portugal"], demonyms: ["portuguese"] },
  IT: { names: ["italy"], demonyms: ["italian"] },
  NL: { names: ["netherlands", "holland"], demonyms: ["dutch"] },
  BE: { names: ["belgium"], demonyms: ["belgian"] },
  CH: { names: ["switzerland"], demonyms: ["swiss"] },
  AT: { names: ["austria"], demonyms: ["austrian"] },
  SE: { names: ["sweden"], demonyms: ["swedish"] },
  DK: { names: ["denmark"], demonyms: ["danish"] },
  NO: { names: ["norway"], demonyms: ["norwegian"] },
  FI: { names: ["finland"], demonyms: ["finnish"] },
  PL: { names: ["poland"], demonyms: ["polish"] },
  CZ: { names: ["czech republic", "czechia"], demonyms: ["czech"] },
  GR: { names: ["greece"], demonyms: ["greek"] },
  TR: { names: ["turkey", "türkiye", "turkiye"], demonyms: ["turkish"] },
  RU: { names: ["russia"], demonyms: ["russian"] },
  UA: { names: ["ukraine"], demonyms: ["ukrainian"] },
  IL: { names: ["israel"], demonyms: ["israeli"] },
  AE: { names: ["united arab emirates", "uae", "dubai"], demonyms: ["emirati"] },
  SA: { names: ["saudi arabia"], demonyms: ["saudi"] },
  EG: { names: ["egypt"], demonyms: ["egyptian"] },
  ZA: { names: ["south africa"], demonyms: ["south african"] },
  NG: { names: ["nigeria"], demonyms: ["nigerian"] },
  KE: { names: ["kenya"], demonyms: ["kenyan"] },
  IN: { names: ["india"], demonyms: ["indian"] },
  PK: { names: ["pakistan"], demonyms: ["pakistani"] },
  CN: { names: ["china", "mainland china"], demonyms: ["chinese"] },
  HK: { names: ["hong kong"] },
  TW: { names: ["taiwan"], demonyms: ["taiwanese"] },
  JP: { names: ["japan"], demonyms: ["japanese"] },
  KR: { names: ["south korea", "korea"], demonyms: ["korean"] },
  SG: { names: ["singapore"], demonyms: ["singaporean"] },
  MY: { names: ["malaysia"], demonyms: ["malaysian"] },
  TH: { names: ["thailand"], demonyms: ["thai"] },
  VN: { names: ["vietnam", "viet nam"], demonyms: ["vietnamese"] },
  ID: { names: ["indonesia"], demonyms: ["indonesian"] },
  PH: { names: ["philippines"], demonyms: ["filipino"] },
  BR: { names: ["brazil", "brasil"], demonyms: ["brazilian"] },
  MX: { names: ["mexico"], demonyms: ["mexican"] },
  AR: { names: ["argentina"], demonyms: ["argentine", "argentinian"] },
  CL: { names: ["chile"], demonyms: ["chilean"] },
  CO: { names: ["colombia"], demonyms: ["colombian"] },
  PE: { names: ["peru"], demonyms: ["peruvian"] },
  EU: { names: ["european union"], codes: ["EU"] },
};

// ── sports ──────────────────────────────────────────────────────────────────────────────────────────
const SPORT_WORDS: Record<string, string[]> = {
  basketball: ["basketball", "nba", "wnba", "ncaab", "euroleague"],
  american_football: ["nfl", "ncaaf", "american football"],
  soccer: ["soccer", "premier league", "la liga", "bundesliga", "serie a", "ligue 1", "mls", "uefa", "champions league", "fifa", "epl"],
  baseball: ["baseball", "mlb"],
  hockey: ["hockey", "nhl"],
  tennis: ["tennis", "atp", "wta"],
  golf: ["golf", "pga"],
  cricket: ["cricket", "ipl"],
  motorsport: ["formula 1", "f1", "nascar", "motogp"],
  mma: ["ufc", "mma"],
  esports: ["esports", "counter-strike", "cs2", "dota", "league of legends", "valorant"],
};
// "football" alone is either; it agrees with both.
const AMBIGUOUS_SPORT: Record<string, string[]> = { football: ["american_football", "soccer"] };

// Acronyms and words that are written capitalised but are not names a task would pick a source by.
const NOT_NAMES = new Set([
  "api", "apis", "url", "urls", "uri", "json", "jsonl", "html", "xml", "csv", "pdf", "pdfs", "png", "jpeg", "jpg", "svg",
  "mp3", "mp4", "wav", "http", "https", "rest", "graphql", "sdk", "cli", "id", "ids", "uuid", "ip", "dns", "ssl", "tls",
  "llm", "llms", "ai", "ml", "ocr", "tts", "stt", "seo", "sms", "otp", "kyc", "kyb", "aml", "faq", "utc", "iso", "usd",
  "eur", "gbp", "get", "post", "put", "patch", "delete", "returns", "return", "use", "the", "one", "all", "each", "list",
  "search", "find", "read", "fetch", "free", "paid", "new", "latest", "top", "best",
]);

const has = (hay: string, phrase: string): boolean => new RegExp(`(^|[^a-z0-9])${phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}($|[^a-z0-9])`).test(hay);

function countriesIn(text: string, side: "query" | "listing"): Set<string> {
  const lower = ` ${text.toLowerCase()} `;
  const out = new Set<string>();
  for (const [code, c] of Object.entries(COUNTRIES)) {
    const phrases = side === "query" ? [...c.names, ...(c.demonyms ?? [])] : c.names;
    if (phrases.some((p) => has(lower, p))) out.add(code);
    // Codes count only as written in capitals ("US", "UK"): "us" is a pronoun.
    if ((c.codes ?? []).some((k) => new RegExp(`(^|[^A-Za-z])${k}($|[^A-Za-z])`).test(text))) out.add(code);
    // In a query, "uk" in lower case is still the country.
    if (side === "query" && code === "GB" && has(lower, "uk")) out.add(code);
  }
  return out;
}

function sportsIn(text: string): Set<string> {
  const lower = ` ${text.toLowerCase()} `;
  const out = new Set<string>();
  for (const [sport, ws] of Object.entries(SPORT_WORDS)) if (ws.some((w) => has(lower, w))) out.add(sport);
  for (const [w, sports] of Object.entries(AMBIGUOUS_SPORT)) if (has(lower, w)) sports.forEach((s) => out.add(s));
  return out;
}

const disjoint = (a: Set<string>, b: Set<string>): boolean => {
  for (const x of a) if (b.has(x)) return false;
  return true;
};

/** A vendor's names: its title without the trailing ".com"/"API"/parenthetical, and its domain label. */
function vendorNames(ep: EndpointRecord): string[] {
  const out: string[] = [];
  const title = (ep.provider_title ?? "")
    .toLowerCase()
    .replace(/\(.*?\)/g, " ")
    .replace(/\b(api|apis|inc|ltd|llc)\b/g, " ")
    .replace(/\.(com|org|net|io|ai|dev|gov|co)\b/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (title.length >= 3) out.push(title);
  const vendor = ep.catalog?.vendor ?? "";
  const label = vendor.replace(/^(www|api|app)\./, "").split(".")[0];
  if (label && label.length >= 5 && !label.includes("-")) out.push(label);
  return [...new Set(out)];
}

export function buildNameIndex(endpoints: EndpointRecord[]): NameIndex {
  const listings = endpoints.filter((e) => e.catalog);
  // How the listings write each word: capitalised mid-sentence, or in lower case. Words inside identifiers,
  // paths and hosts (polymarket_markets, stats.nba.com) are skipped: they are lower case whatever they name.
  const cap = new Map<string, number>();
  const low = new Map<string, number>();
  const textOf = new Map<EndpointRecord, string>();
  const countriesOf = new Map<EndpointRecord, Set<string>>();
  const sportsOf = new Map<EndpointRecord, Set<string>>();
  for (const ep of listings) {
    const text = `${ep.summary ?? ""} ${ep.description ?? ""}`;
    const scope = `${text} ${ep.provider_title ?? ""}`;
    textOf.set(ep, ` ${scope.toLowerCase()} `);
    countriesOf.set(ep, countriesIn(scope, "listing"));
    sportsOf.set(ep, sportsIn(scope));
    const re = /([.!?:;—]\s*|^\s*)?(?<![\w./_-])([A-Za-z][A-Za-z0-9]+)(?![\w/_-]|\.[A-Za-z0-9])/g;
    let m: RegExpExecArray | null;
    while ((m = re.exec(text))) {
      if (m[1] !== undefined) continue; // sentence start: capitalised anyway
      const w = m[2];
      const k = w.toLowerCase();
      if (w[0] >= "A" && w[0] <= "Z") cap.set(k, (cap.get(k) ?? 0) + 1);
      else low.set(k, (low.get(k) ?? 0) + 1);
    }
  }
  // A one-word vendor name is a name when the listings write it capitalised at least 85% of the time.
  const isName = (k: string): boolean => {
    const c = cap.get(k) ?? 0;
    const l = low.get(k) ?? 0;
    return !NOT_NAMES.has(k) && !/^\d/.test(k) && (c + l === 0 || c / (c + l) >= 0.85);
  };

  const byVendorName = new Map<string, Set<string>>(); // name -> vendor ids
  for (const ep of listings) {
    const v = ep.catalog!.vendor;
    for (const n of vendorNames(ep)) {
      // A one-word vendor name counts only when it is a name, not a word ("weather", "surf").
      if (!n.includes(" ") && !isName(n)) continue;
      (byVendorName.get(n) ?? byVendorName.set(n, new Set()).get(n)!).add(v);
    }
  }

  return {
    nameCount: byVendorName.size,
    queryNames(query) {
      const lower = ` ${String(query ?? "").toLowerCase()} `;
      const vendors = new Set<string>();
      const qn = new Set<string>();
      for (const [n, vs] of byVendorName) {
        if (!has(lower, n)) continue;
        qn.add(n);
        vs.forEach((v) => vendors.add(v));
      }
      return { vendors, names: qn, countries: countriesIn(String(query ?? ""), "query"), sports: sportsIn(String(query ?? "")) };
    },
    adjust(q, ep, w) {
      if (!ep.catalog) return 0;
      let s = 0;
      if (q.vendors.has(ep.catalog.vendor)) s += w.vendor;
      else if (q.names.size) {
        const t = textOf.get(ep);
        if (t && [...q.names].some((n) => has(t, n))) s += w.mention;
      }
      const lc = countriesOf.get(ep) ?? new Set<string>();
      if (lc.size) {
        if (q.countries.size) {
          if (disjoint(q.countries, lc)) s -= w.mismatch;
        } else s -= w.unasked;
      }
      const ls = sportsOf.get(ep) ?? new Set<string>();
      if (q.sports.size && ls.size && disjoint(q.sports, ls)) s -= w.mismatch;
      return s;
    },
  };
}
