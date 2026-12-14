"""Step 8 helper: stream an OASIS dist/index.json (173 MB) and keep, per endpoint, the fields the
cross-check in map_intents.py needs: origin, method, path, provider, price and bound intents.

Usage: uv run --with ijson python extract_index.py <dist/index.json> <out.json>
The run on 2026-12-10 read the local build in the main checkout (built 2026-10-14, 54,449 endpoints,
16,372 bound) and wrote the output to the session scratchpad; the output is not committed.
"""
import ijson, json, sys, collections
out = []
with open(sys.argv[1], 'rb') as f:
    for e in ijson.items(f, 'endpoints.item'):
        pay = e.get('payment')
        if isinstance(pay, str):
            try: pay = json.loads(pay)
            except Exception: pay = {}
        price = (pay or {}).get('price_usd')
        out.append({'id': e['id'], 'origin': e.get('origin'), 'method': e.get('method'), 'path': e.get('path'),
                    'provider': e.get('provider_fqn'), 'summary': (e.get('summary') or '')[:160],
                    'price_usd': float(price) if price not in (None, '') else None,
                    'capabilities': e.get('capabilities') or []})
json.dump(out, open(sys.argv[2], 'w'), default=float)
c = collections.Counter(x['origin'] for x in out if x['capabilities'])
print(len(out), sum(1 for x in out if x['capabilities']))
print(c.most_common(25))
print(json.dumps([x['capabilities'] for x in out if x['capabilities']][:3], default=float)[:600])
