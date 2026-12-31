"""Vídeos que Instagram corta en partes (código_1.mp4, código_2.mp4…): las reconoce y las une en una copia de trabajo (data/joined). No toca los originales."""
import hashlib, json, re, subprocess, threading, uuid
from collections import defaultdict
from slugify import slugify
PART = re.compile(r'^([BCD][A-Za-z0-9_-]{10})_(\d+)\.\w+$')
TAKES = re.compile(r'(?i)\btomas?\b|usar solo una|son fotos')  # el mismo bloque grabado dos veces, o fotos: no son partes
ONE = re.compile(r'(?i)\bparte \d+ de \d+')
lock = threading.Lock()
def split(f):
    # (carpeta + publicación, número) o None
    d, _, n = f.rpartition('\\'); m = PART.match(n); return ((d, m[1]), int(m[2])) if m else None
def files(x): return x.get('join') or [x['src']]
def used(q): return {f for x in q for f in files(x)}
def siblings(LIB, f):
    # todos los vídeos de la misma publicación, en su orden
    k = split(f); return sorted((v for v in list(LIB.values()) if k and (s := split(v['file'])) and s[0] == k[0]), key=lambda v: split(v['file'])[1])
def groups(LIB, P, key):
    """{id: [vídeos en orden]}: misma publicación, mismo nombre, zona y grado. Sin contar los nombres dudosos. P = propuestas aún sin validar."""
    by, out = defaultdict(list), {}
    for v in list(LIB.values()):
        s = split(v['file']); p = P.get(v['id'], {}); d = v if v['state'] == 'completo' else p or v
        if not s or not key(d.get('name')) or not d.get('zone') or not d.get('sure', True) and d is v or TAKES.search(p.get('note', '')): continue
        by[s[0], key(d['name']), slugify(d['zone']), d.get('grade', '').lower()].append(v)
    for L in by.values():
        if len(L) > 1:
            L.sort(key=lambda v: split(v['file'])[1])
            for v in L: out[v['id']] = L
    return out
def lone(P, i): return bool(ONE.search(P.get(i, {}).get('note', '')))  # se sabe que es una parte; si no está en un grupo, falta el resto
def whole(v, L): t = round(sum(x['dur'] for x in L), 1); return dict(v, dur=t, short=v['h'] > v['w'] and 0 < t <= 180, parts=len(L))
def probe(p):
    r = subprocess.run(['ffprobe','-v','error','-show_entries','stream=codec_type,width,height,duration:stream_side_data=rotation:format=duration','-of','json',str(p)], capture_output=True, text=True, timeout=20); j = json.loads(r.stdout or '{}')
    v = next((s for s in j.get('streams', []) if s['codec_type'] == 'video'), None)
    if not v: raise RuntimeError(f'No puedo leer {p.name}.')
    w, h = v['width'], v['height']
    if any(abs(int(x.get('rotation', 0))) in (90, 270) for x in v.get('side_data_list', [])): w, h = h, w
    return w, h, float(v.get('duration') or j['format']['duration']), any(s['codec_type'] == 'audio' for s in j['streams'])
def target(ROOT, DATA, L): return DATA/'joined'/(hashlib.sha1('|'.join(f'{f}:{(ROOT/f).stat().st_size}' for f in L).encode()).hexdigest()[:16]+'.mp4')
def origin(ROOT, DATA, x):
    """El vídeo con el que se trabaja: el original, o las partes unidas (se hace una vez y se guarda)."""
    L = files(x)
    if len(L) < 2: return ROOT/L[0]
    out = target(ROOT, DATA, L)
    with lock:
        if out.exists(): return out
        out.parent.mkdir(exist_ok=True); M = [probe(ROOT/f) for f in L]; W, H = (2*(n//2) for n in max(M, key=lambda m: m[0]*m[1])[:2]); tmp = out.with_name(uuid.uuid4().hex+'.part'); g = ''
        for k, (_, _, d, au) in enumerate(M):  # el sonido de cada parte dura justo lo que su imagen, para que no se desplace
            g += f'[{k}:v:0]scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,pad={W}:{H}:-1:-1,setsar=1,format=yuv420p,setpts=PTS-STARTPTS[v{k}];'
            g += (f'[{k}:a:0]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS,apad,' if au else 'anullsrc=r=44100:cl=stereo,aformat=sample_fmts=fltp,')+f'atrim=0:{d:.6f}[a{k}];'
        g += ''.join(f'[v{k}][a{k}]' for k in range(len(L)))+f'concat=n={len(L)}:v=1:a=1[v][a]'; err = ''
        try:
            for enc in (['h264_nvenc','-preset','p5','-cq','14'], ['libx264','-preset','veryfast','-crf','14']):  # casi sin pérdida: al aprobar se vuelve a exportar
                r = subprocess.run(['ffmpeg','-v','error','-y',*(a for f in L for a in ('-i', str(ROOT/f))),'-filter_complex',g,'-map','[v]','-map','[a]','-c:v',*enc,'-g','30','-c:a','aac','-b:a','192k','-movflags','+faststart','-f','mp4',str(tmp)], capture_output=True, text=True, encoding='utf8', errors='replace')
                if not r.returncode: tmp.replace(out); return out
                err = r.stderr.strip()[-200:]
            raise RuntimeError(f'No he podido unir las partes: {err}')
        finally: tmp.unlink(missing_ok=True)
def forget(ROOT, DATA, x):
    # borra la copia unida (solo eso); si está abierta en el navegador, se queda y no pasa nada
    if len(files(x)) < 2: return
    try: target(ROOT, DATA, files(x)).unlink(missing_ok=True)
    except OSError: pass
