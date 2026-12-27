"""Vídeos programados en el canal (solo lectura). scheduled() -> [{id,title,at,short,climber,zone,grade}]"""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
R = Path(__file__).resolve().parent.parent; UPLOADS = 'UUX9ok0rHnvnENLSK7jdnXxA'
def service():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    c = Credentials.from_authorized_user_file(str(R/'token.json'))
    if not c.valid: c.refresh(Request())   # en memoria: no reescribe token.json
    return build('youtube', 'v3', credentials=c, cache_discovery=False)
def is_short(v):
    # vertical o cuadrado y hasta 3 minutos; el texto '#shorts' no sirve, muchos Shorts del canal no lo llevan
    m = re.match(r'P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$', v.get('contentDetails', {}).get('duration', '')); dur = sum(int(n or 0)*k for n, k in zip(m.groups(), (86400, 3600, 60, 1))) if m else 0
    fd = v.get('fileDetails', {}); dur = dur or int(fd.get('durationMs', 0))/1000; st = (fd.get('videoStreams') or [{}])[0]; w, h = st.get('widthPixels'), st.get('heightPixels')
    if w and h and st.get('rotation') in ('clockwise', 'counterClockwise'): w, h = h, w
    pl = v.get('player', {}); shape = (int(pl['embedWidth']), int(pl['embedHeight'])) if pl.get('embedWidth') and pl.get('embedHeight') else (w, h)
    if not dur or not all(shape): return '#shorts' in v['snippet']['description'].lower()
    return shape[1] >= shape[0] and dur <= 181
def field(k, d): m = re.search(rf'^{k}:[ \t]*(.+?)\s*$', d, re.M); return m[1] if m else ''
def scheduled(days_back=21, days_past=2):
    yt = service(); ids = []; tok = None; cut = datetime.now(timezone.utc)-timedelta(days=days_back)
    for _ in range(8):
        r = yt.playlistItems().list(part='snippet', playlistId=UPLOADS, maxResults=50, pageToken=tok).execute()
        ids += [i['snippet']['resourceId']['videoId'] for i in r['items']]; tok = r.get('nextPageToken')
        if not tok or datetime.fromisoformat(r['items'][-1]['snippet']['publishedAt'].replace('Z', '+00:00')) < cut: break
    out = []; since = datetime.now(timezone.utc)-timedelta(days=days_past)
    for i in range(0, len(ids), 50):
        for v in yt.videos().list(part='snippet,status,contentDetails,fileDetails,player', maxHeight=720, id=','.join(ids[i:i+50])).execute()['items']:
            s, st = v['snippet'], v['status']; at = st.get('publishAt') or (s['publishedAt'] if st['privacyStatus'] == 'public' else None)
            if not at or datetime.fromisoformat(at.replace('Z', '+00:00')) < since: continue
            d = s['description']; out.append(dict(id=v['id'], title=s['title'], at=at, short=is_short(v), public=st['privacyStatus'] == 'public', climber=field('Climber', d), zone=field('Zone', d), grade=field('Grade', d)))
    return sorted(out, key=lambda x: x['at'])
if __name__ == '__main__':
    for x in scheduled(): print(x['at'], 'SHORT  ' if x['short'] else 'regular', 'publicado' if x['public'] else 'programado', x['title'], '|', x['climber'])
