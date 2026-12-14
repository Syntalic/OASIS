"""Free reads only: `monid inspect` and `monid discover`. For each Monid name the hosted catalog did not
know, try the provider's current slug, then the provider's hosted endpoint whose name matches."""
import json, subprocess, re, collections, os, sys
os.environ['NO_COLOR'] = '1'
OUT = sys.argv[1]; os.makedirs(OUT, exist_ok=True)
RENAMES = {'contextdev': 'context.dev', 'magic-hour': 'magichour', 'outbound-dev': 'outbound.dev'}
h = json.load(open('.oasis-research/step3/monid_hosted.json'))
errs = sorted(k for k, v in h.items() if v.get('error'))

def inspect(p, e):
    r = subprocess.run(['monid', 'inspect', '-p', p, '-e', e, '-j'], capture_output=True, text=True, timeout=60)
    try:
        x = json.loads(r.stdout)
        return x if isinstance(x, dict) and x.get('provider') and x.get('endpoint') else None
    except Exception:
        return None

toks = lambda s: {t for t in re.split(r'[^a-z0-9]+', s.lower()) if t and t not in ('v1', 'v2', 'api')}
hosted_eps = {}
def provider_endpoints(p, words):
    key = (p, words)
    if key in hosted_eps: return hosted_eps[key]
    r = subprocess.run(['monid', 'discover', '-q', f"{p} {words}", '-l', '50', '-u', '-j'], capture_output=True, text=True, timeout=60)
    try: res = json.loads(r.stdout).get('results', [])
    except Exception: res = []
    hosted_eps[key] = sorted({x['endpoint'] for x in res if x['provider'] == p})
    return hosted_eps[key]

result = {}
for name in errs:
    p, e = name.split('#', 1)
    p2 = RENAMES.get(p, p)
    x = inspect(p2, e)
    how = 'renamed provider' if x and p2 != p else ('same name' if x else None)
    if not x:
        words = ' '.join(sorted(toks(e)))
        cands = provider_endpoints(p2, words)
        scored = sorted(((len(toks(c) & toks(e)) / max(1, len(toks(c) | toks(e))), c) for c in cands), reverse=True)
        if scored and scored[0][0] >= 0.5 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
            x = inspect(p2, scored[0][1]); how = f"matched endpoint (jaccard {scored[0][0]:.2f})" if x else None
        result[name] = {'tried': p2, 'nearest': scored[:3]}
    if x:
        json.dump(x, open(os.path.join(OUT, re.sub(r'[^A-Za-z0-9._-]', '_', name) + '.json'), 'w'), indent=1)
        result[name] = {'hosted_as': f"{x['provider']}#{x['endpoint']}", 'how': how, 'price': x.get('price'), 'tags': x.get('tags')}
    print(name, '->', result[name].get('hosted_as') or ('NOT HOSTED; nearest ' + str(result[name]['nearest'][:2])), result[name].get('how', ''), flush=True)
json.dump(result, open(os.path.join(OUT, '_result.json'), 'w'), indent=1)
print('found', sum(1 for v in result.values() if v.get('hosted_as')), 'of', len(result))
