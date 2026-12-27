"""Catálogo de los canales de YouTube de tu carpeta (API oficial, solo lectura): qué vídeos tienen. No descarga nada.
data/channels.json = {canal: {title, authors, ok}}; ok = autorizado. data/catalog.json = {canal: {at, videos: {id: {t, d, date, dur, short}}}}
Uso: catalog.py canales | catalog.py leer"""
import json, os, re, sys, time, unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import schedule
D = Path(os.environ.get('REVIEW_DATA', Path(__file__).resolve().parent/'data')); CH, CAT = D/'channels.json', D/'catalog.json'
J = lambda f, d: json.loads(f.read_text(encoding='utf8')) if f.exists() else d
def put(f, x): t = f.with_suffix('.tmp'); t.write_text(json.dumps(x, ensure_ascii=False, indent=1), encoding='utf8'); t.replace(f)
def service():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    c = Credentials.from_authorized_user_file(str(schedule.R/'token.json'))
    if not c.valid: c.refresh(Request())
    return build('youtube', 'v3', credentials=c, static_discovery=False, cache_discovery=False)  # la descripción estática no conoce forHandle
def clean(s): return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', re.sub(r'_part\d+(_\d+)?$|\[video x\d+\]|_\d{3,4}p$|\s\(\d\)$', '', s))).lower()
def listing(yt, cid, known=(), pages=40):
    out, tok = [], None
    for _ in range(pages):
        try: r = yt.playlistItems().list(part='contentDetails', playlistId='UU'+cid[2:], maxResults=50, pageToken=tok).execute()
        except Exception as e:
            if 'playlistNotFound' in str(e): break  # canal sin vídeos públicos
            raise
        ids = [i['contentDetails']['videoId'] for i in r['items']]
        out += [i for i in ids if i not in known]; tok = r.get('nextPageToken')
        if not tok or any(i in known for i in ids): break
    return out
def details(yt, ids):
    out = {}
    for i in range(0, len(ids), 50):
        for v in yt.videos().list(part='snippet,contentDetails,player,status', maxHeight=720, id=','.join(ids[i:i+50])).execute()['items']:
            s = v['snippet']; m = re.match(r'P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$', v['contentDetails'].get('duration', '')); dur = sum(int(n or 0)*k for n, k in zip(m.groups(), (86400, 3600, 60, 1))) if m else 0
            if s.get('liveBroadcastContent', 'none') == 'none': out[v['id']] = dict(t=s['title'], d=s['description'][:1500], date=s['publishedAt'][:10], dur=dur, short=schedule.is_short(v))
    return out
def read(cids, say=print):
    """Lee lo nuevo de cada canal (la primera vez, todo)."""
    cat = J(CAT, {})
    def one(cid):
        try:
            yt = service(); old = cat.get(cid, {}).get('videos', {}); new = listing(yt, cid, old); return cid, {**details(yt, new), **old}, len(new), ''
        except Exception as e: return cid, None, 0, str(e)[:160]
    errors = []; n = 0
    with ThreadPoolExecutor(6) as ex:
        for cid, v, k, e in ex.map(one, cids):
            if e: errors.append((cid, e)); continue
            cat[cid] = dict(at=time.time(), videos=v); n += k
    put(CAT, cat); return n, errors
def find():
    """Relaciona cada carpeta con su canal. Un canal nuevo solo se acepta si alguno de sus títulos coincide con un archivo tuyo."""
    inv = J(D/'inventory.json', []); known = J(D/'yt_channels.json', {}); chans = J(CH, {}); by = defaultdict(list); yt = service()
    for x in inv: by[x['author']].append(x)
    got = {a for c in chans.values() for a in c['authors']}; link = {a: c for a, c in known.items() if c and a in by}; lost = []
    for a, X in sorted(by.items(), key=lambda k: -len(k[1])):
        if not a or a in link or a in got: continue
        T = {t for x in X if len(t := clean(x['file'].split('\\')[-1].rsplit('.', 1)[0])) > 9 and not x['ig']}
        part = a.split(' / ')[0]; H = dict.fromkeys(h for p in (part, a.split(' / ')[-1], *part.split(' - ')) if len(h := re.sub(r'[^a-z0-9._-]', '', unicodedata.normalize('NFKD', p).encode('ascii', 'ignore').decode().lower())) > 3)
        same = next((c for b, c in link.items() if b.split(' / ')[0] == part), None)
        if same: link[a] = same; continue
        if not T: continue
        for h in H:
            r = yt.channels().list(part='id', forHandle=h).execute().get('items', [])
            if not r: continue
            titles = {clean(v['t']) for v in details(yt, listing(yt, r[0]['id'], pages=6)).values()}
            if T & titles: link[a] = r[0]['id']; break
        else: lost.append((a, len(X)))
    ids = sorted(set(link.values())-set(chans)); 
    for i in range(0, len(ids), 50):
        for c in yt.channels().list(part='snippet,statistics', id=','.join(ids[i:i+50])).execute()['items']: chans[c['id']] = dict(title=c['snippet']['title'], total=int(c['statistics'].get('videoCount', 0)), authors=[], ok=True)
    for a, c in link.items():
        if c in chans and a not in chans[c]['authors']: chans[c]['authors'].append(a)
    put(CH, chans); return chans, lost
if __name__ == '__main__':
    if sys.argv[1] == 'canales':
        c, lost = find(); print(len(c), 'canales', sum(x['total'] for x in c.values()), 'videos'); [print(' ', x['title'], x['total'], x['authors']) for x in c.values()]; print('sin canal', lost)
    else: print(read([c for c, x in J(CH, {}).items() if x['ok']]))
