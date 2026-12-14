"""Step 8: ask Jev (TypeSafe's System One model) which OASIS intent each call without a job does.

The reviewed rule table in map_intents.py covers only calls with a job (step 5 jobs come from Treg
labels). The other 8,416 calls have only their catalog text. This script asks Jev, per call, which
of OASIS's curated intents (104 since the 2026-12-11 rebuild) the call performs, and whether any of them fits at all.

    uv run --with pyyaml python jev_intents.py calibrate [--designs A,B] [--budget 0.5]
    uv run --with pyyaml python jev_intents.py run --design B [--budget 4.5]
    uv run --with pyyaml python jev_intents.py report [<index extract>]
    uv run --with pyyaml python jev_intents.py compact

calibrate asks about a fixed sample of calls that have a job, whose intent (or none) the rule table
already decided, and compares Jev's answers with it. run asks about every call without a job.
report reads only the cache and writes the outputs; it makes no request. Given the index extract
(extract_index.py), it also compares Jev's intents with OASIS's current bindings on Orthogonal's
listings. compact drops near-zero probabilities from a cache written before answers were trimmed.

report applies DECISION (the thresholds chosen from the calibration), then two rules from the hand
checks: a call left out whose two orders agree at CANDIDATE_P is written as a `candidate`, and an
intent in DEMOTE (read too literally) becomes a candidate too. Every call keeps its raw pick,
probability, order agreement and Noul, so other thresholds need no new request.

Designs (both ask the Choice twice, with the options in opposite orders, because Jev can lean to
the first option; an answer counts only when both orders pick it):
  A  the intents are the Choice options, each with its label and description, plus a `none` option.
  B  the intents are in the state as `task_categories`; the Choice options are their ids; a
     companion Noul asks whether the call does any of them (docs: patterns/companion-noul).
  C  as B, with each description cut to its first sentences (about 200 characters), which costs less.

Requests go through the Vercel AI Gateway to the pinned typesafe-ai/jev-1.14.0, with the key and
the POST helper of syntalic's dogfooding/scripts/research_api.py (AI_GATEWAY_API_KEY from the
environment or dogfooding/.env; never printed). Every answer is cached in jev_cache.jsonl, keyed by
the design, the question version and the exact state, so report and reruns need no request.

Inputs: step4/listings.jsonl, step5/listing_jobs.jsonl, step5/listing_text.json,
        step8/job_intents.jsonl, ontology/intents/*.yaml
Outputs: step8/jev_cache.jsonl, step8/jev_calibration.json, step8/jev_call_intents.jsonl,
         step8/jev_summary.json
"""
import argparse, collections, glob, hashlib, json, os, random, sys, time
from concurrent.futures import ThreadPoolExecutor

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
REPO = os.path.join(ROOT, '..')
sys.path.insert(0, os.path.expanduser('~/dev/syntalic-labs/syntalic/dogfooding/scripts'))

GATEWAY = 'https://ai-gateway.vercel.sh/v4/ai/evaluation-model'
MODEL = 'typesafe-ai/jev-1.14.0'
VERSION = 'oasis-intent-2'   # change it when the questions or the state change, so the cache asks again
# (2: the rebuilt list of 2026-12-11, 16 intents added and 25 removed)
CACHE = os.path.join(HERE, 'jev_cache.jsonl')
SEED = 8

# ---------------------------------------------------------------- data

intents = {}
for f in sorted(glob.glob(os.path.join(REPO, 'ontology', 'intents', '*.yaml'))):
    d = yaml.safe_load(open(f))
    intents[d['id']] = {'label': d['label'].strip(), 'description': ' '.join(d['description'].split())}
IDS = sorted(intents)

text = json.load(open(os.path.join(ROOT, 'step5', 'listing_text.json')))
listing_jobs = {}
for l in open(os.path.join(ROOT, 'step5', 'listing_jobs.jsonl')):
    x = json.loads(l)
    listing_jobs[(x['catalog'], x['endpoint_id'])] = [j['job'] for j in x['jobs']]
job_intent = {}
for l in open(os.path.join(HERE, 'job_intents.jsonl')):
    x = json.loads(l)
    job_intent[x['job']] = (x['intent'], x['no_intent_reason'])
calls = collections.defaultdict(list)
for l in open(os.path.join(ROOT, 'step4', 'listings.jsonl')):
    r = json.loads(l)
    calls[r['call_id']].append(r)


def call_text(cid):
    """The longest catalog text among the call's listings (step 5 caps each at 400 characters)."""
    ts = sorted({text.get(f"{r['catalog']}|{r['endpoint_id']}") or '' for r in calls[cid]}, key=lambda t: (-len(t), t))
    return ts[0]


def call_jobs(cid):
    return sorted({j for r in calls[cid] for j in listing_jobs.get((r['catalog'], r['endpoint_id']), [])})


def short(desc, cap=200):
    """The description's first sentences, up to about cap characters (design C)."""
    out = ''
    for s in desc.replace('. ', '.\n').split('\n'):
        if out and len(out) + len(s) > cap:
            break
        out = (out + ' ' + s).strip()
    return out


def state(cid, design):
    st = {'api_call': {'vendor': calls[cid][0]['vendor'], 'catalog_listing': call_text(cid)}}
    if design == 'B':
        st['task_categories'] = {i: f"{intents[i]['label']}. {intents[i]['description']}" for i in IDS}
    if design == 'C':
        st['task_categories'] = {i: short(intents[i]['description']) for i in IDS}
    return st

# ---------------------------------------------------------------- questions

ASK_A = ('Which task does `api_call` perform for the agent that calls it? `api_call.catalog_listing` is how a '
         'catalog lists the call: its name, then what it returns. Pick `none` when no other option describes '
         'the call\'s main task.')
NONE_A = {'task': 'None of the other options',
          'covers': 'The call does a task that no other option describes, such as managing the caller\'s own '
                    'account, ads or posts, SEO keyword and backlink data, or a niche dataset no option names.'}
ASK_B = ('Which entry of `task_categories` best describes the task `api_call` performs for the agent that calls it? '
         '`api_call.catalog_listing` is how a catalog lists the call: its name, then what it returns. Each option is '
         'the key of one entry of `task_categories`.')
NOUL_B = {'instructions': 'Does `api_call` perform one of the tasks described in `task_categories`? '
                          '`api_call.catalog_listing` is how a catalog lists the call: its name, then what it returns.',
          'criteria': {'true': 'One entry of `task_categories` describes the main task of the call, including what '
                               'it returns and what it is used for.',
                       'false': 'No entry of `task_categories` describes the main task of the call; the nearest '
                                'entry is about a different kind of data or action.'}}


def questions(design):
    if design == 'A':
        opts = {i: {'task': intents[i]['label'], 'covers': intents[i]['description']} for i in IDS}
        opts['none'] = NONE_A
        fwd = opts
        rev = dict(reversed(list(opts.items())))
        return {'intent': {'type': 'choice', 'instructions': ASK_A, 'criteria': fwd},
                'intent_r': {'type': 'choice', 'instructions': ASK_A, 'criteria': rev}}
    fwd = {i: None for i in IDS}
    rev = {i: None for i in reversed(IDS)}
    return {'intent': {'type': 'choice', 'instructions': ASK_B, 'criteria': fwd},
            'intent_r': {'type': 'choice', 'instructions': ASK_B, 'criteria': rev},
            'any_fits': {'type': 'boolean', **NOUL_B}}


def cache_key(cid, design):
    blob = json.dumps({'v': VERSION, 'design': design, 'state': state(cid, design)}, sort_keys=True)
    return hashlib.sha1(blob.encode()).hexdigest()

# ---------------------------------------------------------------- requests


def load_cache():
    out = {}
    if os.path.exists(CACHE):
        for l in open(CACHE):
            c = json.loads(l)
            out[c['k']] = c
    return out


def trim(answers):
    """Drop Choice probabilities under 0.0005: they change no pick (the top of 114 options is at least
    1/114) and they are most of the cache's size."""
    for q in answers.values():
        if 'probabilities' in q:
            q['probabilities'] = {k: v for k, v in q['probabilities'].items() if v >= 0.0005}
    return answers


def compact():
    """trim() every cached answer, for a cache written before ask() trimmed its answers."""
    rows = [json.loads(l) for l in open(CACHE)]
    with open(CACHE + '.tmp', 'w') as fo:
        for c in rows:
            c['answers'] = trim(c['answers'])
            fo.write(json.dumps(c) + '\n')
    os.replace(CACHE + '.tmp', CACHE)


def prune():
    """Drop cached answers the current VERSION would never read (an older question set). They stay in
    git history; the 2026-12-11 rebuild of the category list made version 1's answers unreachable."""
    rows = [json.loads(l) for l in open(CACHE)]
    keep = [c for c in rows if c['k'] == cache_key(c['call_id'], c['design'])]
    with open(CACHE + '.tmp', 'w') as fo:
        for c in keep:
            fo.write(json.dumps(c) + '\n')
    os.replace(CACHE + '.tmp', CACHE)
    print(f'prune: kept {len(keep)} of {len(rows)} cached answers (version {VERSION})')


def ask(key, cid, design):
    from research_api import post
    headers = {'Authorization': f'Bearer {key}', 'ai-gateway-protocol-version': '0.0.1',
               'ai-evaluation-model-specification-version': '4', 'ai-model-id': MODEL}
    body = {'state': state(cid, design), 'questions': questions(design)}
    for attempt in range(5):
        try:
            resp, ms = post(GATEWAY, body, headers, timeout=60)
            break
        except (RuntimeError, OSError) as e:   # post() retries 429/5xx; a read timeout arrives as TimeoutError
            retry = isinstance(e, OSError) or any(s in str(e) for s in ('529', '429', 'timed out', '503', '502'))
            if attempt == 4 or not retry:
                return {'error': f'{type(e).__name__}: {e}'[:300]}
            time.sleep(5 * (attempt + 1))
    meta = resp.get('providerMetadata') or {}
    return {'answers': trim(resp.get('answers') or {}), 'confidence': (meta.get('typesafe') or {}).get('confidence') or {},
            'cost': float((meta.get('gateway') or {}).get('cost') or 0), 'model': resp.get('model'),
            'usage': resp.get('usage'), 'ms': ms}


def ask_many(cids, design, budget, workers=8):
    from research_api import api_key
    key = api_key('AI_GATEWAY_API_KEY')
    cache = load_cache()
    todo = [c for c in cids if cache_key(c, design) not in cache]
    spent, done, errors = 0.0, 0, 0
    print(f'{design}: {len(cids)} calls, {len(cids) - len(todo)} cached, {len(todo)} to ask (budget ${budget})', flush=True)
    with open(CACHE, 'a') as fo, ThreadPoolExecutor(workers) as pool:
        for i in range(0, len(todo), 200):
            if spent >= budget:
                print(f'budget reached at ${spent:.4f}; stopping', flush=True)
                break
            chunk = todo[i:i + 200]
            for cid, res in zip(chunk, pool.map(lambda c: ask(key, c, design), chunk)):
                if 'error' in res:
                    errors += 1
                    print('  error', cid, res['error'][:200], flush=True)
                    continue
                spent += res['cost']
                done += 1
                fo.write(json.dumps({'k': cache_key(cid, design), 'call_id': cid, 'design': design, **res}) + '\n')
            fo.flush()
            print(f'  {done}/{len(todo)} asked, ${spent:.4f} spent, {errors} errors', flush=True)
    return spent

# ---------------------------------------------------------------- reading answers


def combine(c):
    """Both orders' Choice answers -> pick, mean probability, whether the orders agree; plus the Noul."""
    a, b = c['answers'].get('intent') or {}, c['answers'].get('intent_r') or {}
    pa, pb = a.get('probabilities') or {}, b.get('probabilities') or {}
    top = lambda p: max(sorted(p), key=p.get) if p else None
    avg = {k: (pa.get(k, 0) + pb.get(k, 0)) / 2 for k in set(pa) | set(pb)}
    pick = top(avg)
    second = sorted(avg.values(), reverse=True)[1] if len(avg) > 1 else 0
    noul = (c['answers'].get('any_fits') or {}).get('probability')   # the gateway's `boolean` is TypeSafe's Noul
    return {'pick': pick, 'p': round(avg.get(pick, 0), 4), 'p_second': round(second, 4),
            'orders_agree': top(pa) == top(pb), 'top_fwd': top(pa), 'top_rev': top(pb),
            'any_fits': None if noul is None else round(noul, 4),
            'confidence': [c['confidence'].get('intent'), c['confidence'].get('intent_r')]}


def decide(r, design, p_min, noul_min):
    """The intent Jev gives the call, or None: both orders agree, the pick's mean probability reaches
    p_min, and (design A) the pick is not `none`, or (design B) the companion Noul reaches noul_min."""
    if not r['orders_agree'] or r['p'] < p_min:
        return None
    if design == 'A':
        return None if r['pick'] == 'none' else r['pick']
    return r['pick'] if (r['any_fits'] or 0) >= noul_min else None

# ---------------------------------------------------------------- calibration sample


def labelled():
    """Calls with a job whose jobs all got the same decision from the rule table: {call_id: intent or None}."""
    out = {}
    for cid in calls:
        js = call_jobs(cid)
        if not js:
            continue
        decided = {job_intent[j][0] for j in js if j in job_intent}
        if len(decided) == 1 and all(j in job_intent for j in js):
            out[cid] = decided.pop()
    return out


def sample():
    """At most 4 calls per intent the rules gave, and 60 calls the rules gave none (at most 4 per reason)."""
    lab = labelled()
    rng = random.Random(SEED)
    by_intent, by_reason = collections.defaultdict(list), collections.defaultdict(list)
    for cid in sorted(lab):
        if lab[cid]:
            by_intent[lab[cid]].append(cid)
        else:
            reasons = {job_intent[j][1] for j in call_jobs(cid)}
            by_reason[sorted(reasons)[0]].append(cid)
    pos = [c for i in sorted(by_intent) for c in rng.sample(by_intent[i], min(4, len(by_intent[i])))]
    neg = [c for r in sorted(by_reason) for c in rng.sample(by_reason[r], min(4, len(by_reason[r])))]
    rng.shuffle(neg)
    return pos, neg[:60], lab


def calibrate(designs, budget):
    pos, neg, lab = sample()
    cids = pos + neg
    for d in designs:
        ask_many(cids, d, budget / len(designs))
    cache = load_cache()
    report = {'n_with_intent': len(pos), 'n_none': len(neg), 'designs': {}}
    for d in designs:
        rows = []
        for cid in cids:
            c = cache.get(cache_key(cid, d))
            if c:
                rows.append((cid, lab[cid], combine(c), c['cost']))
        grid = []
        for p_min in (0.0, 0.4, 0.5, 0.6, 0.7, 0.8):
            for noul_min in ((0.0,) if d == 'A' else (0.0, 0.3, 0.5, 0.7)):
                given = [(cid, l, decide(r, d, p_min, noul_min)) for cid, l, r, _ in rows]
                pos_rows = [g for g in given if g[1]]
                neg_rows = [g for g in given if not g[1]]
                right = sum(1 for g in pos_rows if g[2] == g[1])
                wrong = sum(1 for g in pos_rows if g[2] and g[2] != g[1])
                false_pos = sum(1 for g in neg_rows if g[2])
                assigned = sum(1 for g in given if g[2])
                grid.append({'p_min': p_min, 'noul_min': noul_min,
                             'with_intent_right': right, 'with_intent_wrong': wrong,
                             'with_intent_left_out': len(pos_rows) - right - wrong,
                             'none_given_an_intent': false_pos,
                             'precision': round(right / assigned, 3) if assigned else None})
        raw_right = sum(1 for _, l, r, _ in rows if l and r['pick'] == l)
        report['designs'][d] = {
            'asked': len(rows), 'cost_usd': round(sum(r[3] for r in rows), 5),
            'cost_per_call': round(sum(r[3] for r in rows) / max(1, len(rows)), 6),
            'orders_agree': sum(1 for _, _, r, _ in rows if r['orders_agree']),
            'top_pick_right_with_intent': raw_right,
            'grid': grid,
            'misses': [{'call_id': cid, 'rules': l, 'jev': r['pick'], 'p': r['p'], 'agree': r['orders_agree'],
                        'any_fits': r['any_fits']}
                       for cid, l, r, _ in rows if (l or None) != (r['pick'] if r['pick'] != 'none' else None)],
        }
    json.dump(report, open(os.path.join(HERE, 'jev_calibration.json'), 'w'), indent=1)
    for d, x in report['designs'].items():
        print(f"\n{d}: {x['asked']} asked, ${x['cost_usd']} (${x['cost_per_call']}/call), orders agree {x['orders_agree']}, "
              f"top pick = rules on {x['top_pick_right_with_intent']}/{len(pos)}")
        for g in x['grid']:
            print('  ', g)

# ---------------------------------------------------------------- full run and report


def nojob():
    return sorted(c for c in calls if not call_jobs(c))


# Set from jev_calibration.json before the run: C matched B and A within a few calls at a third of A's
# cost; p_min 0.5 with noul_min 0.5 kept 72 of 112 rule intents right, 5 different, and gave 5 of 60
# rule-none calls an intent. Two-tier rules moved a few calls either way, so the single rule stays.
DECISION = {'design': 'C', 'p_min': 0.5, 'noul_min': 0.5}
# Hand checks after the run (HANDOVER.md, step 8): 48 of 50 random calls given an intent were right; of 30
# left without one, about 9 should have had one, mostly a confident pick with a low Noul. A call left out
# whose two orders agree at CANDIDATE_P or more is written as a candidate, not an intent: 19 of 25 were right.
CANDIDATE_P = 0.9
# Intents whose name Jev reads literally, found by reading every call given them: written as candidates.
# Version 1 demoted agent.marketplace (read literally: registered agents, real-estate agents, pet sitters, chefs and
# design marketplaces; 2 of 22 were agent marketplaces). The intent was removed in the 2026-12-11 rebuild.
DEMOTE = {}


THIN = ('blockchain.token_balance', 'ai.document_extract', 'finance.trading_signals')


def crosscheck(index_path, given_by_call):
    """Jev's intent against OASIS's current bindings, for the Orthogonal listings of job-less calls that
    the current index holds (matched by method and path, as map_intents.py does). OASIS's bindings come
    from its own semantic binder on the crawl, so they are a second opinion, not ground truth."""
    idx = json.load(open(index_path))
    bound = {(e['method'], (e['path'] or '').lower()): e['capabilities'] for e in idx
             if 'orthogonal.com' in (e['origin'] or '')}
    where = {}
    for l in open(os.path.join(ROOT, 'step0', 'endpoints.jsonl')):
        r = json.loads(l)
        if r['catalog'] == 'orthogonal':
            where[r['endpoint_id']] = (r['method'], (r['path'] or '').lower())
    out = collections.Counter()
    cases = collections.Counter()
    for cid, mine in given_by_call.items():
        for r in calls[cid]:
            if r['catalog'] != 'orthogonal' or where.get(r['endpoint_id']) not in bound:
                continue
            caps = bound[where[r['endpoint_id']]]
            k = ('both none' if not mine and not caps else 'jev none, oasis binds' if not mine else
                 'jev intent, oasis unbound' if not caps else 'agree' if mine in caps else 'differ')
            out[k] += 1
            if k in ('differ', 'jev intent, oasis unbound', 'jev none, oasis binds'):
                cases[(k, mine, ','.join(caps))] += 1
    return {'orthogonal_listings_compared': sum(out.values()), **dict(out.most_common()),
            'top_cases': [{'result': k[0], 'jev': k[1], 'oasis': k[2], 'n': n} for k, n in cases.most_common(40)]}


def report(index_path=None):
    d, p_min, noul_min = DECISION['design'], DECISION['p_min'], DECISION['noul_min']
    cache = load_cache()
    cids = nojob()
    per_intent, per_catalog = collections.Counter(), collections.defaultdict(collections.Counter)
    thin = {i: {'given': [], 'top_pick_only': 0} for i in THIN}
    given_by_call = {}
    per_candidate = collections.Counter()
    asked = given = 0
    cost = 0.0
    with open(os.path.join(HERE, 'jev_call_intents.jsonl'), 'w') as fo:
        for cid in cids:
            c = cache.get(cache_key(cid, d))
            if not c:
                fo.write(json.dumps({'call_id': cid, 'asked': False}) + '\n')
                continue
            asked += 1
            cost += c['cost']
            r = combine(c)
            intent = decide(r, d, p_min, noul_min)
            demoted = DEMOTE.get(intent)
            if demoted:
                intent = None
            cats = sorted({x['catalog'] for x in calls[cid]})
            key = cats[0] if len(cats) == 1 else 'several'
            per_catalog[key]['asked'] += 1
            given_by_call[cid] = intent
            if intent:
                given += 1
                per_intent[intent] += 1
                per_catalog[key]['given'] += 1
            candidate = (r['pick'] if not intent and r['orders_agree'] and (r['p'] >= CANDIDATE_P or demoted)
                         and r['pick'] != 'none' else None)
            if candidate:
                per_candidate[candidate] += 1
            if intent in thin:
                thin[intent]['given'].append(cid)
            elif r['pick'] in thin:
                thin[r['pick']]['top_pick_only'] += 1
            fo.write(json.dumps({'call_id': cid, 'catalogs': cats, 'intent': intent, 'candidate': candidate,
                                 **({'demoted': demoted} if demoted else {}), **r}) + '\n')
    rules = json.load(open(os.path.join(HERE, 'summary.json')))
    no_job_reaches = set(rules['intents_not_offered'])
    summary = {'design': d, 'p_min': p_min, 'noul_min': noul_min, 'model': MODEL, 'question_version': VERSION,
               'calls_without_job': len(cids), 'asked': asked, 'given_an_intent': given, 'cost_usd': round(cost, 4),
               'by_catalog': {k: dict(v) for k, v in sorted(per_catalog.items())},
               'by_intent': dict(per_intent.most_common()),
               'demoted': DEMOTE, 'candidate_p': CANDIDATE_P, 'candidates': sum(per_candidate.values()),
               'candidates_by_intent': dict(per_candidate.most_common()),
               'intents_never_given': [i for i in IDS if not per_intent[i]],
               'intents_no_job_reaches_that_jev_fills': {i: per_intent[i] for i in sorted(no_job_reaches) if per_intent[i]},
               'intents_neither_reaches': sorted(i for i in no_job_reaches if not per_intent[i]),
               'thin_intents': {i: {'given': len(v['given']), 'calls': v['given'][:20],
                                    'top_pick_but_below_threshold': v['top_pick_only']} for i, v in thin.items()}}
    if index_path:
        summary['crosscheck_with_oasis_bindings'] = crosscheck(index_path, given_by_call)
    json.dump(summary, open(os.path.join(HERE, 'jev_summary.json'), 'w'), indent=1)
    print(json.dumps({k: v for k, v in summary.items() if k not in ('by_intent',)}, indent=1)[:6000])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('calibrate'); c.add_argument('--designs', default='A,B'); c.add_argument('--budget', type=float, default=0.5)
    r = sub.add_parser('run'); r.add_argument('--design', default=DECISION['design']); r.add_argument('--budget', type=float, default=4.5)
    r.add_argument('--limit', type=int)
    rp = sub.add_parser('report'); rp.add_argument('index', nargs='?', help='index extract from extract_index.py, for the cross-check')
    sub.add_parser('pilot')
    sub.add_parser('compact')
    sub.add_parser('prune')
    a = ap.parse_args()
    if a.cmd == 'calibrate':
        calibrate(a.designs.split(','), a.budget)
    elif a.cmd == 'run':
        cids = nojob()
        ask_many(cids[:a.limit] if a.limit else cids, a.design, a.budget)
        report()
    elif a.cmd == 'prune':
        prune()
    elif a.cmd == 'pilot':
        pos, neg, lab = sample()
        print(len(pos), 'with intent,', len(neg), 'none; labelled calls', len(lab), '; calls without job', len(nojob()))
        for d in ('A', 'B'):
            n = len(json.dumps({'state': state(pos[0], d), 'questions': questions(d)}))
            print(d, 'request chars', n)
    elif a.cmd == 'compact':
        compact()
    else:
        report(a.index)


if __name__ == '__main__':
    main()
