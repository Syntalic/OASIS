# Rebuilds the Alexandria input_schema and output_example cells in endpoints.jsonl
# from one provider file at https://alexandria.firecrawl.dev/agents/providers/{slug}/openapi.json.
# Checked on 2026-12-09: it reproduces all 8,582 cells of the first pass exactly.
# Usage: extract(json.load(open(path)), slug) -> {capability: (input_schema, output_example)}
import json

def is_shell(o):
    """True when an example has no scalar leaf: only nested empty objects/lists."""
    if isinstance(o, dict):
        return all(is_shell(v) for v in o.values())
    if isinstance(o, list):
        return all(is_shell(v) for v in o)
    return False

def branches(doc):
    post = doc['paths']['/v2/scrape']['post']
    alt = post['requestBody']['content']['application/json']['schema']['properties']['alexandria']
    out = {}
    for b in alt.get('oneOf', [alt]):
        out[b['properties']['capability']['const']] = b
    return out

def extract(doc, provider):
    br = branches(doc)
    alt = doc['paths']['/v2/scrape']['post']['requestBody']['content']['application/json']['schema']['properties']['alexandria']
    single = 'oneOf' not in alt
    cells = {}
    for c in doc.get('x-firecrawl-capabilities', []):
        key = c['key']
        b = br.get(key, {})
        if single:
            # Single-capability file (no oneOf): the first pass took the
            # request_fields example strings as-is.
            opts = {f['name']: f['example'] for f in c.get('request_fields') or [] if 'example' in f}
        else:
            # oneOf file: typed examples from the capability's branch,
            # only for properties that carry an example.
            props = b.get('properties', {}).get('options', {}).get('properties', {})
            opts = {n: p['example'] for n, p in props.items() if 'example' in p}
        call = {'provider': provider, 'capability': key, 'options': opts}
        inp = {'kind': 'field_list', 'from': 'alexandria openapi',
               'schema': {'call': call, 'request_fields': c.get('request_fields')}}
        ex = c.get('response_example')
        outx = None
        if ex is not None:
            outx = {'kind': 'example', 'from': 'alexandria openapi', 'body': ex}
            if is_shell(ex):
                outx['shell'] = True
        cells[key] = (inp, outx)
    return cells
