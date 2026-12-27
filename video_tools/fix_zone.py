"""Cambia la zona en la ficha de YouTube (título, descripción y etiquetas) de vídeos publicados. Sin --apply solo muestra el cambio.
Uso: fix_zone.py "Zona vieja" "Zona nueva" id1 id2 ... [--apply]"""
import datetime, difflib, json, sys
from pathlib import Path
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from slugify import slugify
R = Path(__file__).resolve().parent.parent
apply = '--apply' in sys.argv; old, new, *ids = [a for a in sys.argv[1:] if a != '--apply']; so, sn = slugify(old), slugify(new)
c = Credentials.from_authorized_user_file(str(R/'token.json'))
if not c.valid: c.refresh(Request())   # solo en memoria: no reescribe token.json
yt = build('youtube', 'v3', credentials=c)
items = yt.videos().list(part='snippet', id=','.join(ids)).execute()['items']; assert len(items) == len(ids), 'falta algún vídeo'
f = lambda s: s.replace(old, new).replace(f'madboulder.org/{so}', f'madboulder.org/{sn}').replace(f'#{so}', f'#{sn}')
plan = []
for v in items:
    s = v['snippet']; assert s['title'].endswith('. '+old) and f'Zone: {old}' in [l.strip() for l in s['description'].splitlines()], s['title']
    n = {k: s[k] for k in ('categoryId', 'defaultLanguage', 'defaultAudioLanguage') if k in s}
    n.update(title=s['title'][:-len(old)]+new, description=f(s['description']), tags=[t.replace(old, new) for t in s.get('tags', [])]); plan.append((v['id'], s, n))
    print('\n##', v['id'], s['title'], '->', n['title']); print('\n'.join(l for l in difflib.unified_diff(s['description'].splitlines(), n['description'].splitlines(), lineterm='', n=0) if l[:1] in '+-' and l[:3] not in ('+++', '---'))); print('tags', [t for t in n['tags'] if new in t])
if apply:
    b = R/'video_tools/data'/f"backup_zone_{datetime.datetime.now():%Y%m%d_%H%M%S}.json"; b.write_text(json.dumps([dict(id=i, snippet=s) for i, s, _ in plan], ensure_ascii=False, indent=1), encoding='utf8'); print('\ncopia', b.name)
    for i, _, n in plan: r = yt.videos().update(part='snippet', body=dict(id=i, snippet=n)).execute(); print('OK', i, r['snippet']['title'])
