"""Collect what each catalog says about each of its sources (vendors).

Reads step0/endpoints.jsonl and the fetch caches under /tmp/oasis-sources
(rebuildable, wiped on reboot) and writes step2/vendor_sources.json: one
record per (catalog, source) with its row count, display name, and the
web hosts the catalog published for it. The match step reads only that
file, so it can be rerun after the caches are gone.
"""
import collections, glob, json, os, re, sys
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
STEP0 = os.path.join(HERE, '..', 'step0')
CACHE = '/tmp/oasis-sources'

# Display names for the 40 Alexandria providers with no OpenAPI file, from
# the first line of /library/<category>/<slug>/README.md (free library shell,
# 2026-12-10).
ALEX_README_NAMES = {
    'adstransparency-google-com': 'Google Ads Transparency Center', 'airbnb-com': 'Airbnb',
    'amazon-com': 'Amazon US', 'amazon-in': 'Amazon India', 'autotrader-com': 'Autotrader',
    'bhphotovideo-com': 'B&H Photo Video', 'booking-com': 'Booking.com stays',
    'branding': 'Website Branding', 'cftc': 'CFTC', 'classpass-com': 'ClassPass',
    'costco-com': 'Costco US', 'craigslist-org': 'Craigslist', 'ebay-com': 'eBay listings',
    'expedia-co-uk': 'Expedia UK hotels', 'expedia-com': 'Expedia US car rentals',
    'finance-yahoo-com': 'Yahoo Finance', 'flights-google-com': 'Google Flights', 'fred': 'FRED',
    'hertz-com': 'Hertz', 'homedepot-com': 'The Home Depot', 'ihg-com': 'IHG Hotels & Resorts',
    'indeed-com': 'Indeed', 'jobs-apple-com': 'Apple Jobs', 'lowes-com': "Lowe's",
    'mobile-de': 'mobile.de vehicle listings',
    'pricing-us-east-1-amazonaws-com': 'AWS Price List Bulk API', 'redfin-com': 'Redfin',
    'rei-com': 'REI Co-op', 'resy-com': 'Resy', 'rightmove-co-uk': 'Rightmove',
    'ritzcarlton-com': 'The Ritz-Carlton hotels', 'rtings-com': 'RTINGS',
    'semanticscholar-org': 'Semantic Scholar', 'tickpick-com': 'TickPick',
    'treasury-fiscal-data': 'Treasury Fiscal Data', 'ubereats-com': 'Uber Eats US', 'x-com': 'X',
    'youtube': 'YouTube', 'youtube-com': 'YouTube', 'zillow-com': 'Zillow',
}

def host(url):
    if not url or not isinstance(url, str) or not url.startswith('http'):
        return None
    h = (urlparse(url).hostname or '').lower().rstrip('.')
    return h or None

def main():
    rows = collections.Counter()
    hosts = collections.defaultdict(collections.Counter)      # (cat, src) -> host -> n
    for line in open(os.path.join(STEP0, 'endpoints.jsonl')):
        r = json.loads(line)
        k = (r['catalog'], r['source'])
        rows[k] += 1
        h = host(r.get('api_reference'))
        if h:
            hosts[k][('docs', h)] += 1

    display = {}

    # Treg: provider_display and the pricing source_url on each endpoint.
    for f in glob.glob(os.path.join(CACHE, 'treg-platforms', '*.json')):
        d = json.load(open(f))
        for cap in d.get('capabilities', []):
            for e in cap.get('endpoints', []):
                k = ('treg', e['provider'])
                if e.get('provider_display'):
                    display.setdefault(k, e['provider_display'])
                h = host((e.get('cost') or {}).get('source_url'))
                if h:
                    hosts[k][('pricing', h)] += 1

    # Orthogonal: the operation tag is the vendor's display name.
    o = json.load(open(os.path.join(CACHE, 'orthogonal-mono-openapi.json')))
    op_tag = {op['operationId']: (op.get('tags') or [None])[0]
              for p in o['paths'].values() for op in p.values() if isinstance(op, dict) and 'operationId' in op}
    for line in open(os.path.join(STEP0, 'endpoints.jsonl')):
        r = json.loads(line)
        if r['catalog'] == 'orthogonal' and op_tag.get(r['endpoint_id']):
            display.setdefault(('orthogonal', r['source']), op_tag[r['endpoint_id']])

    # Monid: provider.ts meta.displayName and meta.homepageUrl.
    for f in glob.glob(os.path.join(CACHE, 'monid', 'connectors', '*', 'provider.ts')):
        src = os.path.basename(os.path.dirname(f))
        t = open(f).read()
        m = re.search(r'displayName:\s*["\']([^"\']+)["\']', t)
        if m:
            display[('monid', src)] = m.group(1)
        m = re.search(r'homepageUrl:\s*["\']([^"\']+)["\']', t)
        if m and host(m.group(1)):
            hosts[('monid', src)][('homepage', host(m.group(1)))] += 1

    # Alexandria: OpenAPI info.title, else the library README heading.
    for f in glob.glob(os.path.join(CACHE, 'schemas', 'alex-openapi', '*.json')):
        slug = os.path.basename(f)[:-5]
        d = json.load(open(f))
        t = (d.get('info') or {}).get('title')
        if t:
            display[('alexandria', slug)] = re.sub(r'^Firecrawl Alexandria:\s*', '', t)
    for slug, name in ALEX_README_NAMES.items():
        display.setdefault(('alexandria', slug), name)

    out = []
    for (cat, src), n in sorted(rows.items()):
        hs = hosts.get((cat, src), {})
        out.append({
            'catalog': cat, 'source': src, 'rows': n,
            'display': display.get((cat, src)),
            'hosts': [{'from': kind, 'host': h, 'rows': c}
                      for (kind, h), c in sorted(hs.items(), key=lambda x: (-x[1], x[0]))],
        })
    missing = [f"{x['catalog']}/{x['source']}" for x in out if not x['display']]
    json.dump(out, open(os.path.join(HERE, 'vendor_sources.json'), 'w'), indent=1, ensure_ascii=False)
    print(len(out), 'sources;', 'no display name:', len(missing), missing[:20])

if __name__ == '__main__':
    main()
