"""Ask Jev (TypeSafe's System One model) whether each candidate vendor call does an eval task.

    uv run python eval/catalog/label.py dist/eval-catalog/pairs.jsonl [--budget 3] [--match show-]

The pairs come from `node scripts/eval-catalog.mjs pools` (each query's candidates) or `run` (results it
could not score yet, dist/eval-catalog/unjudged.jsonl). Each pair is asked once, with two Nouls on the same
state (TypeSafe's reranking pattern: one request per query and candidate, the Noul's probability as the
grade):

  does_task  does the call return the data or perform the action the task asks for, for any site,
             vendor, country or league the task names?
  general    does the call serve any subject of that kind, rather than one website, company or region
             the task does not name? (Read only when does_task is yes; for the general-vs-narrow fix.)

Every answer is appended to eval/catalog/labels.jsonl, keyed by the question version and the exact
state, so reruns ask only what is new and the scorer (scripts/eval-catalog.mjs run) reads them there.

Requests go through the Vercel AI Gateway to the pinned typesafe-ai/jev-1.14.0, with the key and the
POST helper of syntalic's dogfooding/scripts/research_api.py, as .oasis-research/step8/jev_intents.py
does (AI_GATEWAY_API_KEY from the environment or dogfooding/.env; never printed).
"""
import argparse, hashlib, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.expanduser('~/dev/syntalic-labs/syntalic/dogfooding/scripts'))

GATEWAY = 'https://ai-gateway.vercel.sh/v4/ai/evaluation-model'
MODEL = 'typesafe-ai/jev-1.14.0'
VERSION = 'oasis-catalog-key-2'   # change it when the questions or the state change, so the cache asks again
# (2: the call must take what the task starts from; version 1 said social-video transcripts transcribe your audio file)
LABELS = os.path.join(HERE, 'labels.jsonl')

QUESTIONS = {
    'does_task': {
        'type': 'boolean',   # the gateway's `boolean` is TypeSafe's Noul
        'instructions': 'Does `api_call` do `task`? `task` is what an agent asked for in plain words. '
                        '`api_call.listing` is how a catalog of paid APIs describes one call: its name, then '
                        'what it returns or does.',
        'criteria': {
            'true': 'Calling it returns the data or performs the action that `task` asks for. When `task` names '
                    'a site, platform, vendor, country, league or kind of subject, the call covers that one. When '
                    '`task` says what it starts from (an audio file, a domain, a flight number), the call takes it.',
            'false': 'It returns other data or does another job; or it covers a different site, platform, '
                     'vendor, country, league or kind of subject than `task` names; or it needs something other '
                     'than what `task` starts from (a social-video link when the task has its own audio file); or '
                     'it only reads one detail, status or setting around the task. Being on the same topic is not '
                     'enough.',
        },
    },
    'general': {
        'type': 'boolean',
        'instructions': 'Does `api_call` work for any subject of the kind `task` asks about, rather than only '
                        'one website, company, city or region that `task` does not name?',
        'criteria': {
            'true': 'It serves any subject of that kind, or the one site, vendor or place that `task` names.',
            'false': 'It serves only one website, company, brand, city, region or country that `task` does '
                     'not name.',
        },
    },
}


def state(p):
    return {'task': p['query'], 'api_call': {'vendor': p['vendor'], 'listing': p['text']}}


def key(p):
    blob = json.dumps({'v': VERSION, 'q': QUESTIONS, 'state': state(p)}, sort_keys=True)
    return hashlib.sha1(blob.encode()).hexdigest()


def load_done():
    done = set()
    if os.path.exists(LABELS):
        for l in open(LABELS):
            done.add(json.loads(l)['k'])
    return done


def ask(api_key, p):
    from research_api import post
    headers = {'Authorization': f'Bearer {api_key}', 'ai-gateway-protocol-version': '0.0.1',
               'ai-evaluation-model-specification-version': '4', 'ai-model-id': MODEL}
    body = {'state': state(p), 'questions': QUESTIONS}
    for attempt in range(5):
        try:
            resp, ms = post(GATEWAY, body, headers, timeout=60)
            break
        except (RuntimeError, OSError) as e:   # post() retries 429/5xx; a read timeout arrives as TimeoutError
            retry = isinstance(e, OSError) or any(s in str(e) for s in ('529', '429', 'timed out', '503', '502'))
            if attempt == 4 or not retry:
                return {'error': f'{type(e).__name__}: {e}'[:300]}
            time.sleep(5 * (attempt + 1))
    a = resp.get('answers') or {}
    prob = lambda q: (a.get(q) or {}).get('probability')
    meta = resp.get('providerMetadata') or {}
    return {'does_task': prob('does_task'), 'general': prob('general'),
            'cost': float((meta.get('gateway') or {}).get('cost') or 0), 'model': resp.get('model'), 'ms': ms}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pairs')
    ap.add_argument('--budget', type=float, default=3.0, help='stop once this many dollars are spent')
    ap.add_argument('--match', help='only pairs whose query id contains this')
    ap.add_argument('--workers', type=int, default=8)
    a = ap.parse_args()
    from research_api import api_key
    key_ = api_key('AI_GATEWAY_API_KEY')
    pairs = [json.loads(l) for l in open(a.pairs) if l.strip()]
    if a.match:
        pairs = [p for p in pairs if a.match in p['qid']]
    done = load_done()
    todo, seen = [], set()
    for p in pairs:
        k = key(p)
        if k not in done and k not in seen:
            seen.add(k)
            todo.append((k, p))
    print(f'{len(pairs)} pairs, {len(pairs) - len(todo)} already judged, {len(todo)} to ask (budget ${a.budget})', flush=True)
    spent, n, errors = 0.0, 0, 0
    with open(LABELS, 'a') as fo, ThreadPoolExecutor(a.workers) as pool:
        for i in range(0, len(todo), 200):
            if spent >= a.budget:
                print(f'budget reached at ${spent:.4f}; stopping', flush=True)
                break
            chunk = todo[i:i + 200]
            for (k, p), res in zip(chunk, pool.map(lambda kp: ask(key_, kp[1]), chunk)):
                if 'error' in res or res.get('does_task') is None:
                    errors += 1
                    print('  error', p['qid'], p['call_id'], (res.get('error') or 'no answer')[:200], flush=True)
                    continue
                spent += res['cost']
                n += 1
                fo.write(json.dumps({'k': k, 'v': VERSION, 'qid': p['qid'], 'query': p['query'], 'call_id': p['call_id'],
                                     'does_task': round(res['does_task'], 4),
                                     'general': None if res['general'] is None else round(res['general'], 4),
                                     'cost': res['cost'], 'model': res['model']}) + '\n')
            fo.flush()
            print(f'  {n}/{len(todo)} asked, ${spent:.4f} spent, {errors} errors', flush=True)
    print(f'done: {n} asked, ${spent:.4f}, {errors} errors')


if __name__ == '__main__':
    main()
