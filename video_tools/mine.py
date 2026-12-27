"""Lista completa de tu canal (la base de datos de la web se deja vídeos). Solo lectura de YouTube.
sync() añade a data/published.json lo que falte y devuelve los vídeos añadidos. La primera vez lee todo; luego, solo lo nuevo."""
import json, os, re
from slugify import slugify
import catalog
from catalog import D, J, put
OWN = D/'mine.json'
def read():
    yt = catalog.service(); own = J(OWN, {}); half = D/'mine_part.json'; part = J(half, None) if not own else None; tok = None; n = 0; first = not own
    if part: own, tok = part['own'], part['tok']  # sigue donde se quedó
    up = yt.channels().list(part='contentDetails', mine=True).execute()['items'][0]['contentDetails']['relatedPlaylists']['uploads']
    while True:
        r = yt.playlistItems().list(part='snippet,contentDetails,status', playlistId=up, maxResults=50, pageToken=tok, fields='nextPageToken,items(snippet(title,description),contentDetails,status)').execute(); fresh = 0; n += 1
        for i in r['items']:
            k = i['contentDetails']['videoId']; fresh += k not in own
            own[k] = dict(t=i['snippet']['title'], date=i['contentDetails'].get('videoPublishedAt', ''), s=i['status']['privacyStatus'], d=i['snippet']['description'][:600])
        tok = r.get('nextPageToken')
        if first and n % 25 == 0 and tok: put(half, dict(own=own, tok=tok)); print(len(own), flush=True)
        if not tok or (not first and not fresh and n >= 3): break  # las 3 primeras siempre: cambian los títulos y lo programado
    put(OWN, own); half.unlink(missing_ok=True); return own
def parse(k, v):
    m = re.match(r'(.+), ([^,.]+(?:\([^)]*\))?)\.? +(.+)$', v['t']) or re.match(r'(.+?)()\. (.+)$', v['t']); c = re.search(r'Climber:\s*(.*)', v['d']); z = m[3].strip() if m else ''
    return dict(id=k, name=m[1].strip() if m else v['t'], grade=re.sub(r'\s*\(.*', '', m[2]).replace('_', '/') if m else '', climber=c[1].strip() if c else '', zone=z, zone_code=slugify(z), title=v['t'], date=v['date'], viewCount='0')
def sync():
    own = read(); f = D/'published.json'; P = json.loads(f.read_text(encoding='utf8')); have = {v['id'] for v in P['videos']}; new = []
    for k, v in own.items():
        if k in have or re.fullmatch(r'(?i)(deleted|private) video', v['t']): continue
        new.append(parse(k, v))
    if new: P['videos'] += new; t = f.with_suffix('.tmp'); t.write_text(json.dumps(P, ensure_ascii=False), encoding='utf8'); os.replace(t, f)
    return new
