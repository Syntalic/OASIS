"""Step 6: compare what the listings of a call, and the vendors of a job, send back.

Response evidence per listing (nothing is copied from another listing to fill a blank):
  sample            Treg's captured example from the catalog detail page (a real response,
                    some values REDACTED)
  template          Alexandria's response_example: every field of the response schema with a
                    placeholder value ("<email>", 0, []); an empty list hides its items' fields
  fixture           a recorded vendor response from Monid's connector tests
  fixture_synthetic a fixture the connector's author wrote by hand ("synthetic" in its name)
  schema            one of Monid's 37 published output schemas
  none              nothing published (all of Orthogonal: its OpenAPI has no response bodies)
Evidence that carries fewer than MIN_KEYS content fields (an error body, `data: ""`, a
template of empty objects, a schema of `{}`) is kept as `unusable`, with the reason.

A response is reduced to its field names: every key in the body, lower-cased, punctuation
dropped, plural made singular, minus envelope and billing keys (success, code, credits,
requestId ...), minus wrapper keys (data, result, items ...), and minus echoed input
(input, searchParameters ...). Two field sets are compared by overlap, shared / smaller set:
  same_fields  overlap >= 0.8, with at least MIN_KEYS fields shared
  overlap      overlap >= 0.4
  different    below that
  unknown      one side has no usable evidence
same_fields says the published field names agree. It is not `schema_match: same`: a sample
is one response, and a template is only as complete as the schema behind it.

Same call (step 4): every pair of catalogs that list the call.
Same job (step 5): the job's core output fields are those sent by at least a third of the
vendors with usable evidence, and its anchor fields those sent by at least half (at least 2
vendors either way; the core when no field reaches half). Each member is marked covers_core
(at least half of the anchors), partial (some core field), other_outputs (none),
async_start (returns a task or job id to poll, not the result), unknown, or no_core (fewer
than 2 vendors have evidence). Prices are then compared
again across vendors whose member covers the core: like for like as far as the published
fields can show.

Inputs: step0/endpoints.jsonl, step3/prices.jsonl, step4/calls.jsonl, step5/jobs.jsonl,
        step6/monid_fixtures.json (from collect_monid_fixtures.py)
Outputs: step6/listing_shapes.jsonl, step6/call_shapes.jsonl, step6/job_outputs.jsonl,
         step6/summary.json
"""
import collections, itertools, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
MIN_KEYS = 2
SAME, OVERLAP = 0.8, 0.4
EVIDENCE_RANK = {'sample': 0, 'fixture': 1, 'template': 2, 'fixture_synthetic': 3, 'schema': 4}
META = {'success', 'ok', 'code', 'statuscode', 'message', 'msg', 'error', 'errors', 'errormessage', 'warning',
        'warnings', 'requestid', 'traceid', 'recordtime', 'timestamp', 'time', 'took', 'elapsed', 'latency',
        'credit', 'creditscharged', 'creditsremaining', 'creditsused', 'creditcost', 'remainingcredit',
        'jobcredit', 'cost', 'costusd', 'billing', 'usage', 'provenance', 'source', 'provider', 'hint',
        'version', 'apiversion', 'cached', 'fromcache', 'meta', 'metadata', 'pagination', 'page', 'pages',
        'perpage', 'pagesize', 'cursor', 'nextcursor', 'hasmore', 'hasnextpage', 'next', 'previous', 'total',
        'totalcount', 'totalresult', 'count', 'limit', 'offset', 'statusmessage', 'statusmsg', 'baseresp',
        'taskscount', 'taskserror', 'resultcount', 'itemscount', 'api', 'function', 'path',
        # TikHub and Douyin envelopes, scraper bookkeeping
        'cachemessage', 'cachemessagezh', 'cacheurl', 'docs', 'messagezh', 'router', 'support', 'timezone',
        'logid', 'logpb', 'imprid', 'fatalitemid', 'extra', 'now', 'attempt', 'retry'}
PAGING = re.compile(r'cursor|paginat|paging|nextpage|moreavailable|hasmore|sinceid|maxid|loadmore|bottomtip|'
                    r'nexttoken|pagetoken|nextlink|prevlink')
WRAPPERS = {'data', 'result', 'response', 'output', 'body', 'payload', 'item', 'record', 'list', 'value',
            'object', 'node', 'edge', 'detail'}
ECHO = {'input', 'searchparameter', 'searchparams', 'param', 'parameter', 'request', 'query_params', 'filter',
        'appliedfilter', 'requestparameter', 'searchmetadata'}
ASYNC = {'taskid', 'jobid', 'runid', 'requestid', 'id', 'status', 'state', 'task', 'job', 'run', 'queued',
         'createdat', 'statusurl', 'resulturl', 'pollurl', 'eta', 'estimatedtime', 'message'}
ASYNC_ID = {'taskid', 'jobid', 'runid', 'statusurl', 'resulturl', 'pollurl'}


def token(k):
    t = re.sub(r'[^a-z0-9]', '', str(k).lower())
    if t.endswith('ies') and len(t) > 4:
        t = t[:-3] + 'y'
    elif t.endswith('s') and len(t) > 4 and not t.endswith(('ss', 'us', 'is')):
        t = t[:-1]
    return t


def is_leaf(v):
    return isinstance(v, str) or (isinstance(v, list) and (not v or isinstance(v[0], str)))


def keys_of(skel, out=None, leaves=None, depth=0):
    """Field tokens of a skeleton (dict/list tree with type-name leaves). `leaves` collects the
    tokens whose value is a value, not an object, so a template of empty objects shows as such."""
    if out is None:
        out, leaves = set(), set()
    if depth > 12:
        return out
    if isinstance(skel, dict):
        for k, v in skel.items():
            t = token(k)
            if not t or t.isdigit() or t in ECHO:
                continue
            if t not in META and t not in WRAPPERS and not t.startswith('credit') and not PAGING.search(t):
                out.add(t)
                if is_leaf(v) and v not in ([], 'any'):
                    leaves.add(t)
            keys_of(v, out, leaves, depth + 1)
    elif isinstance(skel, list):
        for v in skel[:1]:
            keys_of(v, out, leaves, depth + 1)
    return out


def fields(skel):
    out, leaves = set(), set()
    keys_of(skel, out, leaves)
    return out, leaves


def leaf(v):
    return 'null' if v is None else 'bool' if isinstance(v, bool) else 'num' if isinstance(v, (int, float)) else 'str'


def skeleton(v, depth=0):
    if depth > 12:
        return 'deep'
    if isinstance(v, dict):
        return {k: skeleton(x, depth + 1) for k, x in v.items()}
    if isinstance(v, list):
        merged = {}
        for x in v[:20]:
            s = skeleton(x, depth + 1)
            if isinstance(s, dict):
                merged.update(s)
            elif not merged:
                merged = s
        return [merged] if v else []
    return leaf(v)


def schema_skeleton(s, depth=0):
    if not isinstance(s, dict) or depth > 12:
        return 'any'
    for comb in ('anyOf', 'oneOf', 'allOf'):
        if comb in s:
            out = {}
            for sub in s[comb]:
                x = schema_skeleton(sub, depth + 1)
                if isinstance(x, dict):
                    out.update(x)
                elif isinstance(x, list) and not out:
                    return x
            return out or 'any'
    if s.get('type') == 'array' or 'items' in s:
        return [schema_skeleton(s.get('items', {}), depth + 1)]
    if 'properties' in s:
        return {k: schema_skeleton(v, depth + 1) for k, v in s['properties'].items()}
    return s.get('type', 'any')


def content_leaves(v):
    """Number of non-empty leaf values in a real sample."""
    if isinstance(v, dict):
        return sum(content_leaves(x) for k, x in v.items() if token(k) not in META)
    if isinstance(v, list):
        return sum(content_leaves(x) for x in v)
    return int(v not in (None, '', 'REDACTED'))


rows = {}
for l in open(os.path.join(ROOT, 'step0', 'endpoints.jsonl')):
    r = json.loads(l)
    rows.setdefault((r['catalog'], r['endpoint_id']), r)
fixtures = json.load(open(os.path.join(HERE, 'monid_fixtures.json')))
prices = {}
for l in open(os.path.join(ROOT, 'step3', 'prices.jsonl')):
    p = json.loads(l)
    prices[(p['catalog'], p['endpoint_id'])] = p.get('norm') or {}


def verdict(evidence, skel, why=None, **extra):
    keys, leaves = fields(skel)
    if why is None and len(leaves) < MIN_KEYS:
        why = 'too few fields' if keys else 'no fields'
    return {'evidence': evidence, 'usable': why is None, 'why': why, 'keys': sorted(keys),
            'n_value_fields': len(leaves), **extra}


# Synthetic fixtures whose field set repeats on REUSED or more endpoints of one connector are
# placeholders written to test billing (DataForSEO: keyword, rank_absolute, search_volume on
# every endpoint), not the endpoint's response.
REUSED = 3
synthetic_sets = collections.Counter()
for eid, f in fixtures.items():
    if f['synthetic']:
        synthetic_sets[(eid.split('#')[0], frozenset(fields(f['skeleton'])[0]))] += 1


def shape(cat, eid):
    r = rows.get((cat, eid)) or {}
    ex, sc = r.get('output_example'), r.get('output_schema')
    if cat == 'treg' and ex:
        body = ex.get('body')
        return verdict('sample', skeleton(body), 'no values' if content_leaves(body) == 0 else None)
    if cat == 'alexandria' and ex:
        return verdict('template', skeleton(ex.get('body')), 'shell of empty objects' if ex.get('shell') else None)
    if cat == 'monid':
        f = fixtures.get(eid)
        if f:
            n = synthetic_sets[(eid.split('#')[0], frozenset(fields(f['skeleton'])[0]))] if f['synthetic'] else 0
            return verdict('fixture_synthetic' if f['synthetic'] else 'fixture', f['skeleton'],
                           f'placeholder: same fields on {n} endpoints' if n >= REUSED else None,
                           fixtures=[x['file'] for x in f['fixtures']])
        if sc:
            return verdict('schema', schema_skeleton(next(iter(sc['schema'].values())) if 'schema' in sc else sc))
    return {'evidence': 'none', 'usable': False, 'why': 'nothing published', 'keys': [], 'n_value_fields': 0}


def is_async(s):
    """The response is a task or job handle to poll, not the result."""
    ks = set(s['keys'])
    ids = ks & (ASYNC_ID | {'id', 'requestid'})
    if any(re.search(r'callback|webhook|queue', k) for k in ks) and len(ks) <= 4:
        return True                      # Surfe: enrichmentId + callback URL; Enrichlayer: queue count
    return bool(ks & ASYNC_ID) and len(ks - ASYNC) <= 3 or (bool(ids) and len(ks) <= 6 and ks <= ASYNC)


# every listing's shape
shapes = {}
with open(os.path.join(HERE, 'listing_shapes.jsonl'), 'w') as fo:
    for (cat, eid) in sorted(rows):
        s = shape(cat, eid)
        s['returns_handle'] = is_async(s)
        shapes[(cat, eid)] = s
        fo.write(json.dumps({'catalog': cat, 'endpoint_id': eid, **s}) + '\n')


def compare(a, b):
    if not (a['usable'] or is_async(a)) or not (b['usable'] or is_async(b)):
        return {'label': 'unknown'}
    if is_async(a) != is_async(b):
        return {'label': 'async_vs_result', 'async': 0 if is_async(a) else 1}
    A, B = set(a['keys']), set(b['keys'])
    shared = A & B
    ov = len(shared) / min(len(A), len(B))
    label = ('same_fields' if ov >= SAME and len(shared) >= MIN_KEYS else 'overlap' if ov >= OVERLAP
             else 'different')
    return {'label': label, 'overlap': round(ov, 3), 'shared': len(shared), 'sizes': [len(A), len(B)]}



# same call
calls = [json.loads(l) for l in open(os.path.join(ROOT, 'step4', 'calls.jsonl'))]
pair_labels = collections.Counter()
call_out = []
for c in calls:
    by_cat = {}
    for li in c['listings']:
        s = shapes.get((li['catalog'], li['endpoint_id']))
        cur = by_cat.get(li['catalog'])
        if s and (cur is None or (s['usable'] and not cur['usable'])):
            by_cat[li['catalog']] = s
    pairs = []
    for a, b in itertools.combinations(sorted(by_cat), 2):
        cmp_ = compare(by_cat[a], by_cat[b])
        if cmp_['label'] in ('overlap', 'different'):
            A, B = set(by_cat[a]['keys']), set(by_cat[b]['keys'])
            cmp_['only_' + a] = sorted(A - B)[:15]
            cmp_['only_' + b] = sorted(B - A)[:15]
        pairs.append({'catalogs': [a, b], 'evidence': [by_cat[a]['evidence'], by_cat[b]['evidence']], **cmp_})
        pair_labels[(f'{a}-{b}', cmp_['label'])] += 1
    known = [p['label'] for p in pairs if p['label'] != 'unknown']
    fields_verdict = ('unknown' if not known else 'same_fields' if all(x == 'same_fields' for x in known)
                      else 'async_vs_result' if 'async_vs_result' in known
                      else 'different' if all(x == 'different' for x in known) else 'mixed')
    call_out.append({'call_id': c['call_id'], 'join': c['join'], 'presets': c['presets'], 'fields': fields_verdict,
                     'evidence': {k: (v['evidence'] if v['usable'] else 'unusable:' + v['evidence'])
                                  for k, v in by_cat.items()}, 'pairs': pairs})
with open(os.path.join(HERE, 'call_shapes.jsonl'), 'w') as fo:
    for c in call_out:
        fo.write(json.dumps(c) + '\n')

# same job
jobs = [json.loads(l) for l in open(os.path.join(ROOT, 'step5', 'jobs.jsonl'))]
listings_of_call = collections.defaultdict(list)
for c in calls:
    for li in c['listings']:
        listings_of_call[c['call_id']].append((li['catalog'], li['endpoint_id']))
for l in open(os.path.join(ROOT, 'step4', 'listings.jsonl')):
    x = json.loads(l)
    if x['call_id'] not in listings_of_call or (x['catalog'], x['endpoint_id']) not in listings_of_call[x['call_id']]:
        listings_of_call[x['call_id']].append((x['catalog'], x['endpoint_id']))


def best_shape(call_id):
    """The call's response: the fields of all its usable listings together (presets of one call
    return different parts, ZeroBounce guessformat an email or a format), under the best evidence."""
    cands = [shapes[k] for k in listings_of_call.get(call_id, []) if k in shapes]
    usable = [s for s in cands if s['usable']]
    if usable:
        top = min(usable, key=lambda s: (EVIDENCE_RANK[s['evidence']], -len(s['keys'])))
        return {**top, 'keys': sorted(set().union(*(s['keys'] for s in usable)))}
    return min(cands, key=lambda s: s['evidence'] == 'none') if cands else shape('none', '')


member_flags = collections.Counter()
job_out, l4l = [], []
for j in jobs:
    if j['n_vendors'] < 2:
        continue
    mem = [(m, best_shape(m['call_id'])) for m in j['members']]
    vendor_keys = collections.defaultdict(set)
    for m, s in mem:
        if s['usable']:
            vendor_keys[m['vendor']] |= set(s['keys'])
    n_ev = len(vendor_keys)
    need = max(2, -(-n_ev // 3))
    freq = collections.Counter(k for ks in vendor_keys.values() for k in ks)
    core = sorted(k for k, n in freq.items() if n >= need) if n_ev >= 2 else []
    anchors = sorted(k for k, n in freq.items() if n >= max(2, -(-n_ev // 2))) if n_ev >= 2 else []
    anchors = anchors or core
    members = []
    for m, s in mem:
        ks = set(s['keys'])
        # an anchor is met by the same field name or one ending in it (companyname meets name)
        met = {a for a in anchors if a in ks or (len(a) >= 4 and any(k.endswith(a) for k in ks))}
        cov = round(len(met) / len(anchors), 3) if anchors and s['usable'] else None
        if is_async(s) and (cov is None or cov < 0.25):
            flag = 'async_start'
        elif not s['usable']:
            flag = 'unknown'
        elif not core:
            flag = 'no_core'
        elif cov >= 0.5:
            flag = 'covers_core'
        elif met or ks & set(core):
            flag = 'partial'
        else:
            flag = 'other_outputs'
        member_flags[flag] += 1
        members.append({'call_id': m['call_id'], 'vendor': m['vendor'], 'evidence': s['evidence'],
                        'usable': s['usable'], 'outputs': flag, 'core_coverage': cov, 'n_fields': len(ks),
                        'usd_min_call': m['usd_min_call'], 'inputs': m.get('inputs')})
    # like-for-like prices: vendors whose member covers the core, routed Treg listings left out
    ok_calls = {x['call_id'] for x in members if x['outputs'] == 'covers_core'}
    best = {}
    for p in j['per_call_prices']:
        if p['call_id'] in ok_calls and not p.get('routed'):
            best.setdefault(p['vendor'], p)
    ladder = sorted(best.values(), key=lambda p: p['usd'])
    flag_of = {x['call_id']: x['outputs'] for x in members}
    rec = {'job': j['job'], 'platform': j['platform'], 'kind': j['kind'], 'vendor_bound': j['vendor_bound'],
           'n_vendors': j['n_vendors'], 'vendors_with_evidence': n_ev, 'anchor_outputs': anchors,
           'core_outputs': core,
           'members': members,
           # step 5's per-call prices, each with its member's output flag
           'prices': [{**p, 'outputs': flag_of.get(p['call_id'])} for p in j['per_call_prices']],
           'like_for_like_prices': ladder}
    job_out.append(rec)
    if not j['vendor_bound'] and len(ladder) >= 2:
        l4l.append(rec)

with open(os.path.join(HERE, 'job_outputs.jsonl'), 'w') as fo:
    for r in job_out:
        fo.write(json.dumps(r) + '\n')

ev = collections.Counter((c, s['evidence'], s['usable']) for (c, _), s in shapes.items())
spreads = sorted(r['like_for_like_prices'][-1]['usd'] / r['like_for_like_prices'][0]['usd'] for r in l4l
                 if r['like_for_like_prices'][0]['usd'] > 0)
summary = {
    'listings_by_evidence': {f'{c} {e} {"usable" if u else "unusable"}': n for (c, e, u), n in sorted(ev.items())},
    'calls_on_2plus_catalogs': len(calls),
    'calls_by_fields_verdict': dict(collections.Counter(c['fields'] for c in call_out)),
    'call_pairs': {f'{p} {lab}': n for (p, lab), n in sorted(pair_labels.items())},
    'jobs_on_2plus_vendors': len(job_out),
    'jobs_with_core_outputs': sum(1 for r in job_out if r['core_outputs']),
    'members_by_outputs': dict(member_flags),
    'like_for_like': {'jobs': len(l4l), 'spread_median': round(spreads[len(spreads) // 2], 2) if spreads else None,
                      'spread_over_10x': sum(x > 10 for x in spreads),
                      'cheapest_by_catalog': dict(collections.Counter(r['like_for_like_prices'][0]['catalog']
                                                                      for r in l4l))},
    'thresholds': {'min_keys': MIN_KEYS, 'same_fields': SAME, 'overlap': OVERLAP},
}
json.dump(summary, open(os.path.join(HERE, 'summary.json'), 'w'), indent=1)
print(json.dumps(summary, indent=1))
