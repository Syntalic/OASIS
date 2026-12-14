"""Response shapes for Monid endpoints, from the test fixtures in Monid's public connector repo.

A fixture is a recorded (or, when its name or description says so, synthetic) exchange with
the vendor: {name, description, calls: [{req, res: {status, body}}]}. Monid passes the
vendor's body through, so the last 2xx body of a fixture is what a caller gets back.

Fixtures belong to an endpoint when they sit in its own fixtures folder, or when they sit in
the connector's shared fixtures folder and the endpoint's test names them. Fixtures whose
name marks a failure (error, rejected, miss, empty ...) and bodies with no content are left
out. The kept bodies are reduced to a skeleton: each leaf becomes its type, and a list keeps
one element that merges the shapes of its first 20.

Input:  /tmp/oasis-sources/monid (a clone of the public connector repo), step0/endpoints.jsonl
Output: step6/monid_fixtures.json  {endpoint_id: {fixtures: [...], synthetic: bool, skeleton}}
"""
import glob, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
REPO = '/tmp/oasis-sources/monid/connectors'
FAIL = re.compile(r'error|fail|reject|invalid|miss|empty|zero|timeout|unauth|forbidden|not-?found|denied|'
                  r'insufficient|blocked|lagging|rate-?limit|quota|bad-|malformed|cancel|abort|refus', re.I)


def leaf(v):
    if v is None:
        return 'null'
    if isinstance(v, bool):
        return 'bool'
    if isinstance(v, (int, float)):
        return 'num'
    return 'str'


def merge(a, b):
    if a is None:
        return b
    if b is None:
        return a
    if isinstance(a, dict) and isinstance(b, dict):
        out = dict(a)
        for k, v in b.items():
            out[k] = merge(a.get(k), v)
        return out
    if isinstance(a, list) and isinstance(b, list):
        return [merge(a[0] if a else None, b[0] if b else None)] if (a or b) else []
    if a == 'null':
        return b
    return a


def skeleton(v, depth=0):
    if depth > 12:
        return 'deep'
    if isinstance(v, dict):
        return {k: skeleton(x, depth + 1) for k, x in v.items()}
    if isinstance(v, list):
        m = None
        for x in v[:20]:
            m = merge(m, skeleton(x, depth + 1))
        return [m] if m is not None else []
    return leaf(v)


def has_content(v):
    if isinstance(v, dict):
        return any(has_content(x) for x in v.values())
    if isinstance(v, list):
        return any(has_content(x) for x in v)
    return v not in (None, '', 0, False)


def final_body(fx):
    for c in reversed(fx.get('calls') or []):
        res = c.get('res') or {}
        st = res.get('status')
        if isinstance(st, int) and 200 <= st < 300 and has_content(res.get('body')):
            return res['body']
    return None


rows = [json.loads(l) for l in open(os.path.join(ROOT, 'step0', 'endpoints.jsonl'))]
monid = [r for r in rows if r['catalog'] == 'monid']
shared = {}
for f in glob.glob(f'{REPO}/*/fixtures/**/*.json', recursive=True):
    conn = os.path.relpath(f, REPO).split('/')[0]
    shared.setdefault(conn, []).append(f)

out, stats = {}, {'endpoints': len(monid), 'with_fixture': 0, 'with_success_fixture': 0, 'synthetic_only': 0,
                  'fixture_files_used': 0}
for r in monid:
    src = os.path.join(REPO, r['source_file'])
    d = os.path.dirname(src)
    conn = r['source_file'].split('/')[0]
    files = sorted(glob.glob(f'{d}/fixtures/**/*.json', recursive=True))
    test = os.path.join(d, 'endpoint.test.ts')
    if os.path.exists(test):
        t = open(test).read()
        for f in shared.get(conn, []):
            name = os.path.basename(f)[:-5]
            if re.search(r'(?<![A-Za-z0-9_-])' + re.escape(name) + r'(?![A-Za-z0-9_-])', t):
                files.append(f)
    if not files:
        continue
    stats['with_fixture'] += 1
    kept, skel, synth = [], None, []
    for f in sorted(set(files)):
        fx = json.load(open(f))
        name = fx.get('name') or os.path.basename(f)[:-5]
        if FAIL.search(os.path.basename(f)) or FAIL.search(str(name)):
            continue
        body = final_body(fx)
        if body is None:
            continue
        s = 'synthetic' in (os.path.basename(f) + ' ' + str(name) + ' ' + str(fx.get('description'))).lower()
        kept.append({'file': os.path.relpath(f, REPO), 'synthetic': s})
        synth.append(s)
        skel = merge(skel, skeleton(body))
    if kept:
        stats['with_success_fixture'] += 1
        stats['fixture_files_used'] += len(kept)
        stats['synthetic_only'] += all(synth)
        out[r['endpoint_id']] = {'fixtures': kept, 'synthetic': all(synth), 'skeleton': skel}

json.dump(out, open(os.path.join(HERE, 'monid_fixtures.json'), 'w'), sort_keys=True, separators=(',', ':'))
print(json.dumps(stats))
