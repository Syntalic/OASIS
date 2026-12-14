"""Step 7: score every listing, name a default, keep every listing.

Two rankings:
  call  the catalogs that sell one vendor's call (step 4). 11,189 calls, all of them.
  job   every listing of every vendor that does one job (step 5). 1,408 jobs.

A listing is ranked only when nothing blocks it. Blocks (kept on the listing as `blocked`):
  no_price            no price at all
  not_per_call        the price is per item, input, second or vendor unit, so it cannot be
                      compared per call without assuming how much one call returns
  undocumented        no usable response evidence on the listing itself (step 6): a caller
                      cannot see what comes back. All of Orthogonal, which publishes none.
  task_handle         the listing returns an id to poll while another listing of the same
                      call or job returns the result: its price is for starting the work
job ranking only:
  routed              a Treg listing that picks the provider per call; its price is the low end
  needs_vendor_id     its input is an id from the same vendor's earlier call (step 5 inputs)
  other_outputs       its response shares none of the job's core output fields (step 6)

Score of a ranked listing, 0 to 1, among the ranked listings of the same call or job:
  price   (cheapest + e) / (price + e), e = $0.0001, so the cheapest scores 1 and a free
          call does not make every other price worth nothing
  doc     evidence weight (sample or recorded fixture 1.0, template 0.9, published schema
          0.7, synthetic fixture 0.6) x log(1 + value fields) / log(1 + most value fields
          in the group)
  output  job ranking only: 1.0 when the member covers the job's anchor fields, 0.5 + half
          its anchor coverage when partial, 0.75 when the job has too little evidence to say
  score = price x (0.5 + 0.5 doc) [x (0.5 + 0.5 output)]
Price leads. Documentation or output can outweigh a price gap of up to 2x each.
The default is the top score. Calls also carry `default_if_docs_shared`: the default if a
listing could borrow the best documentation of the same call on another catalog (Orthogonal
documents nothing itself). It is reported, not applied. Nothing is removed: every listing keeps its price, evidence,
score (or block) and rank.

Alexandria's dollar prices assume one Firecrawl credit = $0.001; a buyer pays $0.000599 to
$0.005. Every default is recomputed at both ends, and `holds_over_credit_range` says whether
it stays the same.

A job ranks only the listings step 5 gave that job, not every preset of a member call.

Inputs: step0, step3/prices.jsonl, step4/listings.jsonl, step5/jobs.jsonl, step5/listing_jobs.jsonl,
        step5/treg_capabilities.json, step6/listing_shapes.jsonl, step6/job_outputs.jsonl
Outputs: step7/calls.jsonl, step7/jobs.jsonl, step7/summary.json
"""
import collections, json, math, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
EPS = 0.0001
EVIDENCE_WEIGHT = {'sample': 1.0, 'fixture': 1.0, 'template': 0.9, 'schema': 0.7, 'fixture_synthetic': 0.6}
CREDIT_RANGE = (0.000599 / 0.001, 0.005 / 0.001)

prices = {}
for l in open(os.path.join(ROOT, 'step3', 'prices.jsonl')):
    p = json.loads(l)
    prices.setdefault((p['catalog'], p['endpoint_id']), p)
shapes = {}
for l in open(os.path.join(ROOT, 'step6', 'listing_shapes.jsonl')):
    s = json.loads(l)
    shapes[(s['catalog'], s['endpoint_id'])] = s
treg_cap = json.load(open(os.path.join(ROOT, 'step5', 'treg_capabilities.json')))
call_of, vendor_of, listings_of = {}, {}, collections.defaultdict(list)
for l in open(os.path.join(ROOT, 'step4', 'listings.jsonl')):
    x = json.loads(l)
    k = (x['catalog'], x['endpoint_id'])
    if k in call_of:
        continue                               # Alexandria files one capability under several categories
    call_of[k] = x['call_id']
    vendor_of[x['call_id']] = x['vendor']
    listings_of[x['call_id']].append(k)


def listing_facts(k):
    p = prices.get(k) or {}
    n = p.get('norm') or {}
    s = shapes.get(k) or {}
    return {'catalog': k[0], 'endpoint_id': k[1], 'usd_min_call': n.get('usd_min_call'),
            'unit_class': n.get('unit_class'), 'unit': n.get('unit'), 'usd_per_unit': n.get('usd_per_unit'),
            'rank_ready': bool(n.get('rank_ready')), 'evidence': s.get('evidence', 'none'),
            'documented': bool(s.get('usable')), 'value_fields': s.get('n_value_fields', 0),
            'returns_handle': bool(s.get('returns_handle')),
            'routed': k[0] == 'treg' and (treg_cap.get(k[1]) or {}).get('kind') == 'routed'}


facts = {k: listing_facts(k) for k in call_of}


def base_block(f, group_has_result):
    if f['usd_min_call'] is None and f['usd_per_unit'] is None:
        return 'no_price'
    if not f['rank_ready'] or f['usd_min_call'] is None:
        return 'not_per_call'
    if f['returns_handle'] and group_has_result:
        return 'task_handle'
    if not f['documented']:
        return 'undocumented'
    return None


def usd(f, scale):
    return f['usd_min_call'] * (scale if f['catalog'] == 'alexandria' else 1)


def rank(entries, scale=1.0):
    """entries: dicts with 'f' (facts), 'block', and optional 'output'. Sets score and rank."""
    ok = [e for e in entries if e['block'] is None]
    if not ok:
        return None
    lo = min(usd(e['f'], scale) for e in ok)
    most = max(e['f']['value_fields'] for e in ok) or 1
    for e in ok:
        f = e['f']
        price = (lo + EPS) / (usd(f, scale) + EPS)
        doc = EVIDENCE_WEIGHT.get(f['evidence'], 0) * math.log1p(f['value_fields']) / math.log1p(most)
        score = price * (0.5 + 0.5 * doc)
        if 'output' in e:
            score *= 0.5 + 0.5 * e['output']
        e['score'] = round(score, 4)
        e['parts'] = {'price': round(price, 4), 'doc': round(doc, 4), **({'output': e['output']} if 'output' in e else {})}
    ok.sort(key=lambda e: (-e['score'], usd(e['f'], scale), e['f']['catalog'], e['f']['endpoint_id']))
    for i, e in enumerate(ok):
        e['rank'] = i + 1
    return ok[0]


def robust(entries, default_key):
    """Does the default stay the same at both ends of the Firecrawl credit range?"""
    for scale in CREDIT_RANGE:
        trial = [{**e, 'f': e['f']} for e in entries]
        for e in trial:
            e.pop('score', None)
            e.pop('rank', None)
        top = rank(trial, scale)
        if top is None or key(top) != default_key:
            return False
    return True


def key(e):
    return f"{e['f']['catalog']}|{e['f']['endpoint_id']}"


def out_row(e):
    f = e['f']
    row = {k: f[k] for k in ('catalog', 'endpoint_id', 'usd_min_call', 'unit_class', 'evidence', 'value_fields')}
    if f['routed']:
        row['routed'] = True
    if f['returns_handle']:
        row['returns_handle'] = True
    for k in ('vendor', 'call_id', 'outputs', 'inputs'):
        if k in e:
            row[k] = e[k]
    row.update({'blocked': e['block'], 'rank': e.get('rank'), 'score': e.get('score'), 'parts': e.get('parts')})
    return row


# calls
stats = collections.Counter()
call_rows = []
for cid in sorted(listings_of):
    ks = listings_of[cid]
    fs = [facts[k] for k in ks]
    has_result = any(f['documented'] and not f['returns_handle'] for f in fs)
    entries = [{'f': f, 'block': base_block(f, has_result)} for f in fs]
    top = rank(entries)
    cats = sorted({f['catalog'] for f in fs})
    # Sensitivity: the same upstream call returns the same body wherever it is bought, so let a
    # listing borrow the call's best documentation. Reported only; the default above stands.
    shared = None
    if len(cats) > 1 and any(f['documented'] for f in fs):
        best_doc = max((f for f in fs if f['documented']), key=lambda f: (EVIDENCE_WEIGHT[f['evidence']], f['value_fields']))
        alt = []
        for f in fs:
            g = f if f['documented'] else {**f, 'documented': True, 'evidence': best_doc['evidence'],
                                            'value_fields': best_doc['value_fields']}
            alt.append({'f': g, 'block': base_block(g, has_result)})
        alt_top = rank(alt)
        if alt_top and (top is None or key(alt_top) != key(top)):
            shared = key(alt_top)
    rec = {'call_id': cid, 'vendor': vendor_of[cid], 'catalogs': cats, 'only_on': cats[0] if len(cats) == 1 else None,
           'default': key(top) if top else None,
           'holds_over_credit_range': robust(entries, key(top)) if top and len(cats) > 1 else None,
           'default_if_docs_shared': shared,
           'listings': [out_row(e) for e in sorted(entries, key=lambda e: (e.get('rank') or 99, e['f']['catalog']))]}
    call_rows.append(rec)
    stats['calls'] += 1
    stats['calls_with_default'] += top is not None
    if len(cats) > 1:
        stats['multi_catalog_calls'] += 1
        stats['multi_catalog_with_default'] += top is not None
        if top:
            stats[f'multi_default_on_{top["f"]["catalog"]}'] += 1
            stats['multi_default_holds_over_credit_range'] += bool(rec['holds_over_credit_range'])
        if shared:
            stats[f'multi_default_if_docs_shared_moves_to_{shared.split("|")[0]}'] += 1
    for e in entries:
        stats[f'listing_block_{e["block"]}'] += 1
with open(os.path.join(HERE, 'calls.jsonl'), 'w') as fo:
    for r in call_rows:
        fo.write(json.dumps(r) + '\n')

# jobs
s6 = {}
for l in open(os.path.join(ROOT, 'step6', 'job_outputs.jsonl')):
    j = json.loads(l)
    s6[j['job']] = {m['call_id']: m for m in j['members']}
jobs_of_listing = collections.defaultdict(set)    # a call's presets carry different jobs (Bright Data's one scrape)
for l in open(os.path.join(ROOT, 'step5', 'listing_jobs.jsonl')):
    x = json.loads(l)
    for jb in x['jobs']:
        jobs_of_listing[(x['catalog'], x['endpoint_id'])].add(jb['job'])
job_rows, jstats = [], collections.Counter()
for l in open(os.path.join(ROOT, 'step5', 'jobs.jsonl')):
    j = json.loads(l)
    checks = s6.get(j['job'], {})
    entries = []
    for m in j['members']:
        mo = checks.get(m['call_id'], {})
        for k in listings_of.get(m['call_id'], []):
            if j['job'] not in jobs_of_listing.get(k, ()):
                continue
            f = facts[k]
            entries.append({'f': f, 'vendor': m['vendor'], 'call_id': m['call_id'],
                            'outputs': mo.get('outputs'), 'inputs': m.get('inputs'), 'cov': mo.get('core_coverage')})
    has_result = any(e['f']['documented'] and not e['f']['returns_handle'] and e['outputs'] != 'async_start'
                     for e in entries)
    for e in entries:
        b = base_block(e['f'], has_result)
        if b is None and e['outputs'] == 'async_start' and has_result:
            b = 'task_handle'
        if b is None and e['f']['routed']:
            b = 'routed'
        if b is None and e['inputs'] == 'vendor_id_only':
            b = 'needs_vendor_id'
        if b is None and e['outputs'] == 'other_outputs':
            b = 'other_outputs'
        e['block'] = b
        if e['outputs'] == 'covers_core':
            e['output'] = 1.0
        elif e['outputs'] == 'partial':
            e['output'] = round(0.5 + 0.5 * (e['cov'] or 0), 3)
        elif j['n_vendors'] > 1:
            e['output'] = 0.75
    top = None if j['vendor_bound'] else rank(entries)
    if j['vendor_bound']:                      # polling works only at the vendor that started it
        for v in sorted({e['vendor'] for e in entries}):
            rank([e for e in entries if e['vendor'] == v])
    vendors = sorted({e['vendor'] for e in entries})
    rec = {'job': j['job'], 'platform': j['platform'], 'kind': j.get('kind'), 'vendor_bound': j['vendor_bound'],
           'n_vendors': j['n_vendors'], 'vendors': vendors,
           'catalogs': sorted({e['f']['catalog'] for e in entries}),
           'default': key(top) if top else None,
           'default_vendor': top['vendor'] if top else None,
           'holds_over_credit_range': robust(entries, key(top)) if top else None,
           'ranked_vendors': len({e['vendor'] for e in entries if e.get('rank')}),
           'listings': [out_row(e) for e in sorted(entries, key=lambda e: (e.get('rank') or 999, e['vendor'],
                                                                           e['f']['catalog']))]}
    job_rows.append(rec)
    jstats['jobs'] += 1
    if j['n_vendors'] > 1:
        jstats['multi_vendor_jobs'] += 1
        jstats['multi_vendor_vendor_bound'] += j['vendor_bound']
        if top:
            jstats['multi_vendor_with_default'] += 1
            jstats[f'multi_default_on_{top["f"]["catalog"]}'] += 1
            jstats['multi_default_holds_over_credit_range'] += bool(rec['holds_over_credit_range'])
            jstats['multi_default_2plus_ranked_vendors'] += rec['ranked_vendors'] >= 2
        elif not j['vendor_bound']:
            jstats['multi_vendor_no_default'] += 1
    for e in entries:
        if j['n_vendors'] > 1:
            jstats[f'multi_listing_block_{e["block"]}'] += 1
with open(os.path.join(HERE, 'jobs.jsonl'), 'w') as fo:
    for r in job_rows:
        fo.write(json.dumps(r) + '\n')

only = collections.Counter(r['only_on'] for r in call_rows if r['only_on'])
summary = {'calls': dict(sorted(stats.items())), 'calls_sold_on_one_catalog': dict(only),
           'jobs': dict(sorted(jstats.items())),
           'weights': {'eps_usd': EPS, 'evidence': EVIDENCE_WEIGHT, 'credit_range_scale': CREDIT_RANGE}}
json.dump(summary, open(os.path.join(HERE, 'summary.json'), 'w'), indent=1)
print(json.dumps(summary, indent=1))
