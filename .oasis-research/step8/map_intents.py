"""Step 8 (research part): map each job to one of OASIS's 113 curated intents, and show what each
intent would offer if OASIS served the four catalogs.

A job is a Treg capability label, platform.object.action (step 5). The mapping is a reviewed
rule table, not text similarity: step 5 showed that nearest-neighbour labelling on local
embeddings is not precise enough. Rules are tried in order and the first match wins:
  (platforms, pattern on the rest of the label, intent)
`platforms` is a set, or '*' for any. The pattern is a regular expression searched in the
label after the platform. An intent of None means the ontology has no intent for the job;
the rule then gives the reason, so the gaps can be counted.

Checked against OASIS's own bindings where the two overlap: Orthogonal's x402 endpoints in
the current index (dist/index.json), matched to our Orthogonal listings by method and path.
Those bindings come from OASIS's semantic binder, so they are a cross-check, not truth.

Inputs: step5/jobs.jsonl, step5/listing_jobs.jsonl, step7/jobs.jsonl, ontology/intents/*.yaml,
        optionally a compact extract of dist/index.json (argument 1; see extract_index.py)
Outputs: step8/job_intents.jsonl, step8/intents.jsonl, step8/summary.json
"""
import collections, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
REPO = os.path.join(ROOT, '..')

SOCIAL = {'x', 'douyin', 'facebook', 'tiktok', 'instagram', 'weibo', 'kuaishou', 'bilibili', 'xiaohongshu', 'youtube',
          'zhihu', 'pipixia', 'reddit', 'linkedin', 'threads', 'telegram', 'lemon8', 'wechat-channels', 'wechat-mp',
          'pinterest', 'bluesky', 'twitch', 'rumble', 'toutiao', 'xigua', 'youku', 'douyin-xingtu',
          'xiaohongshu-pugongying', 'qq-huxuan', 'medium', 'substack', 'wechat-search', 'creators'}
SERP = {'google', 'bing', 'duckduckgo', 'yahoo', 'yandex', 'baidu', 'naver', 'seznam'}
SHOPS = {'amazon', 'walmart', 'ebay', 'etsy', 'home-depot', 'lazada', 'shopify', 'jd', 'taobao', '1688', 'xianyu',
         'dewu', 'tiktok-shop', 'douyin-shop'}
OWN_ACCOUNT = {'google-analytics', 'google-ads', 'google-tag-manager', 'google-business', 'search-console',
               'pinterest-ads', 'snapchat-ads', 'microsoft-ads', 'postiz', 'slack'}
# write verbs count only as the last part of a label (x.post.like, but not pinterest.pin.detail);
# a publishing flow counts anywhere (tiktok.publish.status, x.media.upload.status)
WRITE = r'(^|\.)(create|delete|update|publish|send|upload|hide|connect|go_live|archive|add|remove|purchase|cancel|' \
        r'follow|unfollow|like|pin|unpin|mute|block|edit)$|(^|\.)(publish|upload|draft|container)(\.|$)'
OWN = r'(^|\.)(insights|messages?|conversations?|inbox|bookmarks?|notifications)(\.|$)|^(dm|chat)\.|' \
      r'page\.instagram\.account'
SEO = r'backlink|anchors|linking_domains|ranked_keywords|paid_keywords|domain\.(overview|competitors|ad_history)|' \
      r'grid_points|serp\.ai_mode|audience\.estimate|^keywords|\.keywords\.|^global\.top_|top_pages|url\.metrics|' \
      r'index\.metadata|page\.audit'

RULES = [
    # the caller's own accounts and write actions: OASIS indexes data and actions an agent buys, not account admin
    (OWN_ACCOUNT, r'.', None, "manages the caller's own account"),
    ({'meta-ads', 'tiktok-ads'}, r'^library', None, 'ad library: no ad-intelligence intent'),
    ({'meta-ads', 'tiktok-ads'}, r'.', None, "manages the caller's own account"),
    ({'web'}, r'^monitor', None, 'page change monitoring: no intent'),
    ('*', r'(^|\.)cancel$', None, 'cancels a running job: belongs with the call that started it'),
    ({'tiktok'}, r'^search\.insights', 'social.social_data', None),
    ('*', WRITE, None, "acts on the caller's own account"),
    (SOCIAL, OWN, None, "reads the caller's own account"),
    # SEO and AI-search visibility have no intent
    (SERP | {'web', 'ai-search'}, SEO, None, 'SEO data: no intent'),
    ({'ai-search'}, r'^brave\.answer', 'ai.web_research', None),
    ({'ai-search'}, r'.', None, 'AI-search visibility: no intent'),
    ({'ads'}, r'.', None, 'ad intelligence: no intent'),
    ({'google'}, r'^ads\.transparency', None, 'ad intelligence: no intent'),
    ({'linkedin'}, r'^ad\.|^search\.ads', None, 'ad intelligence: no intent'),
    # search engines
    (SERP, r'maps\.(reviews|contributor_reviews)', 'travel.place_reviews', None),
    (SERP, r'serp\.local', 'maps.places', None),
    (SERP | {'apple-maps'}, r'maps|^places', 'maps.places', None),
    (SERP, r'serp\.news', 'web.search', None),
    (SERP, r'serp|search', 'web.search', None),
    ({'google'}, r'.', None, 'other Google data: no intent'),
    # web
    ({'web'}, r'^answer', 'ai.web_research', None),
    ({'web'}, r'^search\.podcasts', 'media.podcast_lookup', None),
    ({'web'}, r'^search', 'web.search', None),
    ({'web'}, r'^places', 'maps.places', None),
    ({'web'}, r'^(crawl|map)', 'web.crawl', None),
    ({'web'}, r'^screenshot', 'web.screenshot', None),
    ({'web'}, r'^extract\.markdown|^markdown', 'web.markdown_extract', None),
    ({'web'}, r'^(scrape|extract|batch|unlock|fetch|html|render|feed|unblock)', 'web.scrape', None),
    ({'web'}, r'^research', 'ai.web_research', None),
    ({'web'}, r'^domain\.disposable', 'utility.email_validate', None),
    ({'web'}, r'^agent', None, 'browser agent: no intent'),
    ({'web'}, r'.', None, 'other web data: no intent'),
    # people and companies
    ({'people'}, r'email\.(verify|disposable|validate)|contact\.verify', 'utility.email_validate', None),
    ({'people'}, r'phone\.(verify|validate|availability)', 'utility.phone_validate', None),
    ({'people'}, r'audience|maid|email\.hash|spam_check', None, 'ad audiences and email hashing: no intent'),
    ({'people'}, r'address', None, 'address verification: no intent'),
    ({'people'}, r'.', 'identity.person_search', None),
    ({'companies'}, r'jobs', 'data.job_search', None),
    ({'companies'}, r'news', 'media.news_headlines', None),
    ({'companies'}, r'employees|people|decision|contacts|^emails\.|^email\.(find|search|count)', 'identity.person_search', None),
    ({'companies'}, r'^vat\.', 'utility.vat_validate', None),
    ({'companies'}, r'website\.screenshot', 'web.screenshot', None),
    ({'companies'}, r'^reviews', None, 'company reviews: no intent'),
    ({'companies'}, r'filings|financials', 'finance.company_fundamentals', None),
    ({'companies'}, r'deny-rules|coverage\.check|connection', None, "vendor's own utility"),
    ({'companies'}, r'.', 'identity.company_enrich', None),
    ({'crunchbase'}, r'.', 'identity.company_enrich', None),
    ({'linkedin'}, r'^(user\.profile|search\.people|company\.people|profile)', 'identity.person_search', None),
    ({'linkedin'}, r'^company\.(profile|from_domain)|^search\.companies', 'identity.company_enrich', None),
    ({'linkedin'}, r'^job\.', 'data.job_search', None),
    ({'linkedin', 'glassdoor', 'indeed', 'remoteok', 'weworkremotely', 'hackernews'}, r'jobs|hiring', 'data.job_search', None),
    ({'jobs'}, r'^match', 'data.job_search', None),
    ({'jobs'}, r'.', None, 'salary data: no intent'),
    ({'glassdoor', 'trustpilot'}, r'.', None, 'company reviews: no intent'),
    # social
    ({'creators', 'xiaohongshu-pugongying', 'qq-huxuan', 'douyin-xingtu'}, r'^search|lookalike|similar|\.search$',
     'social.influencer_search', None),
    ({'creators'}, r'filters', None, "vendor's own utility"),
    ({'hackernews'}, r'stories', 'media.news_headlines', None),
    ({'facebook'}, r'marketplace', 'commerce.product_catalog', None),
    (SOCIAL, r'.', 'social.social_data', None),
    # commerce, places, media
    (SHOPS, r'reviews|comments', None, 'product reviews: no intent'),
    (SHOPS, r'seller|shop\.(items|products)$|categories', 'commerce.product_catalog', None),
    (SHOPS, r'.', 'commerce.product_catalog', None),
    ({'app-store', 'google-play', 'steam'}, r'.', None, 'app store data: no intent'),
    ({'places'}, r'.', 'maps.places', None),
    ({'apple-maps', 'yelp', 'tripadvisor'}, r'reviews', 'travel.place_reviews', None),
    ({'yelp', 'tripadvisor'}, r'.', 'maps.places', None),
    ({'booking', 'airbnb'}, r'.', 'travel.lodging', None),
    ({'zillow', 'beike'}, r'.', 'realestate.property_lookup', None),
    ({'imdb', 'douban'}, r'.', 'media.movie_lookup', None),
    ({'spotify'}, r'podcast', 'media.podcast_lookup', None),
    ({'spotify'}, r'.', None, 'music metadata: no intent'),
    ({'github'}, r'.', 'devtools.code_repository', None),
    ({'packages'}, r'.', 'devtools.package_intel', None),
    ({'weather'}, r'.', 'data.weather_forecast', None),
    # finance and crypto
    ({'stocks'}, r'news', 'media.news_headlines', None),
    ({'stocks'}, r'quote|price|eod|intraday|bars|ohlc|tickers|exchanges|snapshot\.prices|live', 'finance.stock_quote', None),
    ({'stocks'}, r'.', 'finance.company_fundamentals', None),
    ({'crypto'}, r'^price', 'blockchain.spot_price', None),
    ({'crypto'}, r'^(coin|search)', 'blockchain.token_research', None),
    ({'crypto'}, r'.', 'blockchain.market_intel', None),
    ({'markets'}, r'forex', 'finance.exchange_rates', None),
    ({'markets'}, r'predictions', 'blockchain.prediction_markets', None),
    ({'markets'}, r'.', 'finance.stock_quote', None),
    ({'economics'}, r'.', 'finance.economic_data', None),
    ({'health'}, r'references', 'science.drug_label', None),
    ({'health'}, r'trials', 'science.literature_search', None),
    ({'research'}, r'papers', 'science.literature_search', None),
    ({'research'}, r'^deep', 'ai.web_research', None),
    # generation
    ({'image-gen'}, r'.', 'ai.image_generate', None),
    ({'voice-gen'}, r'generate|voices', 'ai.text_to_speech', None),
    ({'ai-judge'}, r'.', 'ai.llm_complete', None),
    ({'video-gen'}, r'.', None, 'video generation: no intent'),
    ({'music-gen'}, r'.', None, 'music generation: no intent'),
    ({'video-understand'}, r'.', None, 'video understanding: no intent'),
    ({'producthunt'}, r'.', None, 'product launches: no intent'),
    ({'wikipedia'}, r'.', None, 'encyclopedia lookup: no intent'),
    ({'stackoverflow'}, r'.', None, 'Q&A sites: no intent'),
    ({'ugc'}, r'.', None, 'stock clip marketplace: no intent'),
    ({'research'}, r'^sources', None, "vendor's own utility"),
    ('*', r'.', None, 'no rule'),
]


def map_job(job, platform):
    rest = job[len(platform) + 1:] if platform and job.startswith(platform + '.') else job
    for plats, pat, intent, why in RULES:
        if (plats == '*' or platform in plats) and re.search(pat, rest):
            return intent, why, f'{"*" if plats == "*" else ",".join(sorted(plats))[:40]} /{pat[:40]}/'
    return None, 'no rule', None


intents = {}
for f in sorted(glob.glob(os.path.join(REPO, 'ontology', 'intents', '*.yaml'))):
    t = open(f).read()
    intents[re.search(r'^id: (.+)$', t, re.M).group(1).strip()] = re.search(r'^label: (.+)$', t, re.M).group(1).strip()
for _, _, i, _ in RULES:
    assert i is None or i in intents, i

s5 = [json.loads(l) for l in open(os.path.join(ROOT, 'step5', 'jobs.jsonl'))]
s7 = {j['job']: j for j in map(json.loads, open(os.path.join(ROOT, 'step7', 'jobs.jsonl')))}
mapped = {}
with open(os.path.join(HERE, 'job_intents.jsonl'), 'w') as fo:
    for j in s5:
        intent, why, rule = map_job(j['job'], j['platform'])
        mapped[j['job']] = intent
        fo.write(json.dumps({'job': j['job'], 'platform': j['platform'], 'intent': intent, 'no_intent_reason': why,
                             'rule': rule, 'n_vendors': j['n_vendors'], 'n_calls': j['n_calls']}) + '\n')

# cross-check with OASIS's own bindings on Orthogonal's x402 endpoints
check = None
if len(sys.argv) > 1:
    idx = json.load(open(sys.argv[1]))
    bound = {(e['method'], (e['path'] or '').lower()): e['capabilities'] for e in idx
             if 'orthogonal.com' in (e['origin'] or '') and e['capabilities']}
    rows = {}
    for l in open(os.path.join(ROOT, 'step0', 'endpoints.jsonl')):
        r = json.loads(l)
        if r['catalog'] == 'orthogonal':
            rows[r['endpoint_id']] = (r['method'], (r['path'] or '').lower())
    pairs = collections.Counter()
    for l in open(os.path.join(ROOT, 'step5', 'listing_jobs.jsonl')):
        x = json.loads(l)
        if x['catalog'] != 'orthogonal' or x['endpoint_id'] not in rows or rows[x['endpoint_id']] not in bound:
            continue
        caps = bound[rows[x['endpoint_id']]]
        for jb in x['jobs']:
            mine = mapped.get(jb['job'])
            pairs[('agree' if mine in caps else 'no intent here' if mine is None else 'differ',
                   jb['job'], mine, ','.join(caps))] += 1
    check = {'orthogonal_listing_jobs_compared': sum(pairs.values()),
             'agree': sum(n for k, n in pairs.items() if k[0] == 'agree'),
             'differ': sum(n for k, n in pairs.items() if k[0] == 'differ'),
             'no_intent_here_but_oasis_binds': sum(n for k, n in pairs.items() if k[0] == 'no intent here'),
             'cases': [{'result': k[0], 'job': k[1], 'ours': k[2], 'oasis': k[3], 'n': n}
                       for k, n in sorted(pairs.items(), key=lambda x: (x[0][0], -x[1]))]}
    current = collections.Counter(c for e in idx for c in e['capabilities'])
else:
    current = collections.Counter()

# what each intent would offer
per = collections.defaultdict(lambda: {'jobs': [], 'vendors': set(), 'catalogs': collections.Counter(), 'calls': set(),
                                       'listings': 0, 'defaults': []})
for job, intent in mapped.items():
    if not intent:
        continue
    j7 = s7[job]
    p = per[intent]
    p['jobs'].append(job)
    for x in j7['listings']:
        p['vendors'].add(x['vendor'])
        p['calls'].add(x['call_id'])
        p['catalogs'][x['catalog']] += 1
        p['listings'] += 1
    if j7['default']:
        d = next(x for x in j7['listings'] if f"{x['catalog']}|{x['endpoint_id']}" == j7['default'])
        p['defaults'].append({'job': job, 'vendor': j7['default_vendor'], 'listing': j7['default'],
                              'usd_min_call': d['usd_min_call'], 'holds_over_credit_range': j7['holds_over_credit_range']})
with open(os.path.join(HERE, 'intents.jsonl'), 'w') as fo:
    for i in sorted(intents):
        p = per.get(i)
        fo.write(json.dumps({'intent': i, 'label': intents[i], 'current_index_endpoints': current.get(i, 0),
                             'catalog_jobs': sorted(p['jobs']) if p else [],
                             'catalog_vendors': len(p['vendors']) if p else 0,
                             'catalog_calls': len(p['calls']) if p else 0,
                             'catalog_listings': p['listings'] if p else 0,
                             'listings_by_catalog': dict(p['catalogs']) if p else {},
                             'defaults': sorted(p['defaults'], key=lambda d: d['job']) if p else []}) + '\n')

calls_of = {j['job']: j['n_calls'] for j in s5}
gaps = collections.Counter()
gap_calls = collections.Counter()
for l in open(os.path.join(HERE, 'job_intents.jsonl')):
    x = json.loads(l)
    if not x['intent']:
        gaps[x['no_intent_reason']] += 1
        gap_calls[x['no_intent_reason']] += x['n_calls']
summary = {
    'jobs': len(mapped), 'jobs_with_intent': sum(1 for v in mapped.values() if v),
    'multi_vendor_jobs': sum(1 for j in s5 if j['n_vendors'] > 1),
    'multi_vendor_jobs_with_intent': sum(1 for j in s5 if j['n_vendors'] > 1 and mapped[j['job']]),
    'calls_with_intent': sum(calls_of[j] for j, v in mapped.items() if v),
    'intents_offered': len(per), 'intents_total': len(intents),
    'intents_not_offered': sorted(set(intents) - set(per)),
    'jobs_by_intent': dict(collections.Counter(v for v in mapped.values() if v).most_common()),
    'no_intent_jobs_by_reason': dict(gaps.most_common()),
    'no_intent_calls_by_reason': dict(gap_calls.most_common()),
    'cross_check_with_oasis_bindings': {k: v for k, v in (check or {}).items() if k != 'cases'},
}
json.dump(summary, open(os.path.join(HERE, 'summary.json'), 'w'), indent=1)
if check:
    json.dump(check['cases'], open(os.path.join(HERE, 'oasis_crosscheck.json'), 'w'), indent=0)
print(json.dumps(summary, indent=1))
