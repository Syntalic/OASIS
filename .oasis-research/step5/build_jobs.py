"""Step 5: join different vendors that do the same job.

A job is one Treg capability label, such as people.email.find or
instagram.user.profile. Treg wrote these labels across vendors; a label is a
clue that two vendors do the same job, not proof, so every member is checked
against the job's input fields and the evidence is kept per listing. A label
names the platform when the data belongs to one (instagram.user.profile), so a
scrape of Instagram never joins a scrape of TikTok.

How a listing gets a job (evidence, strongest first):
  treg_label      a Treg listing's own capability (Treg's rollup `capability`)
  same_call       any listing on a step 4 call whose Treg listing has a label.
                  When that call carries several labels (presets, such as Valyu's
                  one POST /search under 12 labels), an Alexandria or Monid listing
                  takes the label its own name matches; Orthogonal sells the raw
                  call, so it takes all of them.
  alexandria_key  an Alexandria capability key that, on calls shared with Treg,
                  goes with one label at least 80% of the time and at least twice
                  (people/email-find -> people.email.find, 23 of 25)
  key_words       an Alexandria key with the same words as a label on the same
                  platform: a generic platform (people, companies, web ...) or the
                  site the provider scrapes (amazon-com products/search ->
                  amazon.search.products)
Both Alexandria rules need the label's platform word (stock, crypto, job ...) in the
capability's key or description, except people, companies and web, which the key
already names; so Fireround's startup companies/profile does not become
stocks.company.profile. A provider whose slug is a host (amazon-com) or a Treg
platform (tripadvisor) is a site: its own data joins only labels for that site.

Inputs: step0/endpoints.jsonl, step2/vendors.jsonl, step3/prices.jsonl,
        step4/listings.jsonl, step5/treg_capabilities.json (built from
        /tmp/oasis-sources/treg-endpoints.json when missing),
        step5/listing_text.json (from collect_text.py)
Outputs: step5/listing_jobs.jsonl, step5/jobs.jsonl, step5/summary.json
"""
import collections, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
CACHE = '/tmp/oasis-sources'
XW_MIN_SHARE, XW_MIN_COUNT = 0.8, 2
# Inferred Alexandria links read by hand on 2026-12-10 and found wrong
ALEX_REJECT = {
    'branding#extract': 'brand identity extraction, not page extraction (web.extract)',
}

# ------------------------------------------------------------ inputs
rows = [json.loads(l) for l in open(os.path.join(ROOT, 'step0', 'endpoints.jsonl'))]
vendor_of = {}
for l in open(os.path.join(ROOT, 'step2', 'vendors.jsonl')):
    v = json.loads(l)
    for cat, srcs in v['catalogs'].items():
        for s in srcs:
            vendor_of[(cat, s['source'])] = v['vendor']
prices = {}
for l in open(os.path.join(ROOT, 'step3', 'prices.jsonl')):
    p = json.loads(l)
    prices[(p['catalog'], p['endpoint_id'], p['path'])] = p.get('norm') or {}
listing_call = {}
for l in open(os.path.join(ROOT, 'step4', 'listings.jsonl')):
    x = json.loads(l)
    listing_call[(x['catalog'], x['endpoint_id'], x['path'])] = x['call_id']

CAP_FILE = os.path.join(HERE, 'treg_capabilities.json')
if os.path.exists(CAP_FILE):
    treg_cap = json.load(open(CAP_FILE))
else:
    treg_cap = {}
    for x in json.load(open(os.path.join(CACHE, 'treg-endpoints.json')))['endpoints']:
        c = x.get('capability')
        treg_cap[x['id']] = {'capability': None if c in (None, '', 'None') else c,
                             'platform': x.get('platform'), 'kind': x.get('kind'),
                             'name': x.get('name'), 'summary': x.get('summary')}
    json.dump(treg_cap, open(CAP_FILE, 'w'), indent=0, sort_keys=True, ensure_ascii=False)

# ------------------------------------------------------------ words
SYN = {'people': 'person', 'persons': 'person', 'companies': 'company', 'organizations': 'company',
       'organization': 'company', 'org': 'company', 'emails': 'email', 'finder': 'find', 'lookup': 'find',
       'verifier': 'verify', 'validate': 'verify', 'validation': 'verify', 'verification': 'verify',
       'jobs': 'job', 'posts': 'post', 'videos': 'video', 'profiles': 'profile', 'products': 'product',
       'reviews': 'review', 'comments': 'comment', 'users': 'user', 'enrichment': 'enrich',
       'details': 'detail', 'replies': 'reply', 'tweets': 'post', 'tweet': 'post', 'twitter': 'x',
       'phones': 'phone', 'mobile': 'phone', 'stocks': 'stock', 'filings': 'filing', 'symbols': 'symbol',
       'tickers': 'ticker', 'contacts': 'contact', 'reels': 'reel', 'hashtags': 'hashtag', 'channels': 'channel'}
FILLER = {'get', 'v1', 'v2', 'v3', 'api', 'by', 'of', 'the', 'a', 'list', 'info', 'data'}
GENERIC_PLATFORMS = {'people', 'companies', 'web', 'stocks', 'jobs'}


def words(s):
    out = set()
    for w in re.split(r'[^a-z0-9]+', str(s or '').lower()):
        if not w or w.isdigit():
            continue
        w = SYN.get(w, w)
        if w not in FILLER:
            out.add(w)
    return frozenset(out)


texts = json.load(open(os.path.join(HERE, 'listing_text.json')))
TREG_PLATFORMS = {x['platform'] for x in treg_cap.values() if x.get('platform')}
IMPLIED_PLATFORMS = {'people', 'companies', 'web'}
# a domain platform is named by any of these words (EODHD's symbol search says "ticker", not "stock")
PLATFORM_WORDS = {'stocks': {'stock', 'ticker', 'equity', 'equities', 'etf', 'isin'},
                  'crypto': {'crypto', 'token', 'coin', 'blockchain', 'bitcoin'},
                  'jobs': {'job', 'hiring', 'posting', 'postings', 'vacancy', 'vacancies'}}
TLDS = {'com', 'net', 'org', 'io', 'gov', 'edu', 'info', 'biz', 'co', 'ai', 'app', 'dev', 'me', 'tv', 'xyz', 'int'}


def host_platform(provider):
    """Alexandria slug written as a host: amazon-com -> amazon, mediaexpert-pl -> mediaexpert,
    www-walmart-com -> walmart. None for API vendors (hunter, apollo, people-data-labs)."""
    parts = provider.split('-')
    if len(parts) >= 2 and (parts[-1] in TLDS or len(parts[-1]) == 2):
        parts = [p for p in parts if p not in ('www', 'm')]
        return parts[0]
    if provider in TREG_PLATFORMS:
        return provider
    return None


def platform_named(i, label):
    """The label's platform word appears in Alexandria listing i's key or description."""
    p = label_platform.get(label)
    if not p or p in IMPLIED_PLATFORMS:
        return True
    have = words(alex_key[i]) | words(texts.get(f"alexandria|{rows[i]['endpoint_id']}"))
    site = host_platform(rows[i]['endpoint_id'].split('#')[0])
    if site:
        have = have | {site}
    if p in PLATFORM_WORDS:
        return bool(PLATFORM_WORDS[p] & have)
    return words(p.replace('-', ' ')) <= have


# ------------------------------------------------------------ input fields
FIELD_SYN = {
    'domain': {'domain', 'companydomain', 'website', 'companywebsite', 'websiteurl', 'companyurl', 'site'},
    'linkedin': {'linkedin', 'linkedinurl', 'linkedinprofileurl', 'linkedinprofile', 'profileurl',
                 'linkedinhandle', 'linkedinusername', 'linkedinid', 'publicidentifier', 'liurl'},
    'firstname': {'firstname', 'fname', 'givenname'},
    'lastname': {'lastname', 'lname', 'familyname', 'surname'},
    'fullname': {'fullname', 'personname', 'name'},
    'company': {'company', 'companyname', 'organization', 'organizationname', 'orgname', 'employer'},
    'email': {'email', 'emailaddress', 'workemail', 'personalemail', 'emails'},
    'phone': {'phone', 'phonenumber', 'mobile', 'mobilephone', 'telephonenumber', 'number'},
    'query': {'query', 'q', 'search', 'keyword', 'keywords', 'searchterm', 'term', 'text', 'prompt'},
    'url': {'url', 'pageurl', 'link', 'urls', 'targeturl', 'posturl', 'videourl'},
    'handle': {'handle', 'username', 'user', 'screenname', 'userid', 'profileid', 'uniqueid', 'secuid'},
    'title': {'title', 'jobtitle', 'jobtitles', 'titles'},
    'location': {'location', 'country', 'countrycode', 'city', 'region', 'locations', 'geo'},
    'target': {'target', 'targets'},
}
FIELD_CANON = {alias: canon for canon, aliases in FIELD_SYN.items() for alias in aliases}
# paging, size and output switches say nothing about the job
STOP_FIELDS = {'limit', 'size', 'count', 'perpage', 'pagesize', 'maxresults', 'numresults', 'maxnumresults', 'page',
               'offset', 'cursor', 'pagetoken', 'nextcursor', 'start', 'format', 'fields', 'include', 'sort',
               'sortby', 'order', 'webhook', 'webhookurl', 'callbackurl', 'async', 'timeout', 'apikey', 'lang',
               'language', 'hl', 'gl', 'device', 'outputformat', 'responseformat', 'trim', 'paging', 'filters',
               'filter', 'options', 'maxduration', 'depth'}


OPTION_PREFIX = ('include', 'only', 'enrich', 'verify', 'reveal', 'require', 'existing', 'max', 'min', 'exclude')


def norm_field(n):
    k = re.sub(r'[^a-z0-9]', '', str(n).lower())
    if k in FIELD_CANON:
        return FIELD_CANON[k]
    if k.startswith(OPTION_PREFIX):
        return k
    if 'linkedin' in k or k in ('profile', 'socialurl', 'professionalnetworkprofileurls'):
        return 'linkedin'
    if k.endswith(('domain', 'domains')) or 'website' in k or k in ('idordomain', 'domainorcompany'):
        return 'domain'
    if k.endswith(('email', 'emails')):
        return 'email'
    if k.endswith(('phone', 'phones', 'phonenumber')):
        return 'phone'
    if k.endswith(('url', 'urls')):
        return 'url'
    if k in ('names', 'companynames', 'companies'):
        return 'company'
    if k == 'id' or k.endswith(('id', 'ids')) and not k.endswith(('paid', 'valid', 'void')):
        return 'id'           # awemeid, videoid, personids: an identifier of the subject
    return k


CONTAINERS = {'data', 'people', 'persons', 'contacts', 'companies', 'input', 'inputs', 'lead', 'leads', 'items',
              'lookups', 'requests', 'records', 'details', 'person', 'company', 'body', 'params'}


def props(schema, depth=0):
    """Property names of a JSON-schema-like dict, one level into container objects and arrays."""
    out = set()
    if not isinstance(schema, dict):
        return out
    for name, sub in (schema.get('properties') or {}).items():
        out.add(name)
        if depth == 0 and re.sub(r'[^a-z]', '', name.lower()) in CONTAINERS and isinstance(sub, dict):
            inner = sub.get('items') if sub.get('type') == 'array' else sub
            out |= props(inner, depth + 1)
    return out


def fields(r):
    s = r.get('input_schema') or {}
    sch, kind, out = s.get('schema') or {}, s.get('kind'), set()
    if kind == 'field_list':
        out = {f['name'] for f in sch.get('request_fields', sch.get('fields', [])) if isinstance(f, dict)}
    elif kind == 'treg_input':
        for part in sch.values():
            if isinstance(part, dict):
                out |= set(part)
    elif kind == 'openapi':
        out = {p.get('name') for p in sch.get('parameters', []) if isinstance(p, dict)}
        for media in ((sch.get('requestBody') or {}).get('content') or {}).values():
            out |= props((media or {}).get('schema'))
    elif kind == 'json_schema':
        for part in sch.values():
            out |= props(part)
    out = {norm_field(x) for x in out if x}
    return {f for f in out if f not in STOP_FIELDS and f not in CONTAINERS}


# ------------------------------------------------------------ assign
key = lambda r: (r['catalog'], r['endpoint_id'], r['path'])
vkey = [vendor_of[(r['catalog'], r['source'])] for r in rows]
cid = [listing_call[key(r)] for r in rows]
by_call = collections.defaultdict(list)
for i in range(len(rows)):
    by_call[cid[i]].append(i)
alex_key = {i: rows[i]['endpoint_id'].split('#', 1)[1] for i in range(len(rows)) if rows[i]['catalog'] == 'alexandria'}
own_label = {i: treg_cap.get(rows[i]['endpoint_id'], {}).get('capability')
             for i in range(len(rows)) if rows[i]['catalog'] == 'treg'}
label_platform = {}
for x in treg_cap.values():
    if x['capability']:
        label_platform.setdefault(x['capability'], x['platform'])
call_labels = {c: {own_label[i] for i in mem if own_label.get(i)} for c, mem in by_call.items()}


def name_words(i):
    r = rows[i]
    if r['catalog'] == 'alexandria':
        return words(alex_key[i])
    if r['catalog'] == 'monid':
        return words(r['endpoint_id'].split('#', 1)[-1])
    return words(r['endpoint_id'].split('.', 1)[-1])


def pick_preset(i, labels):
    """Labels whose words best match listing i's own name; all of them when none stands out."""
    nw = name_words(i)
    scored = sorted(((len(nw & words(l)), l) for l in labels), reverse=True)
    top = scored[0][0]
    best = [l for s, l in scored if s == top]
    return (best, True) if top > 0 and len(best) < len(labels) else (sorted(labels), False)


jobs_of = collections.defaultdict(dict)       # listing -> {label: evidence}

# treg_label and same_call
for c, mem in by_call.items():
    labels = call_labels[c]
    if not labels:
        continue
    for i in mem:
        if own_label.get(i):
            jobs_of[i][own_label[i]] = 'treg_label'
        elif rows[i]['catalog'] == 'orthogonal' or len(labels) == 1:
            for l in labels:
                jobs_of[i][l] = 'same_call'
        else:
            chosen, resolved = pick_preset(i, labels)
            for l in chosen:
                jobs_of[i][l] = 'same_call' if resolved else 'same_call_presets'

# alexandria_key: learned from calls carrying exactly one label
xw = collections.defaultdict(collections.Counter)
for c, mem in by_call.items():
    if len(call_labels[c]) == 1:
        (l,) = call_labels[c]
        for i in mem:
            if i in alex_key:
                xw[alex_key[i]][l] += 1
crosswalk = {}
for k, cnt in xw.items():
    l, n = cnt.most_common(1)[0]
    if n >= XW_MIN_COUNT and n / sum(cnt.values()) >= XW_MIN_SHARE:
        crosswalk[k] = l
labels_by_words = collections.defaultdict(set)
for l, p in label_platform.items():
    labels_by_words[(p, words(l) - words(p))].add(l)
key_word_hits = collections.Counter()
for i, k in alex_key.items():
    if jobs_of[i]:
        continue
    prov = rows[i]['endpoint_id'].split('#')[0]
    hp = host_platform(prov)
    # a site's own data (walmart-com products/search) joins only labels for that site
    if rows[i]['endpoint_id'] in ALEX_REJECT:
        continue
    if k in crosswalk and not hp:
        if platform_named(i, crosswalk[k]):
            jobs_of[i][crosswalk[k]] = 'alexandria_key'
        continue
    kw = words(k)
    cands = set()
    for p in ([hp] if hp else []) + sorted(GENERIC_PLATFORMS):
        if p in GENERIC_PLATFORMS and hp:
            continue                    # a site's own data never joins a generic label
        cands |= labels_by_words.get((p, kw - words(p)), set())
    if len(cands) == 1 and platform_named(i, next(iter(cands))):
        (l,) = cands
        jobs_of[i][l] = 'key_words'
        key_word_hits[(k, l)] += 1

# listings of a call inherit what any of its Alexandria listings got, when no Treg label exists
for c, mem in by_call.items():
    if call_labels[c]:
        continue
    got = {}
    for i in mem:
        if i in alex_key:
            got.update(jobs_of[i])
    if got:
        for i in mem:
            if not jobs_of[i]:
                for l in got:
                    jobs_of[i][l] = 'same_call'

# ------------------------------------------------------------ jobs, corroborated by input fields
fset = [fields(r) for r in rows]
job_listings = collections.defaultdict(list)
for i, js in jobs_of.items():
    for l in js:
        job_listings[l].append(i)

listing_flags = collections.defaultdict(dict)
job_recs = []
for job, mem in sorted(job_listings.items()):
    vendors = sorted({vkey[i] for i in mem})
    vf = collections.defaultdict(set)
    for i in mem:
        vf[vkey[i]] |= fset[i]
    known = [v for v in vendors if vf[v]]
    need = max(2, -(-len(known) // 3))      # a field at least a third of the vendors send
    core = sorted(f for f, n in collections.Counter(f for v in known for f in vf[v]).items() if n >= need) \
        if len(known) >= 2 else []
    calls = collections.defaultdict(list)
    for i in mem:
        calls[cid[i]].append(i)
    members = []
    for c, ls in sorted(calls.items()):
        f = set().union(*(fset[i] for i in ls))
        if not core:
            agree = None
        elif not f:
            agree = 'no_inputs'
        elif f & set(core):
            agree = 'shares_core'
        elif f <= {'id'} | {x for x in f if x.startswith(OPTION_PREFIX)}:
            agree = 'vendor_id_only'      # takes an id from the vendor's own earlier call
        else:
            agree = 'other_inputs'
        best, routed = {}, set()
        for i in ls:
            n = prices.get(key(rows[i])) or {}
            if n.get('rank_ready') and n.get('usd_min_call') is not None:
                cat = rows[i]['catalog']
                if cat not in best or n['usd_min_call'] < best[cat]:
                    best[cat] = n['usd_min_call']
            if rows[i]['catalog'] == 'treg' and treg_cap.get(rows[i]['endpoint_id'], {}).get('kind') == 'routed':
                routed.add('treg')
            listing_flags[i][job] = agree
        members.append({'call_id': c, 'vendor': vkey[ls[0]], 'catalogs': sorted({rows[i]['catalog'] for i in ls}),
                        'evidence': sorted({jobs_of[i][job] for i in ls}), 'inputs': agree,
                        'fields': sorted(f), 'usd_min_call': best, 'routed': sorted(routed)})
    priced = {}
    for m in members:
        for cat, usd in m['usd_min_call'].items():
            k = (m['vendor'], cat)
            if k not in priced or usd < priced[k]['usd']:
                priced[k] = {'vendor': m['vendor'], 'catalog': cat, 'usd': usd, 'call_id': m['call_id'],
                             'routed': cat in m['routed']}   # Treg picks the provider per call; usd is the low end
    ranked = sorted(priced.values(), key=lambda x: x['usd'])
    kinds = collections.Counter(treg_cap[rows[i]['endpoint_id']]['kind'] for i in mem if rows[i]['catalog'] == 'treg')
    job_recs.append({'job': job, 'platform': label_platform.get(job),
                     'kind': kinds.most_common(1)[0][0] if kinds else None,
                     # polling a task works only at the vendor that started it, so these vendors are not alternatives
                     'vendor_bound': job.split('.')[-1] in ('status', 'results', 'retrieve'),
                     'n_vendors': len(vendors), 'vendors': vendors,
                     'catalogs': sorted({c for m in members for c in m['catalogs']}), 'n_calls': len(members),
                     'core_fields': core, 'members': members, 'per_call_prices': ranked})

with open(os.path.join(HERE, 'jobs.jsonl'), 'w') as f:
    for j in job_recs:
        f.write(json.dumps(j, ensure_ascii=False, separators=(',', ':')) + '\n')
with open(os.path.join(HERE, 'listing_jobs.jsonl'), 'w') as f:
    for i, r in enumerate(rows):
        f.write(json.dumps({'catalog': r['catalog'], 'endpoint_id': r['endpoint_id'], 'path': r['path'],
                            'vendor': vkey[i], 'call_id': cid[i],
                            'jobs': [{'job': j, 'evidence': e, 'inputs': listing_flags[i].get(j)}
                                     for j, e in sorted(jobs_of[i].items())]},
                           ensure_ascii=False, separators=(',', ':')) + '\n')

multi = [j for j in job_recs if j['n_vendors'] > 1]
comparable, cheapest_cat, spreads, free_low = 0, collections.Counter(), [], 0
for j in multi:
    if j['vendor_bound']:
        continue
    best = {}
    for p in j['per_call_prices']:
        if not p['routed']:
            best.setdefault(p['vendor'], p)
    if len(best) < 2:
        continue
    comparable += 1
    lo = min(best.values(), key=lambda p: p['usd'])
    cheapest_cat[lo['catalog']] += 1
    free_low += lo['usd'] == 0
    pos = sorted(p['usd'] for p in best.values() if p['usd'] > 0)
    if len(pos) >= 2:
        spreads.append(pos[-1] / pos[0])
spreads.sort()
calls_with_job = {cid[i] for i in jobs_of if jobs_of[i]}
ev = collections.Counter(e for js in jobs_of.values() for e in js.values())
inp = collections.Counter(m['inputs'] for j in multi for m in j['members'])
summary = {
    'jobs': len(job_recs), 'jobs_on_2plus_vendors': len(multi),
    'calls': len(by_call), 'calls_with_a_job': len(calls_with_job),
    'calls_in_2plus_vendor_jobs': len({m['call_id'] for j in multi for m in j['members']}),
    'listings_with_a_job': sum(1 for js in jobs_of.values() if js),
    'listing_job_links_by_evidence': dict(ev),
    'members_of_2plus_vendor_jobs_by_inputs': {str(k): v for k, v in inp.items()},
    'jobs_priced_on_2plus_vendors': sum(1 for j in multi if len({p['vendor'] for p in j['per_call_prices']}) > 1),
    'price_comparison': {
        'jobs': comparable,
        'note': '2+ vendors priced per call; routed Treg listings and polling jobs left out; '
                'cheapest per vendor, not like for like until outputs are compared (step 6)',
        'cheapest_listing_by_catalog': dict(cheapest_cat), 'cheapest_is_free': free_low,
        'spread_median': round(spreads[len(spreads) // 2], 2) if spreads else None,
        'spread_over_10x': sum(x > 10 for x in spreads), 'spread_over_100x': sum(x > 100 for x in spreads)},
    'vendor_bound_jobs': sum(1 for j in multi if j['vendor_bound']),
    'alexandria_crosswalk_keys': len(crosswalk),
    'thresholds': {'crosswalk_min_share': XW_MIN_SHARE, 'crosswalk_min_count': XW_MIN_COUNT},
}
json.dump(summary, open(os.path.join(HERE, 'summary.json'), 'w'), indent=2)
print(json.dumps(summary, indent=1))
