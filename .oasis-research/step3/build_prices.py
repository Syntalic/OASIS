"""Attach each catalog's published price to every row of step0/endpoints.jsonl.

One line per row, same order, joined on (catalog, endpoint_id, path). Each
price is kept as the catalog published it: the number, its currency, and
what it is charged per. `usd` is set only where the catalog itself states a
dollar figure (Treg's usd, Orthogonal's USDC price, Monid's hosted USD
price). The `norm` block then puts every priced row in dollars on one
footing; see normalize() and FIRECRAWL_USD_PER_CREDIT.

Inputs:
  step0/endpoints.jsonl
  /tmp/oasis-sources/treg-endpoints.json, treg-platforms/*.json
  /tmp/oasis-sources/orthogonal-mono-openapi.json
  step3/orthogonal_quotes.json (402 quotes for the dynamic prices, from unpaid requests)
  /tmp/oasis-sources/schemas/alex-openapi/*.json
  step3/alexandria_findtools_prices.json (free find-tools prices for the 40 providers with no OpenAPI file)
  /tmp/oasis-sources/monid-endpoints.json (repo amounts in vendor units)
  step3/monid_names.json (step0 row id -> hosted name; rebuild with: python3 build_prices.py --monid-names)
  step3/monid_hosted.json (snapshot of free `monid inspect -j` reads; an entry's `hosted_as` is the name
    Monid sells it under now, when the provider or endpoint was renamed (re-inspected 2026-12-13);
      rebuild with: python3 build_prices.py --monid-snapshot <inspect-out-dir>...)
Outputs: step3/prices.jsonl, step3/summary.json
"""
import collections, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
STEP0 = os.path.join(HERE, '..', 'step0')
CACHE = '/tmp/oasis-sources'


def rec(status, amount=None, currency=None, basis=None, unit=None, per_quantity=None,
        usd=None, pricing=None, note=None, source=None, extra=None):
    return {'status': status, 'amount': amount, 'currency': currency, 'basis': basis,
            'unit': unit, 'per_quantity': per_quantity, 'usd': usd, 'pricing': pricing,
            'note': note, 'from': source, 'extra': extra or {}}


# ---------------------------------------------------------------- Treg
def treg_prices():
    roll = {e['id']: e for e in json.load(open(os.path.join(CACHE, 'treg-endpoints.json')))['endpoints']}
    plat = {}
    for f in glob.glob(os.path.join(CACHE, 'treg-platforms', '*.json')):
        for cap in json.load(open(f)).get('capabilities', []):
            for e in cap.get('endpoints', []):
                plat.setdefault(e['id'], e.get('cost'))
    out = {}
    for i, e in roll.items():
        c = plat.get(i) or {}
        basis = {'per_call': 'call', 'per_success': 'success', 'per_result': 'result',
                 'free': 'free'}.get(e['cost_type'])
        extra = {k: c[k] for k in ('confidence', 'source', 'source_url', 'checked', 'reported_charge',
                                   'usd_min', 'usd_default', 'rate_usd', 'rate_usd_min', 'rate_unit',
                                   'display_usd', 'display_unit', 'call_fee', 'worst_case', 'reserve') if k in c}
        if 'fallback' in c or 'table' in c:
            # Treg's usd here is the hold: the most one call can be charged
            # (e.g. limit x rate at the vendor's largest limit), not a unit price.
            extra['usd_is_hold'] = True
        if e.get('cost_varies'):
            extra['varies'] = e['cost_varies']
        if e['kind'] == 'routed':
            extra['routed'] = True          # Treg picks among providers per call
        if e['cost_type'] is None:
            out[i] = rec('not_listed', note=e.get('cost_note'), source='treg', extra=extra)
        elif e['cost_type'] == 'free':
            out[i] = rec('free', 0, 'USD', 'free', e.get('cost_unit'), e.get('cost_per'), 0.0, 'free',
                         e.get('cost_note'), 'treg', extra)
        elif e['cost_usd'] is None:
            out[i] = rec('not_listed', basis=basis, unit=e.get('cost_unit'), note=e.get('cost_note'),
                         source='treg', extra=extra)
        else:
            amount, cur = (c['value'], c['currency']) if c.get('value') is not None else (e['cost_usd'], 'USD')
            out[i] = rec('priced', amount, cur, basis, e.get('cost_unit'), e.get('cost_per'), e['cost_usd'],
                         'variable' if e.get('cost_varies') else 'fixed', e.get('cost_note'), 'treg', extra)
    return out


# ---------------------------------------------------------- Orthogonal
def orthogonal_prices():
    d = json.load(open(os.path.join(CACHE, 'orthogonal-mono-openapi.json')))
    quotes = json.load(open(os.path.join(HERE, 'orthogonal_quotes.json')))['quotes']
    out = {}
    for path, p in d['paths'].items():
        for method, op in p.items():
            if not isinstance(op, dict) or 'operationId' not in op:
                continue
            pi = op.get('x-payment-info')
            if not pi:
                out[op['operationId']] = rec('not_listed', source='orthogonal x-payment-info')
                continue
            rails = sorted({f"{o.get('method')}:{o.get('rail')}" for o in pi.get('offers', [])})
            price = pi.get('price')
            if price == 'dynamic':
                q = quotes.get(f"{method.upper()} {path}") or {}
                out[op['operationId']] = orthogonal_quoted(q, rails)
            else:
                # USDC is a dollar stablecoin, so the published price is the USD figure.
                out[op['operationId']] = rec('free' if price == 0 else 'priced', price, 'USDC', 'call',
                                             'call', 1, float(price), 'fixed', None,
                                             'orthogonal x-payment-info', {'rails': rails})
    return out


def orthogonal_quoted(q, rails):
    """A dynamic price, read from the 402 challenge of an unpaid request
    (step3/orthogonal_quotes.json). amount is per `basis`; extra.quote_usd is
    what the example request itself was quoted."""
    extra = {'rails': rails, 'quote_model': q.get('model'), 'quote_evidence': q.get('evidence'),
             'quote_usd': q.get('quote_usd'), 'quote_request': q.get('request')}
    for k in ('size_test', 'bulk_test', 'base_usd'):
        if k in q:
            extra[k] = q[k]
    m, src = q.get('model'), 'orthogonal 402 quote'
    if m in (None, 'unpriced_request', 'no_payment_offered'):
        return rec('dynamic', currency='USDC', basis='call', unit='call', pricing='dynamic', source=src,
                   note='Price is set in the 402 challenge for each request; no quote was obtained.', extra=extra)
    if m == 'per_call':
        amt, basis, unit = q['quote_usd'], 'call', 'call'
    elif m in ('per_requested_result', 'base_plus_per_result', 'stepped_by_result_count'):
        amt, basis, unit = q['usd_per_unit'], 'result', 'requested result'
    elif m in ('per_input_item', 'base_plus_per_input_item'):
        amt, basis, unit = q['usd_per_unit'], 'unit', 'input item'
    else:   # depends_on_request, per_call_untested: only the example request's quote is known
        amt, basis, unit = q['quote_usd'], 'call', 'call'
    return rec('free' if amt == 0 else 'priced', amt, 'USDC', basis, unit, 1, float(amt), 'quoted', None, src, extra)


# ---------------------------------------------------------- Alexandria
def alexandria_prices():
    out = {}
    for f in glob.glob(os.path.join(CACHE, 'schemas', 'alex-openapi', '*.json')):
        slug = os.path.basename(f)[:-5]
        d = json.load(open(f))
        if 'error' in d:
            continue
        for c in d.get('x-firecrawl-capabilities', []):
            k = f"{slug}#{c['key']}"
            b = c.get('billing') or {}
            extra = {}
            if b.get('maxCredits') is not None:
                extra['max_credits'] = b['maxCredits']
            if c.get('credits_per_call') is not None:
                v, basis, unit = c['credits_per_call'], 'call', 'call'
            elif c.get('credits_per_unit') is not None:
                v, basis, unit = c['credits_per_unit'], 'unit', b.get('unitLabel')
            elif c.get('credits_per_record') is not None:
                v, basis, unit = c['credits_per_record'], 'record', 'record'
            else:
                out[k] = rec('not_listed', source='alexandria openapi', extra=extra)
                continue
            # The structured number is what Firecrawl's find-tools also reports
            # (checked on Apollo, 2026-12-10). Prose sometimes states another
            # amount ("billed 30 Firecrawl credits" beside creditsCost 11): flag it.
            text = ' '.join([c.get('description') or '', c.get('agent_instructions') or '',
                             b.get('description') or ''])
            said = sorted({int(n.replace(',', '')) for n in
                           re.findall(r'(\d[\d,]*)\s+Firecrawl credits?', text)} - {v})
            if said:
                extra['text_states_credits'] = said
            out[k] = rec('free' if v == 0 else 'priced', v, 'firecrawl_credit', basis, unit, 1, None,
                         'fixed' if basis == 'call' else 'variable', b.get('description'),
                         'alexandria openapi', extra)
    # Providers with no OpenAPI file: Firecrawl find-tools publishes the same
    # credit price (creditsCost, perRecord); snapshot fetched free 2026-12-10.
    ft = json.load(open(os.path.join(HERE, 'alexandria_findtools_prices.json')))['providers']
    for slug, caps in ft.items():
        for cap, c in caps.items():
            k = f"{slug}#{cap}"
            if k in out:
                continue
            v = c['creditsCost']
            b = c.get('billing') or {}
            basis, unit = ('record', 'record') if c.get('perRecord') else \
                (('unit', b['unitLabel']) if b.get('unitLabel') else ('call', 'call'))
            extra = {'max_credits': b['maxCredits']} if b.get('maxCredits') is not None else {}
            out[k] = rec('free' if v == 0 else 'priced', v, 'firecrawl_credit', basis, unit, 1, None,
                         'fixed' if basis == 'call' else 'variable', None, 'firecrawl find-tools', extra)
    return out


# --------------------------------------------------------------- Monid
def monid_names():
    """step0 Monid row id -> hosted name `<provider>#<endpoint>`.

    Monid's rule (shared/core/schema/endpoint/def.ts in the connector repo):
    the public endpoint is the `endpoint` field, else `request.path` with
    trailing slashes stripped. Folder names are organizational only."""
    out = {}
    for line in open(os.path.join(STEP0, 'endpoints.jsonl')):
        r = json.loads(line)
        if r['catalog'] != 'monid':
            continue
        t = open(os.path.join(CACHE, 'monid', 'connectors', r['source_file'])).read()
        m = re.search(r'^\s*endpoint:\s*["\']([^"\']+)["\']', t, re.M)
        if m:
            name = m.group(1)
        else:
            m = re.search(r'request:\s*\{.*?\bpath:\s*["\'`]([^"\'`]+)["\'`]', t, re.S)
            name = (m.group(1).rstrip('/') or '/') if m else None
        out[r['endpoint_id']] = f"{r['source']}#{name}" if name else None
    return out


def monid_snapshot(*inspect_dirs):
    """Compact raw `monid inspect -j` outputs (free reads) into step3/monid_hosted.json,
    keyed by `<provider>#<endpoint>` as the hosted catalog returned them."""
    snap = {}
    for d in inspect_dirs:
        for f in glob.glob(os.path.join(d, '*.json')):
            try:
                x = json.load(open(f))
            except Exception:
                continue
            if isinstance(x, dict) and x.get('provider') and x.get('endpoint'):
                snap[f"{x['provider']}#{x['endpoint']}"] = {'price': x.get('price'), 'tags': x.get('tags')}
    want = {n for n in monid_names().values() if n}
    # names Monid now sells under another provider or endpoint name (monid_renames.json)
    renames = json.load(open(os.path.join(HERE, 'monid_renames.json')))
    for n, hosted in renames['renamed'].items():
        if n in want and hosted in snap:
            snap[n] = {**snap[hosted], 'hosted_as': hosted}
    for n in want - set(snap):
        snap[n] = {'error': 'monid inspect: not found', **({'note': renames['not_hosted'][n]} if renames['not_hosted'].get(n) else {})}
    json.dump({k: snap[k] for k in sorted(snap) if k in want}, open(os.path.join(HERE, 'monid_hosted.json'), 'w'),
              indent=1, sort_keys=True)
    print('monid snapshot:', len(want), 'endpoints,',
          sum(1 for k in want if snap[k].get('price')), 'with a hosted price')


def monid_basis(p):
    t = p.get('type')
    if t == 'PER_CALL':
        return 'call', 'call', 1
    if t == 'PER_RESULT':
        return 'result', 'result', 1
    if t == 'PER_UNIT':
        return 'unit', p.get('unit'), p.get('per', 1)
    return None, None, None


def monid_prices():
    # Repo amounts in vendor units, from the earlier compile. Its ids equal the
    # step0 ids for 342 rows; the rest match on the declared endpoint name.
    repo = json.load(open(os.path.join(CACHE, 'monid-endpoints.json')))['endpoints']
    by_id = {e['id']: e for e in repo}
    by_name = {f"{e['provider']}#{e['endpoint']}": e for e in repo}
    snap = json.load(open(os.path.join(HERE, 'monid_hosted.json')))
    out = {}
    for row_id, name in monid_names().items():
        e = by_id.get(row_id) or by_name.get(name) or {}
        vendor = {'usage_kind': e.get('usage_kind'), 'amounts': e.get('amounts'), 'credit': e.get('credit')}
        h = snap.get(name, {})
        p = h.get('price') or {}
        if not p:
            out[row_id] = rec('not_listed', source='monid hosted inspect', note=h.get('note') or h.get('error'),
                              extra={'hosted_name': name, 'vendor_units': vendor})
            continue
        t = p.get('type')
        amt = (p.get('amount') or {}).get('value')
        cur = (p.get('amount') or {}).get('currency')
        extra = {'hosted_name': h.get('hosted_as') or name, 'type': t, 'tags': h.get('tags'), 'vendor_units': vendor}
        if h.get('hosted_as'):
            extra['repo_name'] = name
        if p.get('flatFee'):
            extra['flat_fee'] = p['flatFee'].get('value')
        if t in ('TIERED', 'PER_UNIT_MATRIX'):
            extra['detail'] = {k: p[k] for k in ('default', 'tiers', 'selectors', 'variants') if k in p}
            head = p.get('default') or next((x['price'] for x in p.get('tiers', []) if x.get('role') == 'primary'), {})
            basis, unit, perq = monid_basis(head)
            pricing = 'tiered'
        else:
            basis, unit, perq = monid_basis(p)
            pricing = 'fixed'
        status = 'free' if (t == 'FREE' or amt == 0) else 'priced'
        note = '; '.join(p.get('notes') or []) or None
        out[row_id] = rec(status, amt, cur, basis, unit, perq, amt if cur == 'USD' else None, pricing, note,
                          'monid hosted inspect', extra)
    return out


# ----------------------------------------------------------- normalize
# One Firecrawl credit in dollars. Alexandria's own billing notes convert a
# vendor's dollar cost at 1,000 credits per dollar ("Firecrawl credits are that
# USD price times 1,000"), and Firecrawl's Standard plan billed monthly is $99
# for 100,000 credits ($0.00099). Plan range, from firecrawl.dev/pricing
# (effective 2026-09-04): Scale billed yearly $0.000599 to a Hobby top-up $0.005.
FIRECRAWL_USD_PER_CREDIT = 0.001
FIRECRAWL_USD_RANGE = (0.000599, 0.005)

VENDOR_UNITS = {'credit', 'api_unit', 'analysis_unit', 'index_item_unit', 'lookup_credit', 'unit'}
CALL_WORDS = ('call', 'request', 'lookup', 'enrich', 'reveal', 'verification', 'task', 'query', 'search',
              'result set', 'overview', 'analysis')
ITEM_WORDS = ('result', 'record', 'row', 'page', 'post', 'user', 'review', 'keyword', 'domain', 'employee',
              'ad', 'item', 'target', 'image', 'follower', 'compan', 'person', 'people', 'email', 'profile',
              'listing', 'video', 'job', 'lead', 'creator', 'referrer', 'competitor', 'backlink', 'metric',
              'channel', 'advertiser', 'announcement', 'product', 'clip')
SUCCESS_WORDS = ('found', 'successful', 'nonempty', 'non-empty', 'matched', 'completed', 'finished',
                 'with data', 'returned')


def unit_class(label):
    """call: one charge per request. item: per thing returned (result, record,
    row, page...). input: per input size (characters, bytes, tokens). time: per
    second or minute. vendor_unit: a vendor credit or step whose count per call
    is not stated."""
    l = (label or 'call').lower().strip()
    if l == 'call':
        return 'call'
    if l.endswith('credit') or l in VENDOR_UNITS or 'step' in l:
        return 'vendor_unit'
    if any(w in l for w in ('character', 'byte', 'token', 'subquery', 'word')):
        return 'input'
    if any(w in l for w in ('second', 'minute', 'hour')):
        return 'time'
    if l.startswith('matched '):
        return 'call'          # one charge per successful single lookup ("matched person")
    if ('returned' in l or 'found' in l or ' plus ' in l) and 'call' not in l:
        return 'item'
    if any(w in l for w in CALL_WORDS):
        return 'call'
    if any(w in l for w in ITEM_WORDS):
        return 'item'
    return 'vendor_unit'


def r6(x):
    return None if x is None else round(x, 8)


def normalize(row):
    """Dollar figures on one footing. usd_per_unit is the dollars for one billed
    unit; usd_min_call is the cheapest successful call (one call, or one unit
    plus any fixed fee); rank_ready means the price is per call, so listings
    can be ranked on it without assuming how many items a call returns."""
    st, cat, ex = row['status'], row['catalog'], row['extra']
    if st == 'free':
        return {'usd_per_unit': 0.0, 'unit': row['unit'] or 'call', 'unit_class': 'call', 'charged_on': None,
                'usd_min_call': 0.0, 'usd_typical_call': None, 'usd_max_call': None, 'usd_from': 'catalog',
                'rank_ready': True}
    if st != 'priced':
        return None
    unit, charged_on, typical, maxc, fixed_fee = row['unit'], None, None, None, 0.0
    if cat == 'treg':
        usd_from = 'treg usd'
        per_unit = row['usd']
        if ex.get('rate_usd') is not None:
            per_unit, unit = ex['rate_usd'], ex.get('rate_unit') or unit
        elif ex.get('display_usd') is not None:
            per_unit, unit = ex['display_usd'], ex.get('display_unit') or unit
        elif ex.get('usd_is_hold'):
            per_unit = ex.get('usd_min')
        cls = unit_class(unit)
        if cls == 'vendor_unit' and row['basis'] in ('call', 'success') and (unit or '').lower() in VENDOR_UNITS:
            cls = 'call'        # Treg prices a vendor-unit route per call (Majestic: 1,000 units = $0.004 a call)
        charged_on = {'call': 'every_call', 'success': 'success_only'}.get(row['basis'])
        fixed_fee = ex.get('call_fee') or 0.0
        typical = ex.get('usd_default')
        if typical is None and cls == 'item' and per_unit is not None:
            dflt = next((v.get('default', {}).get('value') for v in (ex.get('reserve') or {}).values()
                         if isinstance(v, dict)), None)
            typical = per_unit * dflt + fixed_fee if isinstance(dflt, (int, float)) else None
        maxc = row['usd'] if ex.get('usd_is_hold') else None
        min_call = ex.get('usd_min') if ex.get('usd_min') is not None else \
            (per_unit + fixed_fee if per_unit is not None and cls in ('call', 'item', 'vendor_unit') else None)
    elif cat == 'orthogonal':
        usd_from, per_unit, cls, charged_on = 'orthogonal usdc', row['usd'], 'call', 'every_call'
        min_call = per_unit
        m = ex.get('quote_model')
        if m:
            usd_from = 'orthogonal 402 quote'
            test = (ex.get('size_test') or ex.get('bulk_test') or {}).get('quotes') or {}
            if m in ('depends_on_request', 'per_call_untested'):
                per_unit, min_call, typical = None, None, ex['quote_usd']
            elif m != 'per_call':
                cls, min_call, typical = 'item', test.get('1'), ex['quote_usd']
    elif cat == 'alexandria':
        usd_from = f'firecrawl_credit@{FIRECRAWL_USD_PER_CREDIT}'
        per_unit = row['amount'] * FIRECRAWL_USD_PER_CREDIT
        cls = unit_class(unit)
        if row['basis'] == 'record':
            cls = 'item'
        if any(w in (unit or '').lower() for w in SUCCESS_WORDS):
            charged_on = 'success_only'
        if ex.get('max_credits') is not None:
            maxc = ex['max_credits'] * FIRECRAWL_USD_PER_CREDIT
        min_call = per_unit if cls in ('call', 'item', 'vendor_unit') else None
    else:  # monid
        usd_from = 'monid usd'
        perq = row['per_quantity'] or 1
        per_unit = row['amount'] / perq if row['amount'] is not None and row['basis'] == 'unit' else row['amount']
        cls = unit_class(unit) if row['basis'] else None
        fixed_fee = ex.get('flat_fee') or 0.0
        if row['pricing'] == 'tiered':
            # Monid's headline amount already adds the fixed fees and one primary unit
            # (Google Scholar: $0.00001 start + $0.005 setup + $0.014554 a page = $0.019564).
            min_call = row['amount'] if cls in ('call', 'item') else None
            alts = [v['price']['amount']['value'] for v in (ex.get('detail') or {}).get('variants', [])
                    if (v.get('price') or {}).get('amount')]
            maxc = max(alts) if alts else None
        else:
            min_call = per_unit + fixed_fee if per_unit is not None and cls in ('call', 'item') else None
    return {'usd_per_unit': r6(per_unit), 'unit': unit, 'unit_class': cls, 'charged_on': charged_on,
            'usd_min_call': r6(min_call), 'usd_typical_call': r6(typical), 'usd_max_call': r6(maxc),
            'usd_from': usd_from, 'rank_ready': cls == 'call' and min_call is not None}


# ---------------------------------------------------------------- main
def main():
    by_cat = {'treg': treg_prices(), 'orthogonal': orthogonal_prices(),
              'alexandria': alexandria_prices(), 'monid': monid_prices()}
    stats = collections.defaultdict(collections.Counter)
    with open(os.path.join(HERE, 'prices.jsonl'), 'w') as f:
        for line in open(os.path.join(STEP0, 'endpoints.jsonl')):
            r = json.loads(line)
            p = by_cat[r['catalog']].get(r['endpoint_id'])
            if p is None:
                p = rec('not_listed', note='no price in the downloaded catalog files for this row',
                        source=None)
            row = {'catalog': r['catalog'], 'endpoint_id': r['endpoint_id'], 'path': r['path']}
            row.update(p)
            row['norm'] = n = normalize(row)
            s = stats[r['catalog']]
            if n:
                s['norm:' + str(n['unit_class'])] += 1
                s['norm_min_call'] += n['usd_min_call'] is not None
                s['norm_rank_ready'] += n['rank_ready']
            s['rows'] += 1
            s[p['status']] += 1
            if p['usd'] is not None:
                s['with_usd'] += 1
            s['basis:' + str(p['basis'])] += 1
            if p['extra'].get('text_states_credits'):
                s['text_states_other_credits'] += 1
            s['currency:' + str(p['currency'])] += 1
            f.write(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n')
    summary = {c: dict(sorted(s.items())) for c, s in stats.items()}
    summary['firecrawl_usd_per_credit'] = FIRECRAWL_USD_PER_CREDIT
    summary['firecrawl_usd_per_credit_range'] = list(FIRECRAWL_USD_RANGE)
    summary['notes'] = [
        'amount, currency, basis, unit and per_quantity are the price as the catalog published it. '
        'usd is a dollar figure the catalog itself states (Treg usd, Orthogonal USDC, Monid USD); '
        'null for Alexandria.',
        'norm puts every priced row in dollars. usd_per_unit: one billed unit. usd_min_call: the '
        'cheapest successful call (one call, or one unit plus any fixed fee). usd_typical_call: '
        "the catalog's default-size call where it states one. usd_max_call: the stated cap or hold. "
        'rank_ready: billed per call, so listings rank on usd_min_call without assuming how many '
        'items a call returns.',
        'Alexandria credits are converted at firecrawl_usd_per_credit: Alexandria\'s own notes price '
        'vendor dollars at 1,000 credits per dollar, and Firecrawl Standard billed monthly is $99 '
        'for 100,000 credits. A buyer pays between the two ends of firecrawl_usd_per_credit_range '
        'depending on plan (firecrawl.dev/pricing, effective 2026-09-04).',
        'Treg usd is a hold, not a unit price, where its cost object has a table or fallback '
        '(extra.usd_is_hold); norm then uses usd_min, usd_default and the rate instead.',
        'Alexandria amount is the structured credit price; find-tools reports the same number. '
        'text_states_other_credits counts rows whose prose names a different amount.',
        'Orthogonal dynamic prices come from unpaid requests to their x402 URLs (orthogonal_quotes.json): '
        'the 402 challenge states the amount, and re-quoting at different sizes shows whether it is per '
        'call, per requested result, or per input sent (extra.quote_model). No payment was made.',
        'Alexandria rows for the 40 providers with no OpenAPI file are priced from Firecrawl '
        'find-tools (alexandria_findtools_prices.json, fetched free 2026-12-10).',
    ]
    json.dump(summary, open(os.path.join(HERE, 'summary.json'), 'w'), indent=2, ensure_ascii=False)
    print(json.dumps({c: {k: v for k, v in s.items() if not k.startswith(('basis:', 'currency:'))}
                      for c, s in stats.items()}))


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == '--monid-snapshot':
        monid_snapshot(*sys.argv[2:])
    elif len(sys.argv) == 2 and sys.argv[1] == '--monid-names':
        # step0 row id -> the name `monid run -e` takes, so ingest needs no connector clone
        names = monid_names()
        json.dump({k: names[k] for k in sorted(names)}, open(os.path.join(HERE, 'monid_names.json'), 'w'),
                  indent=1, sort_keys=True)
        print('monid names:', len(names), 'rows,', sum(1 for v in names.values() if v), 'named')
    else:
        main()
