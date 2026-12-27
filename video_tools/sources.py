"""Busca en YouTube (API oficial, solo lectura) el vídeo original de cada archivo incompleto. Guarda data/yt_channels.json y data/yt_match.json"""
import json, re, sys, difflib, urllib.request as u
from collections import Counter, defaultdict
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from slugify import slugify
import schedule
D = Path(__file__).resolve().parent/'data'; g = lambda p: json.load(u.urlopen('http://127.0.0.1:5070'+p))
def pending():
    A = []
    for st in ('nombre', 'datos'):
        n = 0
        while (j := g(f'/api/library?state={st}&page={n}'))['items']: A += j['items']; n += 1
    return A
clean = lambda s: slugify(re.sub(r'_part\d+(_\d+)?$|\[video x\d+\]|_\d{3,4}p$|\s\(\d\)$', '', s)).replace('-', '')
def main():
    yt = schedule.service(); A = [x for x in pending() if not x['ig'] and not re.search(r'__20\d\d-', x['stem'])]; by = defaultdict(list)
    for x in A: by[x['author']].append(x)
    f = D/'yt_channels.json'; CH = json.loads(f.read_text(encoding='utf8')) if f.exists() else {}
    C = json.loads((D/'compilations.json').read_text(encoding='utf8')); INV = {x['file']: x for x in json.loads((D/'inventory.json').read_text(encoding='utf8'))}
    ids = {c['id']: INV[k]['author'] for k, c in C.items() if k in INV}; L = list(ids); votes = defaultdict(Counter)
    for i in range(0, len(L), 50):
        for v in yt.videos().list(part='snippet', id=','.join(L[i:i+50])).execute()['items']: votes[ids[v['id']]][v['snippet']['channelId']] += 1
    for a, c in votes.items(): CH.setdefault(a, c.most_common(1)[0][0])
    n = 0
    for a, X in sorted(by.items(), key=lambda k: -len(k[1])):
        if a in CH or n >= 0 or not a: continue
        # busca el título más largo y acepta el canal solo si el título coincide
        n += 1; X = sorted(X, key=lambda x: -len(x['stem']))[:1]; CH[a] = ''
        for x in X:
            for r in yt.search().list(part='snippet', type='video', maxResults=8, q=x['stem'][:90]+' '+a.split(' - ')[0].split('/')[0]).execute()['items']:
                if difflib.SequenceMatcher(None, clean(r['snippet']['title']), clean(x['stem'])).ratio() > .85: CH[a] = r['snippet']['channelId']; break
    f.write_text(json.dumps(CH, ensure_ascii=False, indent=1), encoding='utf8')
    def uploads(c):
        s = schedule.service(); out = []; tok = None
        for _ in range(16):
            r = s.playlistItems().list(part='snippet', playlistId='UU'+c[2:], maxResults=50, pageToken=tok).execute(); out += [(i['snippet']['resourceId']['videoId'], i['snippet']['title']) for i in r['items']]; tok = r.get('nextPageToken')
            if not tok: break
        return out
    chans = {CH[a] for a in by if CH.get(a)}
    def safe(c):
        try: return c, uploads(c)
        except Exception as e: print(c, str(e)[:90]); return c, []
    with ThreadPoolExecutor(6) as ex: UP = dict(ex.map(safe, chans))
    M = {}
    for a, X in by.items():
        U = [(i, t, clean(t)) for i, t in UP.get(CH.get(a), [])]
        for x in X:
            k = clean(x['stem']); b = max(((1 if k == c else difflib.SequenceMatcher(None, k, c).ratio(), i, t) for i, t, c in U if c), default=(0, '', ''))
            if b[0] >= .86: M[x['id']] = dict(id=b[1], title=b[2], score=round(b[0], 2))
    V = sorted({m['id'] for m in M.values()}); S = {}
    for i in range(0, len(V), 50):
        for v in yt.videos().list(part='snippet,recordingDetails', id=','.join(V[i:i+50])).execute()['items']: s = v['snippet']; S[v['id']] = dict(desc=s['description'], tags=s.get('tags', []), channel=s['channelTitle'], place=v.get('recordingDetails', {}).get('locationDescription', ''))
    for m in M.values(): m.update(S.get(m['id'], {}))
    (D/'yt_match.json').write_text(json.dumps(M, ensure_ascii=False, indent=1), encoding='utf8')
    print('archivos', len(A), 'casados', len(M), 'busquedas', n)
    for a, X in sorted(by.items(), key=lambda k: -len(k[1]))[:75]: print(a, len(X), 'casados', sum(x['id'] in M for x in X), 'canal', CH.get(a, '-'), len(UP.get(CH.get(a), [])))
if __name__ == '__main__': main()
