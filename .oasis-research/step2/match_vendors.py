"""Group (catalog, source) pairs into vendors, from step2/vendor_sources.json.

Evidence, strongest first:
  domain  the same registered domain (vendor homepage, docs or pricing host).
  host    an Alexandria slug written as a host (espn-com -> espn.com) equal
          to another source's registered domain. A slug with a subdomain
          (finance-yahoo-com) keeps its full host, so it never matches the
          parent company.
  name    the same normalized name (slug, display name, or domain label),
          only when the two sides do not publish different domains.
Umbrella docs domains that serve many unrelated products (google.com,
facebook.com, microsoft.com, ...) and docs-hosting sites never link vendors.
A gateway is not the vendor: `source` is who runs the call, and the
catalog is who the user pays.
Each source also carries `names_others` when at least 5 of its rows, and at
least 30%, name another vendor or a well-known platform in the endpoint id or
path (anyapi.ahrefs.backlinks, TikHub's TikTok routes). That marks a likely
reseller, router or scraper. It is a clue for the later joins, not a
classification, and it does not move the row to another vendor.
Writes step2/vendors.jsonl and step2/summary.json.
"""
import collections, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))

UMBRELLA = {
    'google.com', 'facebook.com', 'microsoft.com', 'amazon.com', 'amazonaws.com', 'apple.com',
    'github.com', 'github.io', 'readme.io', 'readme.com', 'gitbook.io', 'gitbook.com',
    'notion.site', 'notion.so', 'postman.com', 'getpostman.com', 'rapidapi.com', 'medium.com',
    'mintlify.app', 'apidog.com', 'apidog.io', 'stoplight.io', 'swagger.io', 'treg.to',
    'orthogonal.com', 'monid.ai', 'firecrawl.dev',
}
# firecrawl.dev is Alexandria's own operator; Monid's `firecrawl` connector still
# gets a vendor record, it just is not linked to Alexandria providers by domain.
# Manual decisions, each with the evidence that settled it.
DOMAIN_ALIASES = {
    # Treg's `branddev` source is labelled Context.dev and links docs.context.dev;
    # Orthogonal's `brand-dev` and `context-dev` serve the same /brand/retrieve,
    # /brand/ai/query and /brand/retrieve-by-isin routes.
    'brand.dev': 'context.dev',
}
NEVER_MERGE = {
    # Alexandria `alibaba` is alibaba.com wholesale product data; Monid `alibaba`
    # is Alibaba Cloud's model API (dashscope-intl.aliyuncs.com).
    frozenset({'alexandria/alibaba', 'monid/alibaba'}),
}
# One vendor split into separately named products on Orthogonal. The display
# name carries the brand; a general "starts with a brand" rule was tried and
# rejected (it joined Apollo GraphQL to Apollo.io and Cars & Bids to Cars.com).
SOURCE_GROUPS = {
    'abstract': ['orthogonal/avatars', 'orthogonal/company-enrichment', 'orthogonal/email-reputation',
                 'orthogonal/exchange-rates', 'orthogonal/iban-validation', 'orthogonal/ip-intelligence',
                 'orthogonal/phone-intelligence', 'orthogonal/timezone', 'orthogonal/vat-validation'],
    'tinyfish': ['orthogonal/tinyfish-agent', 'orthogonal/tinyfish-fetch', 'orthogonal/tinyfish-search', 'treg/tinyfish'],
    'serper': ['orthogonal/serper-scrape', 'orthogonal/serper'],
    'you.com': ['orthogonal/you-com-research', 'orthogonal/you-com-search', 'treg/you'],
}
MULTI_SUFFIX = re.compile(r'\.(co|com|gov|org|net|ac|edu|ne|or)\.[a-z]{2}$')
TLDS = {'com', 'org', 'net', 'io', 'ai', 'dev', 'co', 'gov', 'mil', 'edu', 'de', 'uk', 'in', 'jp',
        'fr', 'au', 'ca', 'us', 'app', 'so', 'to', 'me', 'tv', 'xyz', 'info', 'biz', 'club', 'run',
        'sh', 'cc', 'gg', 'fm', 'ly', 'pro', 'tech', 'it', 'es', 'nl', 'se', 'ch', 'br', 'mx',
        'kr', 'cn', 'sg', 'nz', 'ie', 'be', 'at', 'dk', 'no', 'fi', 'pl', 'eu', 'ae', 'za', 'gl'}

def regdom(h):
    parts = h.split('.')
    n = 3 if MULTI_SUFFIX.search(h) else 2
    return '.'.join(parts[-n:]) if len(parts) >= n else h

def label(d):
    """'apollo' from apollo.io, 'rightmove' from rightmove.co.uk."""
    return d.split('.')[0] if d.count('.') == (2 if MULTI_SUFFIX.search(d) else 1) else None

def norm(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())

def slug_host(slug):
    """Alexandria slug written as a host, or None: espn-com -> espn.com."""
    toks = slug.split('-')
    if len(toks) < 2 or toks[-1] not in TLDS:
        return None
    return '.'.join(toks)

STEP0 = os.path.join(HERE, '..', 'step0')
GENERIC = set("""search people company companies news data email emails jobs maps places products
product lookup enrich enrichment video videos images image web social profile profiles reviews ads
posts post user users list details api finance events tenders research developer filings store apps
app health grants public catalog results prices auctions decision help blog platform docs open stock
stocks market markets crypto weather travel hotels flights cars music books sports games food recipes
legal trade energy chat scrape scraper crawl extract index content media shop shopping deals hire
hiring leads lead contact contacts phone verify validation domain domains whois seo keyword keywords
serp trends charts insights signals score credit risk fraud identity address geo location route
traffic transit""".split())
PLATFORMS = """tiktok instagram linkedin facebook youtube twitter reddit amazon google threads pinterest
snapchat twitch shopee lazada douyin xiaohongshu weibo bilibili kuaishou zhihu taobao temu walmart
etsy ebay zillow yelp tripadvisor spotify telegram discord truthsocial bluesky github trustpilot
glassdoor indeed""".split()

def names_others(vendors):
    """Per source: rows whose endpoint id or path names another vendor or platform."""
    own, keys = {}, collections.defaultdict(set)
    for v in vendors:
        brand = set()
        for c, ss in v['catalogs'].items():
            for s in ss:
                own[f"{c}/{s['source']}"] = v['vendor']
                if not slug_host(s['source']):
                    brand.add(norm(s['source']))
        for d in v['domains']:
            if label(d):
                brand.add(label(d))
        for b in brand:
            if len(b) >= 4 and b not in GENERIC:
                keys[b].add(v['vendor'])
    for p in PLATFORMS:
        keys[p].add('platform:' + p)
    hits = collections.defaultdict(collections.Counter)
    tot = collections.Counter()
    for line in open(os.path.join(STEP0, 'endpoints.jsonl')):
        r = json.loads(line)
        nid = f"{r['catalog']}/{r['source']}"
        tot[nid] += 1
        me, selfname = own[nid], norm(r['source'])
        ep = r['endpoint_id'].split('#', 1)[-1] if r['catalog'] in ('alexandria', 'monid') else r['endpoint_id']
        toks = {t for t in re.split(r'[^a-z0-9]+', (ep + ' ' + (r['path'] or '')).lower())
                if t and t not in selfname}
        named = {x for t in toks for x in keys.get(t, ()) if x != me}
        hits[nid].update(named)
        if named:
            hits[nid]['__rows__'] += 1
    out = {}
    for nid, h in hits.items():
        n = h.pop('__rows__', 0)
        if n >= 5 and n / tot[nid] >= 0.3:
            out[nid] = {'rows': n, 'of': tot[nid], 'top': [[k, c] for k, c in h.most_common(6)]}
    return out

class UF:
    def __init__(self): self.p = {}
    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]; x = self.p[x]
        return x
    def union(self, a, b): self.p[self.find(a)] = self.find(b)

def main():
    S = json.load(open(os.path.join(HERE, 'vendor_sources.json')))
    node = {}
    for s in S:
        nid = f"{s['catalog']}/{s['source']}"
        doms = collections.Counter()
        for h in s['hosts']:
            d = regdom(h['host'])
            d = DOMAIN_ALIASES.get(d, d)
            if d not in UMBRELLA:
                doms[d] += h['rows']
        ahost = slug_host(s['source']) if s['catalog'] == 'alexandria' else None
        if ahost and (ahost in UMBRELLA or regdom(ahost) in UMBRELLA):
            ahost = None
        names = {norm(s['source']), norm(s['display'])}
        prim = doms.most_common(1)[0][0] if doms else None
        if prim and label(prim):
            names.add(norm(label(prim)))
        if ahost and label(ahost):
            names.add(norm(label(ahost)))
        names.discard('')
        node[nid] = dict(s, id=nid, domains=doms, primary=prim, ahost=ahost, names=names)

    uf = UF(); edges = []; conflicts = []
    by_dom = collections.defaultdict(set)
    for n in node.values():
        for d in n['domains']:
            by_dom[d].add(n['id'])
        if n['ahost']:
            by_dom[n['ahost']].add(n['id'])
    for d, ids in by_dom.items():
        ids = sorted(ids)
        for b in ids[1:]:
            uf.union(ids[0], b)
        if len(ids) > 1:
            kind = 'host' if any(node[i]['ahost'] == d for i in ids) else 'domain'
            edges.append({'basis': kind, 'key': d, 'sources': ids})

    for key, ids in SOURCE_GROUPS.items():
        for b in ids[1:]:
            uf.union(ids[0], b)
        edges.append({'basis': 'manual', 'key': key, 'sources': sorted(ids)})

    by_name = collections.defaultdict(set)
    for n in node.values():
        for k in n['names']:
            by_name[k].add(n['id'])
    for k, ids in by_name.items():
        ids = sorted(ids)
        if len(ids) < 2:
            continue
        def dom_of(i):
            return node[i]['primary'] or node[i]['ahost']
        doms = {dom_of(i) for i in ids if dom_of(i)}
        groups = {uf.find(i) for i in ids}
        if len(groups) == 1:
            continue
        if len(doms) > 1:
            conflicts.append({'name': k, 'sources': ids, 'domains': sorted(doms)})
            continue
        blocked = [sorted(p) for p in NEVER_MERGE if p <= set(ids)]
        if blocked:
            conflicts.append({'name': k, 'sources': ids, 'manual': 'different products', 'pairs': blocked})
            continue
        for b in ids[1:]:
            uf.union(ids[0], b)
        edges.append({'basis': 'name', 'key': k, 'sources': ids})

    groups = collections.defaultdict(list)
    for nid in node:
        groups[uf.find(nid)].append(nid)

    vendors = []
    for members in groups.values():
        members.sort()
        ms = [node[m] for m in members]
        doms = collections.Counter()
        for m in ms:
            doms.update(m['domains'])
            if m['ahost']:
                doms[m['ahost']] += m['rows']
        biggest = max(ms, key=lambda m: m['rows'])
        manual = [e['key'] for e in edges if e['basis'] == 'manual' and set(e['sources']) & set(members)]
        key = doms.most_common(1)[0][0] if doms else (manual[0] if manual else norm(biggest['source']))
        cats = collections.defaultdict(list)
        for m in ms:
            cats[m['catalog']].append({'source': m['source'], 'rows': m['rows'], 'display': m['display']})
        mset = set(members)
        basis = [e for e in edges if set(e['sources']) & mset]
        vendors.append({
            'vendor': key,
            'display': biggest['display'],
            'domains': [d for d, _ in doms.most_common()],
            'n_catalogs': len(cats),
            'rows': sum(m['rows'] for m in ms),
            'catalogs': dict(sorted(cats.items())),
            'basis': basis,
            'name_only': bool(basis) and all(e['basis'] == 'name' for e in basis),
        })
    # Two groups can land on one key (e.g. a domain shared by name-split groups).
    seen = collections.Counter(v['vendor'] for v in vendors)
    for v in vendors:
        if seen[v['vendor']] > 1:
            v['vendor'] = v['vendor'] + '#' + min(
                f"{c}/{x['source']}" for c, xs in v['catalogs'].items() for x in xs)
    vendors.sort(key=lambda v: (-v['n_catalogs'], -v['rows'], v['vendor']))
    clue = names_others(vendors)
    for v in vendors:
        for c, ss in v['catalogs'].items():
            for s in ss:
                if f"{c}/{s['source']}" in clue:
                    s['names_others'] = clue[f"{c}/{s['source']}"]

    with open(os.path.join(HERE, 'vendors.jsonl'), 'w') as f:
        for v in vendors:
            f.write(json.dumps(v, ensure_ascii=False, separators=(',', ':')) + '\n')
    dist = collections.Counter(v['n_catalogs'] for v in vendors)
    pairs = collections.Counter('+'.join(sorted(v['catalogs'])) for v in vendors if v['n_catalogs'] > 1)
    summary = {
        'sources': len(node),
        'vendors': len(vendors),
        'vendors_by_catalog_count': {str(k): dist[k] for k in sorted(dist)},
        'multi_catalog_combinations': dict(pairs.most_common()),
        'links_by_basis': dict(collections.Counter(e['basis'] for e in edges)),
        'name_only_multi_catalog_vendors': sum(1 for v in vendors if v['n_catalogs'] > 1 and v['name_only']),
        'name_conflicts_not_merged': conflicts,
        'sources_naming_others': len(clue),
        'rows_in_sources_naming_others': sum(x['of'] for x in clue.values()),
        'umbrella_domains_ignored': sorted(UMBRELLA),
        'domain_aliases': DOMAIN_ALIASES,
        'never_merge': [sorted(p) for p in NEVER_MERGE],
        'source_groups': SOURCE_GROUPS,
    }
    json.dump(summary, open(os.path.join(HERE, 'summary.json'), 'w'), indent=2, ensure_ascii=False)
    print(json.dumps({k: v for k, v in summary.items() if k not in ('umbrella_domains_ignored',)}, indent=1)[:3000])

if __name__ == '__main__':
    main()
