"""Apply the free re-inspect results to step3/monid_hosted.json under a strict rule:
renamed provider with the same endpoint; or the provider's hosted endpoint whose name is close
(token Jaccard >= 0.67) AND has the same HTTP method; Kling models by an explicit rule
(text-to-video/<m> -> /v1/video/<m>-t2v, image-to-video/<m> -> /v1/video/<m>-i2v)."""
import json, os, re, subprocess, sys
os.environ['NO_COLOR'] = '1'
D = sys.argv[1]
res = json.load(open(os.path.join(D, '_result.json')))
names = json.load(open('.oasis-research/step3/monid_names.json'))
method_of = {}
for l in open('.oasis-research/step0/endpoints.jsonl'):
    r = json.loads(l)
    if r['catalog'] == 'monid':
        n = names.get(r['endpoint_id'])
        if n: method_of[n] = str(r.get('method') or 'POST').upper()
def inspect(p, e):
    out = subprocess.run(['monid', 'inspect', '-p', p, '-e', e, '-j'], capture_output=True, text=True, timeout=60).stdout
    try:
        x = json.loads(out); return x if x.get('provider') else None
    except Exception: return None
hosted = json.load(open('.oasis-research/step3/monid_hosted.json'))
acc, rej = {}, {}
for name, r in res.items():
    p, e = name.split('#', 1)
    x = None
    if r.get('hosted_as'):
        f = os.path.join(D, re.sub(r'[^A-Za-z0-9._-]', '_', name) + '.json')
        x = json.load(open(f))
        how = r['how']
        if how.startswith('matched'):
            j = float(re.search(r'jaccard ([0-9.]+)', how).group(1))
            if j < 0.67 or x.get('method', '').upper() != method_of.get(name):
                rej[name] = f"nearest hosted {x['provider']}#{x['endpoint']} ({x.get('method')}, jaccard {j:.2f}) is not the same call"; x = None
    m = re.match(r'^/(text|image)-to-video/(.+)$', e)
    if not x and p == 'kling' and m:
        x = inspect('kling', f"/v1/video/{m.group(2)}-{'t2v' if m.group(1) == 'text' else 'i2v'}")
        if x: rej.pop(name, None)
    if x:
        acc[name] = x
        hosted[name] = {'price': x.get('price'), 'tags': x.get('tags'), 'hosted_as': f"{x['provider']}#{x['endpoint']}", 'checked': '2026-12-13'}
    else:
        rej.setdefault(name, 'not in the hosted catalog under this or a renamed provider')
        hosted[name] = {'error': 'monid inspect: not found', 'checked': '2026-12-13', 'note': rej[name]}
json.dump({k: hosted[k] for k in sorted(hosted)}, open('.oasis-research/step3/monid_hosted.json', 'w'), indent=1, sort_keys=True)
print('now hosted:', len(acc), ' still not hosted:', len(rej))
for k, v in sorted(acc.items()): print('  ', k, '->', v['provider'] + '#' + v['endpoint'])
print('rejected:'); [print('  ', k, '|', v) for k, v in sorted(rej.items())]
