"""Añade a la cola de revisión los trozos de un recopilatorio (clips.json de split.py). Uso: queue_add.py <video relativo> <clips.json> <canal> [extra.json]"""
import json, sys, hashlib
from pathlib import Path
D = Path(__file__).resolve().parent/'data'; Q = D/'queue.json'
def add(src, clips, climber, extra=None):
    q = json.loads(Q.read_text(encoding='utf8')) if Q.exists() else []; have = {x['id'] for x in q}; n = 0
    for c in clips:
        i = hashlib.sha1(f"{src}|{c['n']}".encode()).hexdigest()[:10]
        if i in have: continue
        q.append({**dict(id=i, src=src, name=c['name'], grade=c['grade'], zone='', climber=climber, start=round(c['start']+.1, 2), end=round(c['end']-.1, 2), speed=1, light=1, stab=False, mute=False, status='pending', note='', dups=[], error='', output=''), **(extra or {}).get(str(c['n']), {})}); n += 1
    Q.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding='utf8'); print('añadidos', n, 'total', len(q))
if __name__ == '__main__': add(sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding='utf8')), sys.argv[3], json.loads(Path(sys.argv[4]).read_text(encoding='utf8')) if len(sys.argv) > 4 else None)
