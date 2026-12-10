"""Step 8: a rough look at what the calls without a job hold, for intents that no job reaches.

Most calls have no job (step 5 labels come from Treg), so the reviewed job table in
map_intents.py cannot give them an intent. This probe counts, per intent, the job-less calls
whose listing name or first line of description matches a few distinctive words. It is not a
binding and was not reviewed listing by listing: it only says whether the catalogs plausibly
sell something for an intent the job table leaves empty or nearly empty (weather and LLM
completion have one job each), so a switch knows what the binder
must cover. Counts are calls, not listings.

Inputs: step4/listings.jsonl, step5/listing_jobs.jsonl, step5/listing_text.json, step8/summary.json
Output: step8/gap_probe.json
"""
import collections, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')

PROBES = {
    'data.weather_forecast': r'\bweather|forecast\b(?!.*(sales|revenue|earnings))',
    'devtools.whois_lookup': r'\bwhois\b|\bdns (record|lookup)|\brdap\b',
    'devtools.tls_inspect': r'\b(ssl|tls) cert',
    'devtools.ip_lookup': r'\bip (address|lookup|geolocation|intelligence|reputation)|\bgeoip\b',
    'devtools.cve_lookup': r'\bcve\b|vulnerabilit',
    'devtools.threat_intel': r'threat intel|\bioc\b|malware|phishing',
    'maps.geocode': r'geocod',
    'maps.directions': r'\bdirections\b|\broute (between|planning)|travel time',
    'maps.timezone': r'time ?zone',
    'media.book_lookup': r'\bbooks?\b.*\b(isbn|author|title)|\bisbn\b',
    'media.sports_scores': r'\b(scores|fixtures|standings)\b.*\b(match|game|league|team)|\bsports?\b',
    'blockchain.rpc': r'json-rpc|\brpc\b',
    'blockchain.token_balance': r'(wallet|token) balance',
    'blockchain.onchain_analytics': r'on-?chain|smart money|wallet (activity|analytics|transactions)',
    'blockchain.defi_analytics': r'\bdefi\b|\btvl\b|yield',
    'blockchain.derivatives': r'funding rate|open interest|liquidation',
    'ai.llm_complete': r'chat completion|\bllm\b|language model',
    'ai.embeddings': r'\bembedding',
    'ai.speech_to_text': r'transcri(be|ption) (audio|speech)|speech[- ]to[- ]text',
    'ai.translate_text': r'\btranslat',
    'ai.ocr': r'\bocr\b',
    'ai.document_extract': r'(pdf|document|invoice|receipt) (parsing|extraction|extract)|parse (pdf|document)',
    'comms.send_email': r'send (an )?email',
    'comms.send_sms': r'\bsms\b',
    'gov.compliance_screen': r'sanction|\baml\b|\bpep\b|\bofac\b',
    'gov.ip_registry': r'\bpatent|trademark',
    'gov.spending': r'contract awards?|federal spending|procurement|\bgrants?\b',
    'gov.regulatory': r'federal register|regulation|rulemaking|\bstatute',
    'gov.records': r'court record|criminal record|public record',
    'gov.lei_lookup': r'\blei\b|legal entity identifier',
    'realestate.property_records': r'property (record|tax|owner|deed)|\bparcel\b|assessor',
    'travel.aviation': r'\bflights?\b|airport|\baviation',
    'science.scientific_lookup': r'\bgene\b|protein|chemical compound|pubchem|uniprot',
    'finance.equity_research': r'analyst (rating|estimate)|price target|equity research',
    'finance.trading_signals': r'trading signal',
    'data.holidays_lookup': r'public holiday',
    'data.country_lookup': r'country (data|info|metadata)',
    'data.natural_hazards': r'earthquake|wildfire|hurricane|flood',
    'web.markdown_extract': r'\bmarkdown\b',
}

summary = json.load(open(os.path.join(HERE, 'summary.json')))
missing = set(summary['intents_not_offered'])

text = json.load(open(os.path.join(ROOT, 'step5', 'listing_text.json')))
injob = set()
for l in open(os.path.join(ROOT, 'step5', 'listing_jobs.jsonl')):
    x = json.loads(l)
    if x['jobs']:
        injob.add((x['catalog'], x['endpoint_id']))
rows = [json.loads(l) for l in open(os.path.join(ROOT, 'step4', 'listings.jsonl'))]
has_job = collections.defaultdict(bool)
for r in rows:
    has_job[r['call_id']] |= (r['catalog'], r['endpoint_id']) in injob

hits = collections.defaultdict(lambda: {'calls': set(), 'catalogs': collections.Counter(), 'examples': []})
for r in rows:
    if has_job[r['call_id']]:
        continue
    t = text.get(f"{r['catalog']}|{r['endpoint_id']}")
    if not t:
        continue
    head = t[:200].lower()
    for intent, pat in PROBES.items():
        if re.search(pat, head):
            h = hits[intent]
            if r['call_id'] not in h['calls']:
                h['calls'].add(r['call_id'])
                h['catalogs'][r['catalog']] += 1
                if len(h['examples']) < 4:
                    h['examples'].append(f"{r['catalog']}|{r['endpoint_id']}")

out = {i: {'job_table_offers_it': i not in missing, 'job_less_calls_matching': len(hits[i]['calls']) if i in hits else 0,
           'by_catalog': dict(hits[i]['catalogs']) if i in hits else {},
           'examples': hits[i]['examples'] if i in hits else []} for i in sorted(PROBES)}
json.dump(out, open(os.path.join(HERE, 'gap_probe.json'), 'w'), indent=1)
for i, v in sorted(out.items(), key=lambda x: -x[1]['job_less_calls_matching']):
    print(f"{i:30} {v['job_less_calls_matching']:4}  {v['by_catalog']}  {v['examples'][:2]}")
