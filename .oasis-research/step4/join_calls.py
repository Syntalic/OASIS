"""Step 4: join listings that are the same vendor making the same upstream call.

A call is one vendor's upstream operation (Apollo POST /people/match). A
listing is one catalog's row for it. Every row of step0/endpoints.jsonl gets
a call_id; calls sold on more than one catalog are the ones whose prices can
be compared.

Evidence, within one vendor (step2/vendors.jsonl) only:
  path    same HTTP method and the same path once version prefixes
          (/api, /v1, /v3 ...) and Orthogonal's slug are removed
  docs    the same vendor docs URL, where that URL names exactly one listing
          in each catalog (a shared index page is not evidence)
  suffix  same method and one path is the tail of the other (Orthogonal's
          Surf /gateway/v1/exchange/depth = Monid /exchange/depth), unique both ways
  fields  Alexandria only (it publishes no upstream path): its request fields
          and capability name against each call's input fields and path words.
          Joined when the text names the call's path; or every word of the
          capability name appears in the call's path or names, the score clears
          ALEX_MIN_SCORE and beats the runner-up by ALEX_MIN_MARGIN; or, with
          half the words, an action word agrees, 2+ fields are shared, the field
          score is 0.8+ and the margin is doubled
A bare '/' path never joins on path alone. A call is 'exact' when every
cross-catalog link is path, docs or suffix evidence, 'probable' when an
Alexandria listing joined it on fields. 'presets' marks a call that one catalog
lists more than once (Treg's Exa people/company/web search are one POST /search):
those listings differ by preset options, so their prices are not like for like.

Inputs: step0/endpoints.jsonl, step2/vendors.jsonl, step3/prices.jsonl,
        step4/alexandria_text.json (Alexandria text, for path mentions; built from
        /tmp/oasis-sources/schemas/alex-openapi/*.json when missing)
Outputs: step4/listings.jsonl (one line per step0 row: call_id, evidence),
         step4/calls.jsonl (one line per call on 2+ catalogs, with prices: the
           cheapest per call among rank_ready listings, and per item where
           listings price per returned item),
         step4/alexandria_matches.json (every Alexandria field match, joined or not),
         step4/summary.json
"""
import collections, glob, json, math, os, re
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
CACHE = '/tmp/oasis-sources'
VER = re.compile(r'^(api|rest|public|v\d+(\.\d+)?[a-z]*)$')
ALEX_MIN_SCORE, ALEX_MIN_MARGIN = 0.45, 0.12
# Field joins reviewed by hand on 2026-12-10 (all 319 read) and found wrong: the
# vendor's matching call is not listed on another catalog, so the nearest one won.
ALEX_REJECT = {
    'scrapecreators#facebook/post': 'nearest call is /facebook/post/transcript, a different call',
    'scrapecreators#youtube/video': 'nearest call is /youtube/video/sponsors, a different call',
    'hirebase#companies/get': 'company profile; nearest call is the company jobs list',
    'leadsforge#people/search': 'people search; nearest call is /search/count',
}

# ------------------------------------------------------------ inputs
rows = [json.loads(l) for l in open(os.path.join(ROOT, 'step0', 'endpoints.jsonl'))]
vendor_of = {}
for l in open(os.path.join(ROOT, 'step2', 'vendors.jsonl')):
    v = json.loads(l)
    for cat, srcs in v['catalogs'].items():
        for s in srcs:
            vendor_of[(cat, s['source'])] = v
prices = {}
for l in open(os.path.join(ROOT, 'step3', 'prices.jsonl')):
    p = json.loads(l)
    prices[(p['catalog'], p['endpoint_id'], p['path'])] = p
# Alexandria's description and agent instructions, for path mentions. Read once from the
# OpenAPI cache and kept in step4/alexandria_text.json (vendors on 2+ catalogs only), so a
# rerun does not depend on /tmp, which a reboot wipes.
TEXT_FILE = os.path.join(HERE, 'alexandria_text.json')
if os.path.exists(TEXT_FILE):
    alex_text = json.load(open(TEXT_FILE))
else:
    shared = {r['endpoint_id'] for r in rows if r['catalog'] == 'alexandria'
              and vendor_of[(r['catalog'], r['source'])]['n_catalogs'] > 1}
    alex_text = {}
    for f in sorted(glob.glob(os.path.join(CACHE, 'schemas', 'alex-openapi', '*.json'))):
        d = json.load(open(f))
        for c in d.get('x-firecrawl-capabilities', []) if 'error' not in d else []:
            k = f"{os.path.basename(f)[:-5]}#{c['key']}"
            if k in shared:
                alex_text[k] = ' '.join([c.get('description') or '', c.get('agent_instructions') or '']).lower()
    json.dump(alex_text, open(TEXT_FILE, 'w'), indent=0, sort_keys=True)


# ------------------------------------------------------------ features
def path_segs(r):
    if r['catalog'] == 'alexandria':
        return None
    segs = [s for s in (r['path'] or '').lower().split('?')[0].split('/') if s]
    if r['catalog'] == 'orthogonal' and segs:
        segs = segs[1:]                       # Orthogonal prefixes its own slug
    segs = ['{}' if s[:1] in '{:' else s for s in segs]
    while segs and VER.match(segs[0]):
        segs = segs[1:]
    return segs


def norm_doc(u):
    if not u or not u.startswith('http'):
        return None
    s = urlsplit(u.lower())
    return s.netloc.replace('www.', '') + s.path.rstrip('/')


def norm_field(n):
    return re.sub(r'[^a-z0-9]', '', str(n).lower())


def fields(r):
    s = r.get('input_schema') or {}
    sch, kind, out = s.get('schema') or {}, s.get('kind'), set()
    if kind == 'field_list' and r['catalog'] == 'alexandria':
        out = {f['name'] for f in sch.get('request_fields', [])}
    elif kind == 'treg_input':
        for part in sch.values():
            if isinstance(part, dict):
                out |= set(part)
    elif kind == 'openapi':
        out = {p.get('name') for p in sch.get('parameters', []) if isinstance(p, dict)}
        for media in ((sch.get('requestBody') or {}).get('content') or {}).values():
            out |= set(((media or {}).get('schema') or {}).get('properties') or {})
    elif kind == 'json_schema':
        for part in sch.values():
            if isinstance(part, dict):
                out |= set(part.get('properties') or {})
    return {norm_field(x) for x in out if x}


SYN = {'finder': 'find', 'verifier': 'verify', 'verification': 'verify', 'enrichment': 'enrich',
       'people': 'person', 'persons': 'person', 'companies': 'company', 'organizations': 'company',
       'organization': 'company', 'orgs': 'company', 'org': 'company', 'emails': 'email', 'jobs': 'job',
       'posts': 'post', 'profiles': 'profile', 'users': 'user', 'videos': 'video', 'comments': 'comment',
       'reviews': 'review', 'searches': 'search', 'lookup': 'find', 'retrieve': 'get', 'details': 'detail'}
CATEGORY = {'person', 'company'}      # Alexandria's category words; too broad to agree on alone
GENERIC = {'api', 'get', 'post', 'run', 'runs', 'sync', 'dataset', 'items', 'acts', 'actors', 'the', 'a', 'by',
           'and', 'of', 'for', 'to', 'x', 'v1', 'v2', 'v3', 'data', 'live', 'task', 'tasks'}


def tokens(*texts):
    out = set()
    for t in texts:
        t = re.sub(r'([a-z])([A-Z])', r'\1 \2', str(t or ''))
        for w in re.split(r'[^a-zA-Z0-9]+', t.lower()):
            if not w or w.isdigit() or w in GENERIC:
                continue
            w = SYN.get(w, w)
            if len(w) > 4 and w.endswith('s') and not w.endswith('ss'):
                w = w[:-1]
            out.add(w)
    return out


# ------------------------------------------------------------ union-find
parent = list(range(len(rows)))
why = collections.defaultdict(set)


def find(i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def union(i, j, evidence, only=None):
    a, b = find(i), find(j)
    if a != b:
        parent[b] = a
    for k in ((only,) if only is not None else (i, j)):
        why[k].add(evidence)


vkey = [vendor_of[(r['catalog'], r['source'])]['vendor'] for r in rows]
segs = [path_segs(r) for r in rows]
meth = [(r['method'] or '').upper() for r in rows]

# Alexandria lists some capabilities under two categories: one listing, two rows.
seen = {}
for i, r in enumerate(rows):
    if r['catalog'] == 'alexandria':
        k = r['endpoint_id']
        if k in seen:
            union(seen[k], i, 'same_capability')
        seen[k] = i

# path
by_path = collections.defaultdict(list)
for i, s in enumerate(segs):
    if s:                                            # skip Alexandria and bare '/'
        by_path[(vkey[i], meth[i], '/'.join(s))].append(i)
for g in by_path.values():
    for j in g[1:]:
        union(g[0], j, 'path')

# docs
by_doc = collections.defaultdict(list)
for i, r in enumerate(rows):
    d = norm_doc(r.get('api_reference'))
    if d and r['catalog'] != 'alexandria':
        by_doc[(vkey[i], d)].append(i)
for g in by_doc.values():
    per_cat = collections.Counter(rows[i]['catalog'] for i in g)
    if len(per_cat) > 1 and max(per_cat.values()) == 1:
        for j in g[1:]:
            union(g[0], j, 'docs')

# suffix
by_vm = collections.defaultdict(list)
for i, s in enumerate(segs):
    if s:
        by_vm[(vkey[i], meth[i])].append(i)
for (v, m), idx in by_vm.items():
    cats = {rows[i]['catalog'] for i in idx}
    if len(cats) < 2:
        continue
    paths = collections.defaultdict(set)                 # catalog -> {path tuple}
    for i in idx:
        paths[rows[i]['catalog']].add(tuple(segs[i]))
    for a in cats:
        for b in cats:
            if a >= b:
                continue
            for short_cat, long_cat in ((a, b), (b, a)):
                for sp in paths[short_cat]:
                    if len(sp) < 2:
                        continue
                    hits = [lp for lp in paths[long_cat] if len(lp) > len(sp) and lp[-len(sp):] == sp]
                    if len(hits) != 1:
                        continue
                    back = [p for p in paths[short_cat] if len(hits[0]) > len(p) and hits[0][-len(p):] == p]
                    if back != [sp] or sp in paths[long_cat]:
                        continue
                    i = next(k for k in idx if rows[k]['catalog'] == short_cat and tuple(segs[k]) == sp)
                    j = next(k for k in idx if rows[k]['catalog'] == long_cat and tuple(segs[k]) == hits[0])
                    union(i, j, 'suffix')

# fields: Alexandria against the calls built so far, within each vendor
fset = [fields(r) for r in rows]
alex_matches = []
vend_rows = collections.defaultdict(list)
for i in range(len(rows)):
    vend_rows[vkey[i]].append(i)
for v, idx in vend_rows.items():
    alex = [i for i in idx if rows[i]['catalog'] == 'alexandria' and find(i) == i]
    others = [i for i in idx if rows[i]['catalog'] != 'alexandria']
    if not alex or not others:
        continue
    df = collections.Counter(f for i in idx for f in fset[i])
    idf = {f: math.log(1 + len(idx) / n) for f, n in df.items()}
    groups = collections.defaultdict(list)
    for i in others:
        groups[find(i)].append(i)
    gfeat = {}
    for g, mem in groups.items():
        gfeat[g] = ({f for i in mem for f in fset[i]},
                    tokens(*['/'.join(segs[i] or []) for i in mem],
                           *[rows[i]['endpoint_id'] for i in mem if rows[i]['catalog'] != 'orthogonal']),
                    {'/' + '/'.join(segs[i]) for i in mem if segs[i] and len('/'.join(segs[i])) > 6})
    vend_tok = tokens(v.split('.')[0], *{rows[i]['source'] for i in idx})
    for a in alex:
        fa = fset[a]
        ta = tokens(rows[a]['endpoint_id'].split('#', 1)[1]) - vend_tok
        text = alex_text.get(rows[a]['endpoint_id'], '')
        scored = []
        for g, (fg, tg, plist) in gfeat.items():
            union_w = sum(idf.get(f, 0) for f in fa | fg)
            fscore = sum(idf.get(f, 0) for f in fa & fg) / union_w if union_w else 0.0
            nscore = len(ta & (tg - vend_tok)) / len(ta) if ta else 0.0
            mention = any(p in text for p in plist)
            score = 0.6 * fscore + 0.4 * nscore + (0.3 if mention else 0.0)
            scored.append((score, fscore, nscore, mention, g))
        scored.sort(reverse=True)
        best = scored[0]
        runner = scored[1][0] if len(scored) > 1 else 0.0
        score, fscore, nscore, mention, g = best
        shared = fa & gfeat[g][0]
        action = ta - CATEGORY
        margin = score - runner
        if mention:
            ok, rule = margin >= ALEX_MIN_MARGIN, 'path named in text'
        elif nscore == 1.0:
            ok, rule = score >= ALEX_MIN_SCORE and margin >= ALEX_MIN_MARGIN and fscore > 0, 'every name word'
        else:
            ok = (nscore >= 0.5 and bool(action & gfeat[g][1]) and fscore >= 0.8 and len(shared) >= 2
                  and margin >= 2 * ALEX_MIN_MARGIN)
            rule = 'partial name, strong fields'
        if ok and rows[a]['endpoint_id'] in ALEX_REJECT:
            ok, rule = False, 'rejected by hand: ' + ALEX_REJECT[rows[a]['endpoint_id']]
        alex_matches.append({'endpoint_id': rows[a]['endpoint_id'], 'vendor': v, 'joined': ok, 'rule': rule,
                             'shared_fields': sorted(shared),
                             'score': round(best[0], 3), 'field_score': round(best[1], 3),
                             'name_score': round(best[2], 3), 'path_mentioned': best[3],
                             'runner_up': round(runner, 3),
                             'best_call': sorted({rows[i]['catalog'] + ' ' + meth[i] + ' /' + '/'.join(segs[i] or [])
                                                  for i in groups[best[4]]})})
        if ok:
            union(best[4], a, 'fields', only=a)

# ------------------------------------------------------------ outputs
comp = collections.defaultdict(list)
for i in range(len(rows)):
    comp[find(i)].append(i)


def call_name(mem):
    paths = collections.Counter(meth[i] + ' /' + '/'.join(segs[i]) for i in mem if segs[i] is not None)
    if paths:
        return paths.most_common(1)[0][0]
    return 'alexandria ' + rows[mem[0]]['endpoint_id'].split('#', 1)[1]


call_id, ids_used = {}, collections.Counter()
for root, mem in comp.items():
    cid = f"{vkey[root]}|{call_name(mem)}"
    ids_used[cid] += 1
    if ids_used[cid] > 1:
        cid += f"#{ids_used[cid]}"
    call_id[root] = cid

with open(os.path.join(HERE, 'listings.jsonl'), 'w') as f:
    for i, r in enumerate(rows):
        f.write(json.dumps({'catalog': r['catalog'], 'endpoint_id': r['endpoint_id'], 'path': r['path'],
                            'vendor': vkey[i], 'call_id': call_id[find(i)], 'evidence': sorted(why[i])},
                           separators=(',', ':')) + '\n')

stats = collections.Counter()
by_cats = collections.Counter()


def cheapest(best, key):
    """best: catalog -> {key: usd, ...}. Returns (cheapest catalog, spread) when 2+ catalogs priced."""
    if len(best) < 2:
        return None, None
    lo = min(best.items(), key=lambda x: x[1][key])
    hi = max(x[key] for x in best.values())
    return lo[0], (round(hi / lo[1][key], 3) if lo[1][key] else None)


with open(os.path.join(HERE, 'calls.jsonl'), 'w') as f:
    for root, mem in sorted(comp.items(), key=lambda x: call_id[x[0]]):
        cats = sorted({rows[i]['catalog'] for i in mem})
        if len(cats) < 2:
            continue
        # one listing per (catalog, endpoint_id): Alexandria repeats a capability per category
        distinct = {}
        for i in mem:
            distinct.setdefault((rows[i]['catalog'], rows[i]['endpoint_id']), []).append(i)
        per_cat = collections.Counter(c for c, _ in distinct)
        listings, best, best_item = [], {}, {}
        for (c, eid), dup in distinct.items():
            i = dup[0]
            r, p = rows[i], prices.get((c, eid, rows[i]['path'])) or {}
            n = p.get('norm') or {}
            pre = sorted(tokens(eid) - tokens('/'.join(segs[i] or []), vkey[i].split('.')[0], r['source']))
            listings.append({'catalog': c, 'endpoint_id': eid, 'source': r['source'],
                             'method': r['method'], 'path': r['path'],
                             'also_at': [rows[k]['path'] for k in dup[1:]],
                             'evidence': sorted(set().union(*(why[k] for k in dup)) - {'same_capability'}),
                             'preset_words': pre if per_cat[c] > 1 else [],
                             'status': p.get('status'), 'unit_class': n.get('unit_class'), 'unit': n.get('unit'),
                             'usd_per_unit': n.get('usd_per_unit'), 'usd_min_call': n.get('usd_min_call'),
                             'usd_typical_call': n.get('usd_typical_call'), 'rank_ready': n.get('rank_ready')})
            if n.get('rank_ready') and n.get('usd_min_call') is not None:
                if c not in best or n['usd_min_call'] < best[c]['usd_min_call']:
                    best[c] = {'usd_min_call': n['usd_min_call'], 'endpoint_id': eid}
            # 'task plus row' units (Alexandria DataForSEO) are a base fee plus one item, not a per-item price
            if (n.get('unit_class') == 'item' and n.get('usd_per_unit') is not None
                    and ' plus ' not in (n.get('unit') or '')):
                if c not in best_item or n['usd_per_unit'] < best_item[c]['usd_per_item']:
                    best_item[c] = {'usd_per_item': n['usd_per_unit'], 'unit': n.get('unit'), 'endpoint_id': eid}
        presets = max(per_cat.values()) > 1
        strength = 'probable' if any('fields' in why[i] for i in mem) else 'exact'
        rec = {'call_id': call_id[root], 'vendor': vkey[root], 'catalogs': cats, 'n_listings': len(distinct),
               'join': strength, 'presets': presets,
               'cheapest_per_call': best, 'cheapest_per_item': best_item, 'listings': listings}
        lo, spread = cheapest(best, 'usd_min_call')
        if lo:
            rec['cheapest_catalog'], rec['price_spread'] = lo, spread
            stats['comparable_per_call'] += 1
            stats['comparable_per_call_without_presets'] += not presets
            stats['comparable_per_call_exact_without_presets'] += (not presets and strength == 'exact')
        lo, spread = cheapest(best_item, 'usd_per_item')
        if lo:
            rec['cheapest_catalog_per_item'], rec['price_spread_per_item'] = lo, spread
            stats['comparable_per_item'] += 1
            stats['comparable_per_item_without_presets'] += not presets
        stats['comparable_either'] += bool(rec.get('cheapest_catalog') or rec.get('cheapest_catalog_per_item'))
        f.write(json.dumps(rec, ensure_ascii=False, separators=(',', ':')) + '\n')
        stats['calls_on_2plus_catalogs'] += 1
        stats['listings_in_them'] += len(distinct)
        stats['calls_with_presets'] += presets
        stats[f'calls_{strength}'] += 1
        by_cats[' + '.join(cats)] += 1

ev = collections.Counter(e for s in why.values() for e in s)
am = collections.Counter('joined' if m['joined'] else 'unjoined' for m in alex_matches)
summary = {'rows': len(rows), 'calls': len(comp), **stats, 'calls_by_catalog_set': dict(by_cats.most_common()),
           'listings_by_evidence': dict(ev), 'alexandria_field_match': dict(am),
           'alexandria_thresholds': {'min_score': ALEX_MIN_SCORE, 'min_margin': ALEX_MIN_MARGIN}}
json.dump(summary, open(os.path.join(HERE, 'summary.json'), 'w'), indent=2)
json.dump(alex_matches, open(os.path.join(HERE, 'alexandria_matches.json'), 'w'), indent=1)
print(json.dumps(summary, indent=1))
