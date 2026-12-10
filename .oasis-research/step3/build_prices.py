"""Attach each catalog's published price to every row of step0/endpoints.jsonl.

One line per row, same order, joined on (catalog, endpoint_id, path). Each
price is kept as the catalog published it: the number, its currency, and
what it is charged per. `usd` is set only where the catalog itself states a
dollar figure (Treg's usd, Orthogonal's USDC price, Monid's hosted USD
price). Nothing is converted here: Firecrawl credits, vendor credits and
CNY stay in their own unit until someone decides a rate.

Inputs:
  step0/endpoints.jsonl
  /tmp/oasis-sources/treg-endpoints.json, treg-platforms/*.json
  /tmp/oasis-sources/orthogonal-mono-openapi.json
  /tmp/oasis-sources/schemas/alex-openapi/*.json
  /tmp/oasis-sources/monid-endpoints.json (repo amounts in vendor units)
  step3/monid_hosted.json (snapshot of free `monid inspect -j` reads;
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
                                   'call_fee', 'worst_case') if k in c}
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
    out = {}
    for p in d['paths'].values():
        for op in p.values():
            if not isinstance(op, dict) or 'operationId' not in op:
                continue
            pi = op.get('x-payment-info')
            if not pi:
                out[op['operationId']] = rec('not_listed', source='orthogonal x-payment-info')
                continue
            rails = sorted({f"{o.get('method')}:{o.get('rail')}" for o in pi.get('offers', [])})
            price = pi.get('price')
            if price == 'dynamic':
                out[op['operationId']] = rec('dynamic', currency='USDC', basis='call', unit='call',
                                             pricing='dynamic', source='orthogonal x-payment-info',
                                             note='Price is set in the 402 challenge for each request.',
                                             extra={'rails': rails})
            else:
                # USDC is a dollar stablecoin, so the published price is the USD figure.
                out[op['operationId']] = rec('free' if price == 0 else 'priced', price, 'USDC', 'call',
                                             'call', 1, float(price), 'fixed', None,
                                             'orthogonal x-payment-info', {'rails': rails})
    return out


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
    for n in want - set(snap):
        snap[n] = {'error': 'monid inspect: not found'}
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
            out[row_id] = rec('not_listed', source='monid hosted inspect', note=h.get('error'),
                              extra={'hosted_name': name, 'vendor_units': vendor})
            continue
        t = p.get('type')
        amt = (p.get('amount') or {}).get('value')
        cur = (p.get('amount') or {}).get('currency')
        extra = {'hosted_name': name, 'type': t, 'tags': h.get('tags'), 'vendor_units': vendor}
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
            s = stats[r['catalog']]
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
    summary['notes'] = [
        'usd is a dollar figure the catalog published: Treg usd (its own conversion of vendor '
        'credits and CNY), Orthogonal USDC (a dollar stablecoin), Monid hosted USD. It is null '
        'for Alexandria, which prices in Firecrawl credits.',
        'basis says what one charge buys: call, success (a call billed only when it returns), '
        'result, record, or unit (a vendor unit named in `unit`). Prices on different bases '
        'are not comparable without knowing how many results a call returns.',
        'Alexandria amount is the structured credit price, which Firecrawl find-tools also '
        'reports. text_states_other_credits counts rows whose own prose names a different credit '
        'amount; extra.text_states_credits lists it.',
        'Orthogonal dynamic prices are set in the 402 challenge per request; the paid URLs were not called.',
        'Alexandria rows for the 40 providers with no OpenAPI file have no price here. Firecrawl '
        'find-tools with includeCosts publishes one for free; it was not fetched.',
    ]
    json.dump(summary, open(os.path.join(HERE, 'summary.json'), 'w'), indent=2, ensure_ascii=False)
    print(json.dumps({c: {k: v for k, v in s.items() if not k.startswith(('basis:', 'currency:'))}
                      for c, s in stats.items()}, indent=1))


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == '--monid-snapshot':
        monid_snapshot(*sys.argv[2:])
    else:
        main()
