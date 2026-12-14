"""Text match, evaluated and NOT used: can a listing with no label take the Treg label of
its nearest labelled neighbours? On 2026-12-10, with local MiniLM, no: the best precision on
the held-out check was 0.80 at 3.7% recall (text_eval.json). Most misses are sibling labels
(companies.search vs companies.search.count, post detail vs user posts). build_jobs.py does
not read this. Rerun with a stronger embedding model before trying again.

Every Treg listing with a capability label is an exemplar. A query is any other listing.
Neighbours on the query's own step 4 call never count. A label is allowed only when its
platform fits the query: a generic platform (people, web, stocks ...) for an API vendor,
never for a site's own data; a brand platform (tiktok, amazon, google-ads ...) only when
its words appear in the query's name, path or text, or the site is that platform.
Among the K nearest allowed exemplars, the label with the highest similarity wins when
that similarity is at least T and beats the next label by at least M.

T and M are chosen on a held-out check: Orthogonal, Monid and Alexandria listings whose
step 4 call carries exactly one Treg label, scored as if that label were unknown.

  uv run --with numpy python match_text.py <vectors.bin>      (vectors from embed.mjs)

Writes step5/text_eval.json.
"""
import collections, json, os, re, sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
K = 10
GRID_T = [0.55, 0.6, 0.65, 0.7, 0.75, 0.8]
GRID_M = [0.0, 0.02, 0.04, 0.06]
TARGET_PRECISION = 0.9
GENERIC = {'people', 'companies', 'web', 'stocks', 'jobs', 'crypto', 'image-gen', 'video-gen', 'voice-gen',
           'music-gen', 'creators', 'places', 'ads', 'research', 'ugc', 'ai-judge', 'health', 'markets',
           'packages', 'weather', 'economics', 'video-understand', 'ai-search'}

vec_file = sys.argv[1]
keys = json.load(open(vec_file + '.keys.json'))
V = np.fromfile(vec_file, dtype=np.float32).reshape(len(keys), 384)
kidx = {k: i for i, k in enumerate(keys)}
texts = json.load(open(os.path.join(HERE, 'listing_text.json')))
treg = json.load(open(os.path.join(HERE, 'treg_capabilities.json')))
rows = {}
for l in open(os.path.join(ROOT, 'step0', 'endpoints.jsonl')):
    r = json.loads(l)
    rows.setdefault(f"{r['catalog']}|{r['endpoint_id']}", r)
call = {}
for l in open(os.path.join(ROOT, 'step4', 'listings.jsonl')):
    x = json.loads(l)
    call[f"{x['catalog']}|{x['endpoint_id']}"] = x['call_id']


def words(s):
    return set(w for w in re.split(r'[^a-z0-9]+', str(s or '').lower()) if w)


def host_platform(provider):
    parts = provider.split('-')
    tlds = {'com', 'net', 'org', 'io', 'gov', 'edu', 'info', 'biz', 'co', 'ai', 'app', 'dev', 'me', 'tv', 'xyz', 'int'}
    if len(parts) >= 2 and (parts[-1] in tlds or len(parts[-1]) == 2):
        return [p for p in parts if p not in ('www', 'm')][0]
    return None


ex = [k for k in keys if k.startswith('treg|') and (treg.get(k.split('|', 1)[1]) or {}).get('capability')]
ex_label = np.array([treg[k.split('|', 1)[1]]['capability'] for k in ex])
ex_plat = [treg[k.split('|', 1)[1]]['platform'] for k in ex]
ex_call = np.array([call[k] for k in ex])
E = V[[kidx[k] for k in ex]]
plat_words = {p: set(p.split('-')) for p in set(ex_plat)}
ex_generic = np.array([p in GENERIC for p in ex_plat])


def allowed_mask(k):
    r = rows[k]
    site = host_platform(r['endpoint_id'].split('#')[0]) if r['catalog'] == 'alexandria' else None
    qw = words(texts.get(k)) | words(r['endpoint_id']) | words(r['path']) | words(r['source'])
    if site:
        qw.add(site)
    ok = {p: (p not in GENERIC and pw <= qw) or (p in GENERIC and not site) for p, pw in plat_words.items()}
    return np.array([ok[p] for p in ex_plat])


def score(k):
    q = V[kidx[k]]
    sims = E @ q
    mask = allowed_mask(k) & (ex_call != call[k])
    if not mask.any():
        return None
    idx = np.where(mask)[0]
    top = idx[np.argsort(-sims[idx])[:K]]
    best = {}
    for i in top:
        best.setdefault(ex_label[i], float(sims[i]))
    ranked = sorted(best.items(), key=lambda x: -x[1])
    first = ranked[0]
    second = ranked[1] if len(ranked) > 1 else (None, 0.0)
    return {'label': first[0], 'sim': round(first[1], 4), 'second': second[0], 'margin': round(first[1] - second[1], 4),
            'neighbour': ex[int(top[0])]}


# held-out check
call_labels = collections.defaultdict(set)
for k in ex:
    call_labels[call[k]].add(treg[k.split('|', 1)[1]]['capability'])
held = [k for k in keys if not k.startswith('treg|') and len(call_labels.get(call[k], ())) == 1]
held_scores = {k: score(k) for k in held}
truth = {k: next(iter(call_labels[call[k]])) for k in held}
grid = []
for t in GRID_T:
    for m in GRID_M:
        acc = [k for k, s in held_scores.items() if s and s['sim'] >= t and s['margin'] >= m]
        right = sum(held_scores[k]['label'] == truth[k] for k in acc)
        grid.append({'T': t, 'M': m, 'accepted': len(acc), 'right': right,
                     'precision': round(right / len(acc), 3) if acc else None,
                     'recall': round(right / len(held), 3)})
good = [g for g in grid if g['precision'] and g['precision'] >= TARGET_PRECISION]
chosen = max(good, key=lambda g: (g['recall'], -g['T'])) if good else max(grid, key=lambda g: g['precision'] or 0)
T, M = chosen['T'], chosen['M']
by_cat = collections.Counter()
for k, s in held_scores.items():
    if s and s['sim'] >= T and s['margin'] >= M:
        by_cat[(k.split('|')[0], s['label'] == truth[k])] += 1
wrong = [{'listing': k, 'truth': truth[k], **held_scores[k]} for k in held
         if held_scores[k] and held_scores[k]['sim'] >= T and held_scores[k]['margin'] >= M
         and held_scores[k]['label'] != truth[k]]

report = {'model': 'Xenova/all-MiniLM-L6-v2 (local, mean pooled, normalized)', 'K': K, 'chosen': chosen,
          'target_precision': TARGET_PRECISION, 'held_out_listings': len(held),
          'held_out_by_catalog_at_chosen': {f'{c} {"right" if ok else "wrong"}': n for (c, ok), n in sorted(by_cat.items())},
          'grid': grid, 'wrong_at_chosen': wrong}
json.dump(report, open(os.path.join(HERE, 'text_eval.json'), 'w'), indent=1)
print(json.dumps({k: v for k, v in report.items() if k not in ('grid', 'wrong_at_chosen')}, indent=1))
for g in grid:
    print(g)
