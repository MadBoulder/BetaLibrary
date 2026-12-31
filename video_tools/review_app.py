"""Página local de revisión: ver cada trozo, corregirlo y aprobarlo o descartarlo.
Al aprobar exporta desde el ORIGINAL a LOCAL_VIDEOS_FOLDER con el nombre que espera /local-upload-hub. No sube nada ni toca los originales.
Uso: env/Scripts/python.exe video_tools/review_app.py   ->  http://localhost:5070"""
import json, os, re, subprocess, threading, uuid
from collections import defaultdict
from pathlib import Path
from dotenv import dotenv_values
from flask import Flask, abort, jsonify, request, send_file, send_from_directory
from slugify import slugify
import home, joins
HERE = Path(__file__).resolve().parent; DATA = Path(os.environ.get('REVIEW_DATA', HERE/'data')); QUEUE = Path(os.environ.get('REVIEW_QUEUE', DATA/'queue.json'))
ROOT = Path(os.environ.get('REVIEW_ROOT', Path.home()/'Videos'/'VideoProc Converter'))
OUT = Path(os.environ.get('REVIEW_OUT') or dotenv_values(HERE.parent/'.env')['LOCAL_VIDEOS_FOLDER'])
PORT = int(os.environ.get('REVIEW_PORT', 5070)); app = Flask(__name__); lock = threading.RLock(); render_slot = threading.Semaphore(1)
PUB = json.loads((DATA/'published.json').read_text(encoding='utf8')); by_name = defaultdict(list)
key = lambda s: re.sub(r'^the-', '', slugify(re.sub(r"\(.*?\)|['’]", '', s or '')))
for v in PUB['videos']: by_name[key(v['name'])].append(v)
ZONES = sorted({a['name'] for a in PUB['areas'].values()} | {v['zone'] for v in PUB['videos'] if v['zone'] and v['zone'] != 'Unknown'}, key=str.lower)
def parts(v):
    # partes a otra velocidad: a y b en segundos del original, x = velocidad de esa parte
    o = [dict(a=float(p['a']), b=float(p['b']), x=min(8, max(.5, float(p['x'])))) for p in v]
    if len(o) > 20 or not all(0 <= p['a'] < p['b'] < 1e6 for p in o): raise ValueError
    return sorted(o, key=lambda p: p['a'])
def segments(it):
    # el recorte partido en trozos (desde, hasta, velocidad), en segundos desde su inicio; igual que segs() en review.html
    a, b, o = it['start'], it['end'], []; t = a
    for p in it['fast']:
        f, e = max(t, p['a']), min(b, p['b'])
        if e-f < .05: continue
        if f-t >= .05: o.append([t, f, it['speed']])
        else: f = t
        o.append([f, e, p['x']]); t = e
    if b-t >= .05: o.append([t, b, it['speed']])
    elif o: o[-1][1] = b
    return [(round(x-a, 3), round(y-a, 3), s) for x, y, s in o]
def tempo(s):
    o = []
    while s > 2: o.append('atempo=2'); s /= 2
    return ','.join(o+[f'atempo={s:.6f}'])
EDIT = {'name': str, 'grade': str, 'zone': str, 'climber': str, 'start': float, 'end': float, 'speed': float, 'light': float, 'contrast': float, 'stab': bool, 'mute': bool, 'aspect': str, 'zoom': float, 'cx': float, 'cy': float, 'size': int, 'fast': parts}
ASPECTS = {'': None, '16:9': 16/9, '9:16': 9/16, '1:1': 1, '4:5': 4/5, '4:3': 4/3, '3:4': 3/4}; SIZES = (0, 720, 1080, 1440, 2160)
DEFAULTS = {'aspect': '', 'zoom': 1.0, 'cx': .5, 'cy': .5, 'size': 0, 'contrast': 1.0, 'fast': [], 'join': [], 'solo': False}  # join = partes unidas, en orden; solo = separado a mano. Encuadre: posición 0-1 dentro del hueco libre; size = lado corto

def load(): return [{**DEFAULTS, **x} for x in json.loads(QUEUE.read_text(encoding='utf8'))] if QUEUE.exists() else []
def save(q): t = QUEUE.with_suffix('.tmp'); t.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding='utf8'); os.replace(t, QUEUE)
def update(i, **kw):
    with lock:
        q = load(); it = next((x for x in q if x['id'] == i), None)
        if it is None: abort(404)
        it.update(kw); save(q); return it
def get(i): return next((x for x in load() if x['id'] == i), None) or abort(404)
def filename(it):
    # local-upload-hub separa por puntos: el nombre no puede llevarlos
    c = lambda s: re.sub(r'\s+', ' ', re.sub(r'[\\/:*?"<>|]', '_', s or '')).strip()
    name = c(it['name'].replace('.', '')); grade = c(it['grade']); return f"{name}{', '+grade if grade else ''}. {c(it['zone'].replace('.', ''))}.mp4"
def same_name(name): return [dict(id=v['id'], title=v['title'], climber=v['climber'], zone=v['zone']) for v in by_name.get(key(name), [])][:8] if key(name) else []

@app.before_request
def local_only():
    if request.host not in (f'localhost:{PORT}', f'127.0.0.1:{PORT}'): abort(403)
    if request.method == 'POST' and not request.is_json: abort(415)
@app.after_request
def no_filename(r):
    # con coma y letras no ASCII en el nombre, Chrome lee dos cabeceras y rechaza el vídeo entero; aquí no hace falta
    r.headers.pop('Content-Disposition', None); return r
@app.get('/')
def page(): return send_from_directory(HERE, 'home.html')
@app.get('/api/items')
def items(): return jsonify(items=[dict(x, parts=tools['siblings'](x), filename=filename(x), exported=bool(x.get('output')) and (OUT/x['output']).exists()) for x in load() if x['status'] != 'removed' and all((ROOT/f).exists() for f in joins.files(x))], zones=ZONES, out=str(OUT))
@app.get('/api/check')
def check(): z = request.args.get('zone', ''); return jsonify(same=same_name(request.args.get('name', '')), zone_known=slugify(z) in {slugify(x) for x in ZONES})
@app.get('/media/<i>')
def media(i):
    x = get(i)
    if not all((ROOT/f).resolve().is_relative_to(ROOT.resolve()) for f in joins.files(x)): abort(403)
    return send_file(joins.origin(ROOT, DATA, x), conditional=True)
def clean(body):
    try: d = {k: t(body[k]) for k, t in EDIT.items() if k in body}
    except (TypeError, ValueError, KeyError): abort(400)
    for k in ('name', 'grade', 'zone', 'climber'):
        if k in d: d[k] = d[k].strip()
    if 'speed' in d: d['speed'] = min(8, max(.5, d['speed']))
    if 'light' in d: d['light'] = min(2, max(.6, d['light']))
    if 'contrast' in d: d['contrast'] = min(2, max(.5, d['contrast']))
    if 'zoom' in d: d['zoom'] = min(4, max(1, d['zoom']))
    for k in ('cx', 'cy'):
        if k in d: d[k] = min(1, max(0, d[k]))
    if d.get('aspect', '') not in ASPECTS or d.get('size', 0) not in SIZES: abort(400)
    return d
@app.post('/api/item/<i>')
def edit(i):
    with lock:
        if get(i)['status'] in ('approved', 'rendering'): return jsonify(error='Ya está aprobado: devuélvelo a pendientes para cambiarlo.'), 409
        return jsonify(update(i, **clean(request.json)))
@app.post('/api/item/<i>/discard')
def discard(i):
    with lock:
        if get(i)['status'] in ('approved', 'rendering'): return jsonify(error='Ya está aprobado.'), 409
        return jsonify(update(i, status='discarded', error=''))
@app.post('/api/item/<i>/reopen')
def reopen(i):
    with lock:
        it = get(i)
        if it['status'] == 'rendering': return jsonify(error='Se está exportando.'), 409
        if not all((ROOT/f).exists() for f in joins.files(it)): return jsonify(error='El vídeo original ya no está en su carpeta, así que no se puede rehacer.'), 409  # sin esto se perdería el recorte
        f = OUT/it['output'] if it.get('output') else None
        if f and f.exists():
            if f.stat().st_size != it.get('output_size'): return jsonify(error='El archivo exportado ha cambiado; no lo borro.'), 409
            f.unlink()  # solo la copia exportada por esta página
        return jsonify(update(i, status='pending', error='', output=''))
@app.post('/api/item/<i>/approve')
def approve(i):
    with lock:
        it = dict(get(i), **clean(request.json))
        if it['status'] in ('approved', 'rendering'): return jsonify(error='Ya está aprobado.'), 409
        if not it['name'] or not it['zone']: return jsonify(error='Faltan el nombre o la zona.'), 400
        if not it['end'] - it['start'] >= 2: return jsonify(error='El trozo tiene que durar al menos 2 segundos.'), 400
        name = filename(it)
        if (OUT/name).exists() or any(x.get('output', '').lower() == name.lower() for x in load() if x['id'] != i): return jsonify(error=f'Ya hay un vídeo llamado «{name}».'), 409
        it = update(i, **{k: it[k] for k in EDIT}, status='rendering', error='', output=name)
    threading.Thread(target=render, args=(it,), daemon=True).start(); return jsonify(it)
def render(it):
    tmp = OUT/f'.{uuid.uuid4().hex}.part'; trf = f'{uuid.uuid4().hex}.trf'
    try:
        with render_slot:
            OUT.mkdir(parents=True, exist_ok=True); src = str(joins.origin(ROOT, DATA, it))
            base = ['ffmpeg','-v','error','-y','-ss',str(it['start']),'-t',str(it['end']-it['start']),'-i',src]
            def run(a):
                r = subprocess.run(a, capture_output=True, text=True, encoding='utf8', errors='replace', cwd=DATA)
                if r.returncode: raise RuntimeError(r.stderr.strip()[-300:] or f'ffmpeg se ha cerrado (código {r.returncode})')
            vf = []
            if it['stab']: run(base+['-an','-vf',f'vidstabdetect=shakiness=5:result={trf}','-f','null','-']); vf.append(f'format=yuv420p10le,format=yuv420p,vidstabtransform=input={trf}:smoothing=20')  # la conversión fuerza una copia: vidstab escribe sobre fotogramas que el decodificador aún usa y daña la imagen
            if it['aspect'] or it['zoom'] > 1:
                a, z = ASPECTS[it['aspect']], it['zoom']; w, h = (f'min(iw,ih*{a:.12f})/{z}', f'min(ih,iw/{a:.12f})/{z}') if a else (f'iw/{z}', f'ih/{z}')
                vf.append(f"crop=w='2*floor({w}/2+0.001)':h='2*floor({h}/2+0.001)':x='(iw-ow)*{it['cx']}':y='(ih-oh)*{it['cy']}',setsar=1")
            if it['size'] and it['aspect']:
                a, n = ASPECTS[it['aspect']], it['size']; vf.append('scale={}:{}:flags=lanczos,setsar=1'.format(*(2*round(n*max(r, 1)/2) for r in (a, 1/a))))
            elif it['size']: vf.append(f"scale=w='if(gt(iw,ih),-2,{it['size']})':h='if(gt(iw,ih),{it['size']},-2)':flags=lanczos")
            if it['light'] != 1 or it['contrast'] != 1:  # la misma cuenta que hace el navegador en la vista previa: brillo y después contraste
                e = f"'clip((min(val*{it['light']},255)-127.5)*{it['contrast']}+127.5,0,255)'"
                vf.append(f'format=yuv420p,format=gbrp,lutrgb=r={e}:g={e}:b={e},format=yuv420p')  # sin format explícito, ffmpeg 8.1 se cierra al combinarlo con vidstab
            seg = segments(it); au = '0:a:0?'
            if len(seg) == 1 and seg[0][2] != 1: vf.append(f'setpts=PTS/{seg[0][2]}')
            elif len(seg) > 1:  # cada fotograma se recoloca según el trozo en el que cae
                e, out = '', 0
                for n, (x, y, s) in enumerate(seg): e += (f'if(lt(T,{y}),' if n < len(seg)-1 else '') + f'{out:.6f}+(T-{x})/{s}' + (',' if n < len(seg)-1 else ''); out += (y-x)/s
                vf.append(f"setpts='({e}{')'*(len(seg)-1)})/TB'")
            a = ['-an'] if it['mute'] else ['-c:a','aac','-b:a','160k'] + (['-af',tempo(seg[0][2])] if len(seg) == 1 and seg[0][2] != 1 else [])
            if len(seg) > 1 and not it['mute'] and subprocess.run(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=index','-of','csv=p=0',src], capture_output=True, text=True).stdout.strip():
                n = len(seg); au = '[aud]'
                a += ['-filter_complex', f"[0:a:0]asplit={n}"+''.join(f'[s{k}]' for k in range(n))+';'+''.join(f'[s{k}]atrim={x}:{y},asetpts=PTS-STARTPTS,{tempo(s)}[t{k}];' for k, (x, y, s) in enumerate(seg))+''.join(f'[t{k}]' for k in range(n))+f'concat=n={n}:v=0:a=1[aud]']
            f = ['-vf', ','.join(vf)] if vf else []; tail = ['-map_chapters','-1','-dn','-map','0:v:0','-map',au,*f,*a,'-pix_fmt','yuv420p','-movflags','+faststart','-f','mp4',str(tmp)]
            try: run(base+['-c:v','h264_nvenc','-preset','p5','-cq','19']+tail)
            except RuntimeError: run(base+['-c:v','libx264','-preset','fast','-crf','18']+tail)
            if (OUT/it['output']).exists(): raise RuntimeError('Ya existe un archivo con ese nombre')
            tmp.rename(OUT/it['output'])
        update(it['id'], status='approved', output_size=(OUT/it['output']).stat().st_size)
    except Exception as e: update(it['id'], status='pending', error=str(e), output='')
    finally: tmp.unlink(missing_ok=True); (DATA/trf).unlink(missing_ok=True)
tools = home.setup(app, load, save, lock, by_name, key, PUB, ROOT, OUT, DATA, ZONES, DEFAULTS)
if __name__ == '__main__':
    q = load()
    for x in q:
        if x['status'] == 'rendering': x.update(status='pending', output='', error='La exportación se interrumpió.')
    if q: save(q)
    tools['complete'](); tools['intake']['start'](); app.run('127.0.0.1', PORT, threaded=True)
