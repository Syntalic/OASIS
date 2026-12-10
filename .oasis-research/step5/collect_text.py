"""Collect one short description per step 0 listing, for the text match in match_text.py.

  Treg        rollup name + summary (step5/treg_capabilities.json)
  Orthogonal  operation summary from mono.orthogonal.com/openapi.json, plus the path
  Monid       summary + description from the connector's endpoint.ts
  Alexandria  capability key + description + agent instructions from the provider OpenAPI file

Reads the /tmp/oasis-sources caches once and writes step5/listing_text.json, so later
runs do not need them. Text is cut to 400 characters (MiniLM reads about 256 tokens).
"""
import glob, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
CACHE = '/tmp/oasis-sources'
MAX = 400

rows = [json.loads(l) for l in open(os.path.join(ROOT, 'step0', 'endpoints.jsonl'))]
treg = json.load(open(os.path.join(HERE, 'treg_capabilities.json')))

orth = {}
o = json.load(open(os.path.join(CACHE, 'orthogonal-mono-openapi.json')))
for path, ops in o['paths'].items():
    for method, op in ops.items():
        if isinstance(op, dict):
            orth[(method.upper(), path)] = op.get('summary') or ''


def ts_string(src, field):
    """Value of `field: "a" + "b"` in a TypeScript object literal."""
    m = re.search(field + r'\s*:\s*((?:(?:"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|`[^`]*`)\s*\+?\s*)+)', src)
    if not m:
        return ''
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\'|`([^`]*)`', m.group(1))
    return ''.join(a or b or c for a, b, c in parts)


monid = {}
for r in rows:
    if r['catalog'] == 'monid' and r.get('source_file'):
        f = os.path.join(CACHE, 'monid', 'connectors', r['source_file'])
        if os.path.exists(f):
            src = open(f).read()
            monid[r['endpoint_id']] = ' '.join(x for x in (ts_string(src, 'summary'), ts_string(src, 'description')) if x)

alex = {}
for f in glob.glob(os.path.join(CACHE, 'schemas', 'alex-openapi', '*.json')):
    d = json.load(open(f))
    for c in d.get('x-firecrawl-capabilities', []) if 'error' not in d else []:
        alex[f"{os.path.basename(f)[:-5]}#{c['key']}"] = ' '.join(
            x for x in (c.get('description'), c.get('agent_instructions')) if x)

out = {}
for r in rows:
    c, eid = r['catalog'], r['endpoint_id']
    if c == 'treg':
        t = treg.get(eid, {})
        text = '. '.join(x for x in (t.get('name'), t.get('summary')) if x)
    elif c == 'orthogonal':
        segs = (r['path'] or '').split('/')
        text = f"{orth.get(((r['method'] or '').upper(), r['path']), '')} ({r['method']} /{'/'.join(segs[2:])})"
    elif c == 'monid':
        text = f"{eid.split('#', 1)[-1].replace('-', ' ')}. {monid.get(eid, '')}"
    else:
        text = f"{eid.split('#', 1)[1].replace('/', ' ').replace('-', ' ').replace('_', ' ')}. {alex.get(eid, '')}"
    out[f'{c}|{eid}'] = re.sub(r'\s+', ' ', text).strip()[:MAX]

json.dump(out, open(os.path.join(HERE, 'listing_text.json'), 'w'), indent=0, sort_keys=True, ensure_ascii=False)
empty = {c: sum(1 for k, v in out.items() if k.startswith(c + '|') and len(v) < 25) for c in ('treg', 'orthogonal', 'monid', 'alexandria')}
print(len(out), 'texts; nearly empty by catalog:', empty)
