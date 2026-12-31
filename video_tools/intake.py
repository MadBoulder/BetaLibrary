"""Entrada de vídeos: detecta archivos nuevos en tu carpeta, propone sus datos y lista lo que falta descargar.
Descarga los de YouTube que eliges con el motor de VideoProc (fetch.py); los de Instagram, tú con tu extensión. Solo mueve archivos de Descargas cuando pulsas el botón."""
import csv, json, os, re, shutil, subprocess, sys, threading, time
from collections import Counter, defaultdict
from pathlib import Path
from flask import abort, jsonify, request, send_from_directory
import catalog, fetch, front, inventory, mine, wanted
HERE = Path(__file__).resolve().parent
def ready_to_ask(w): return bool(w['zone'] and w['slot'] and not w['long'] and re.search(r'[^\W\d_]{2}', w['name']) and not re.match(r'(?i)unknown|sin nombre|no name', w['name']))
def setup(app, c):
    ROOT, DATA, LIB, lock, load = c.ROOT, c.DATA, c.LIB, c.lock, c.load; DOWN = Path(os.environ.get('REVIEW_DOWN', Path.home()/'Downloads'))
    J = catalog.J; f_had, f_marks = DATA/'had.json', DATA/'wanted.json'; st = dict(scan='', read=False, error='', bad={}, size={}, down={}); guard = threading.RLock(); cache = {}
    stem = lambda f: re.sub(r'\.\w+$', '', re.split(r'[\\/]', f)[-1]); had = set(J(f_had, []))  # todo lo que has tenido alguna vez, aunque luego lo tiraras
    start = len(had); had |= {catalog.clean(stem(x['file'])) for x in c.INV}
    for p in DATA.glob('papelera*.csv'):
        for r in csv.reader(p.open(encoding='utf-8-sig'), delimiter=';'): had |= {catalog.clean(stem(v)) for v in r if re.search(r'\.(mp4|webm|mov|mkv|avi)$', v, re.I)}
    had -= {''}
    if len(had) != start: catalog.put(f_had, sorted(had))
    finder = lambda: wanted.Finder(c.PUB, c.ZONES, c.GRADE, c.guess_name, c.slot_of, c.level); F = finder()
    def titles():
        if 'titles' not in cache: ch = J(catalog.CH, {}); cache['titles'] = {catalog.clean(v['t']): (i, k) for k, x in J(catalog.CAT, {}).items() if k in ch for i, v in x['videos'].items()}
        return cache['titles']
    def missing():
        with guard:
            if 'want' not in cache:
                ch, cat = J(catalog.CH, {}), J(catalog.CAT, {}); per = []
                for k, x in ch.items():
                    if x['ok']: per.append(sorted((dict(w, chan=k, author=x['title']) for w in F.find(x, cat.get(k, {}).get('videos', {}), had)), key=lambda w: w['date'], reverse=True))
                cache['want'] = [L[i] for i in range(max(map(len, per), default=0)) for L in per if i < len(L)]  # uno de cada canal por turnos
            return cache['want']
    def scan():
        now = {}; gone = []
        for d, _, fs in os.walk(ROOT):
            for f in fs:
                if f.lower().endswith(inventory.EXT):
                    p = os.path.join(d, f)
                    try: now[os.path.relpath(p, ROOT)] = os.path.getsize(p)
                    except OSError: pass
        if not now: return  # disco desconectado: no vaciar la biblioteca
        used = {x['src'] for x in load()}
        for i, v in list(LIB.items()):
            if v['file'] not in now and v['file'] not in used: LIB.pop(i, None); gone.append(i)
        known = {x['file']: 'error' in x for x in c.INV}; back = [f for f in now if known.get(f) is False and c.fid(f) not in LIB and not c.skip(f)]
        new = [f for f, s in now.items() if f not in known and s and st['size'].get(f) == s and st['bad'].get(f) != s]; st['size'] = now  # mismo tamaño en dos vueltas: ya ha terminado de bajar
        if new:
            st['scan'] = f'Leyendo {len(new)} archivos nuevos…'
            try:
                r = subprocess.run([sys.executable, str(HERE/'inventory.py')], capture_output=True, text=True, encoding='utf8', errors='replace', timeout=600, env={**os.environ, 'PYTHONIOENCODING': 'utf8'})
                if r.returncode: raise RuntimeError(r.stderr.strip()[-200:])
                rows = {x['file']: x for x in J(DATA/'inventory.json', [])}
            except Exception as e: st['error'] = f'No he podido leer los archivos nuevos: {str(e)[:160]}'; st['scan'] = ''; return
            c.INV[:] = rows.values(); A = J(DATA/'added.json', {}); auto = J(DATA/'auto_proposals.json', {}); T = titles(); cat = J(catalog.CAT, {}); ch = J(catalog.CH, {})
            for f in new:
                x = rows.get(f)
                if not x or 'error' in x: st['bad'][f] = now[f]; continue
                i = c.fid(f); k = catalog.clean(stem(f)); had.add(k); hit = T.get(k); A[i] = dict(at=time.time())
                if hit:
                    vid, cid = hit; v = cat[cid]['videos'][vid]
                    if not x['author']: A[i]['author'] = (ch[cid]['authors'] or [ch[cid]['title']])[0]
                    w = F.data(v)
                    if w['name'] and w['zone']: auto[i] = dict(name=w['name'], grade=w['grade'], zone=w['zone'], climber='', sure=False, note='Leído del título y la descripción en YouTube', text=(v['t']+' '+re.sub(r'\s+', ' ', v['d']))[:300], url='https://youtu.be/'+vid)
            catalog.put(DATA/'added.json', A); catalog.put(DATA/'auto_proposals.json', auto); catalog.put(f_had, sorted(had)); st['error'] = ''
            for f in new:
                if f in rows and 'error' not in rows[f]: c.add(rows[f])
            st['scan'] = ''
        for f in back: c.add(next(x for x in c.INV if x['file'] == f))
        if new or gone or back:
            with guard: cache.pop('want', None)
    def published():
        nonlocal F
        mine.sync(); P = J(DATA/'published.json', c.PUB); ids = {v['id'] for v in c.PUB['videos']}; new = [v for v in P['videos'] if v['id'] not in ids]
        c.PUB['videos'].extend(new)
        for v in new: c.by_name[c.key(v['name'])].append(v)
        if new: F = finder()
    def read(cids=None):
        with guard:
            if st['read']: return
            st['read'] = True
        try:
            if not cids: published()
            n, E = catalog.read(cids or [k for k, x in J(catalog.CH, {}).items() if x['ok']])
            st['error'] = f'No he podido leer {len(E)} canales: {E[0][1]}' if E else ''; st['at'] = time.time()
        except Exception as e: st['error'] = f'No he podido leer los canales: {str(e)[:160]}'
        finally:
            st['read'] = False
            with guard: cache.clear()
    def loop():
        tried = 0
        while True:
            try: scan()
            except Exception as e: st['error'] = 'Fallo al mirar la carpeta: '+str(e)[:160]; st['scan'] = ''
            ok = [k for k, x in J(catalog.CH, {}).items() if x['ok']]; at = [J_at.get(k, 0) for J_at in [{k: x['at'] for k, x in J(catalog.CAT, {}).items()}] for k in ok] if time.time()-tried > 3600 else []
            if at and min(at) < time.time()-86400: tried = time.time(); threading.Thread(target=read, daemon=True).start()  # una vez al día
            time.sleep(float(os.environ.get('REVIEW_SCAN', 15)))
    def folder_of(author, title):
        f = next((x['file'] for x in c.INV if x['author'] == author and '\\' in x['file']), None); return f.rsplit('\\', 1)[0] if f else catalog_name(title)+' - Videos'
    catalog_name = lambda s: re.sub(r'\s+', ' ', re.sub(r'[\\/:*?"<>|]', '_', s)).strip(' .')
    def downloads():
        out = []; T = titles(); seen = {}; ch = J(catalog.CH, {})
        for p in DOWN.iterdir() if DOWN.exists() else []:
            if not p.is_file() or p.suffix.lower() not in inventory.EXT: continue
            try: s = p.stat().st_size
            except OSError: continue
            name = re.sub(r'\s\(\d+\)$', '', p.stem); hit = T.get(catalog.clean(p.stem)); dt = inventory.DATED.match(name); ig = inventory.IG.match(name) if re.search(r'[\d_-]|[a-z][A-Z]', name[1:]) else None
            if not hit and not dt and not ig: continue  # otros vídeos tuyos que no son de esto
            fo = ''
            if hit: x = ch[hit[1]]; fo = folder_of((x['authors'] or [''])[0], x['title'])
            elif dt: fo = next((x['file'].rsplit('\\', 1)[0] for x in c.INV if x['file'].split('\\')[-2:-1] == [dt[1]]), dt[1])
            seen[p.name] = s; out.append(dict(file=p.name, mb=round(s/1e6, 1), folder=fo, ready=st['down'].get(p.name) == s and s > 0, kind='YouTube' if hit else 'Instagram'))
        st['down'] = seen; return sorted(out, key=lambda x: x['file'].lower())
    marks = lambda: J(f_marks, {})
    def recent(): t = time.time()-7*86400; used = {x['src'] for x in load()}; return [v for v in list(LIB.values()) if v.get('added', 0) > t and v['file'] not in used]
    def put_marks(ids, s, e=''):
        with guard:
            M = marks()
            for i in ids: M.pop(i, None) if s == '' else M.__setitem__(i, dict(s=s, at=time.time(), **({'e': e} if e else {})))
            catalog.put(f_marks, M)
    def info(i):
        w = next((w for w in missing() if w['id'] == i), None)
        if not w: return None
        x = J(catalog.CH, {})[w['chan']]; return dict(title=w['title'], folder=folder_of((x['authors'] or [x['title']])[0], x['title']), file=catalog_name(w['title']) or i)
    def arrived(i, w):
        with guard: had.add(catalog.clean(w['title'])); catalog.put(f_had, sorted(had)); cache.pop('want', None)
        put_marks([i], '')
    Q = fetch.Queue(DATA/'bajando', ROOT, marks, put_marks, info, arrived)
    @app.post('/api/download')
    def download():
        ids = request.json.get('ids'); W = {w['id'] for w in missing()}
        if not isinstance(ids, list) or any(i not in W for i in ids): abort(400)
        if not fetch.engine(): return jsonify(error='No encuentro el descargador de VideoProc 9 en este ordenador.'), 404
        M = marks(); put_marks([i for i in ids if M.get(i, {}).get('s') != 'queue'], 'queue'); Q.start(); return jsonify(ok=len(ids))
    @app.post('/api/download/stop')
    def download_stop(): Q.stop(); return jsonify(ok=True)
    @app.get('/descargar')
    def download_page(): return send_from_directory(HERE, 'download.html')
    @app.get('/api/wanted')
    def api_wanted():
        a = request.args; M = marks(); W = missing(); stock = Counter((c.slot_of(v['zone'], v['grade'], v['short'], v['file']), v['short']) for v in c.pool(load())); full = ready_to_ask; free = [w for w in W if w['id'] not in M]
        have = Counter((w['slot'], w['short']) for w in free if full(w)); slots = sorted((dict(slot=s, short=k, stock=stock[(s, k)], have=have[(s, k)]) for s in ('us', 'easy', 'hard') for k in (False, True)), key=lambda x: x['stock'])
        t = a.get('tab') or f"{slots[0]['slot']}-{int(slots[0]['short'])}"; q = a.get('q', '').lower().split()
        if t == 'pedidos': L = [w for w in W if M.get(w['id'], {}).get('s') == 'asked']
        elif t in ('cola', 'fallo'): L = [dict(w, error=M[w['id']].get('e', '')) for w in W if M.get(w['id'], {}).get('s') == {'cola': 'queue', 'fallo': 'fail'}[t]]
        elif t == 'no': L = [w for w in W if M.get(w['id'], {}).get('s') == 'no']
        elif t == 'resto': L = [w for w in free if not full(w)]
        else: L = [w for w in free if full(w) and f"{w['slot']}-{int(w['short'])}" == t]
        if a.get('chan'): L = [w for w in L if w['chan'] == a['chan']]
        L = [w for w in L if all(k in f"{w['title']} {w['zone']} {w['author']}".lower() for k in q)]; n = max(0, a.get('page', 0, int)); ch, cat = J(catalog.CH, {}), J(catalog.CAT, {}); per = Counter(w['chan'] for w in free)
        return jsonify(tab=t, total=len(L), items=L[n*24:n*24+24], slots=slots, resto=sum(not full(w) for w in free), asked=sum(M.get(w['id'], {}).get('s') == 'asked' for w in W), no=sum(M.get(w['id'], {}).get('s') == 'no' for w in W), queue=sum(M.get(w['id'], {}).get('s') == 'queue' for w in W), fail=sum(M.get(w['id'], {}).get('s') == 'fail' for w in W),
            channels=sorted((dict(id=k, title=x['title'], ok=x['ok'], total=len(cat.get(k, {}).get('videos', {})), missing=per[k]) for k, x in ch.items()), key=lambda x: x['title'].lower()), reading=st['read'], at=min((cat[k]['at'] for k in ch if ch[k]['ok'] and k in cat), default=0))
    @app.get('/api/intake')
    def api_intake(): return jsonify(dl=Q.state(), downloads=downloads(), recent=len(recent()), scanning=st['scan'], error=st['error'], reading=st['read'], folder=str(ROOT), folders=sorted({x['file'].rsplit('\\', 1)[0] for x in c.INV if '\\' in x['file']}, key=str.lower))
    @app.post('/api/wanted/mark')
    def mark():
        ids, s = request.json.get('ids'), request.json.get('state'); W = {w['id'] for w in missing()}
        if not isinstance(ids, list) or not ids or s not in ('asked', 'no', '') or any(i not in W for i in ids): abort(400)
        put_marks(ids, s); return jsonify(ok=len(ids))
    @app.post('/api/channels')
    def channel():
        b = request.json; u = str(b.get('url', '')).strip()
        with guard: ch = J(catalog.CH, {})
        if u:
            m = re.search(r'(?:youtube\.com/)?(?:channel/(UC[\w-]{22})|@([\w.\-·%]+))', u)
            if not m: return jsonify(error='Pega la dirección del canal, por ejemplo https://www.youtube.com/@nombre'), 400
            try: r = catalog.service().channels().list(part='snippet,statistics', **({'id': m[1]} if m[1] else {'forHandle': m[2]})).execute().get('items', [])
            except Exception: return jsonify(error='YouTube no ha respondido. Prueba otra vez en un momento.'), 502
            if not r: return jsonify(error='No encuentro ese canal. Revisa la dirección.'), 404
            k = r[0]['id']; x = dict(title=r[0]['snippet']['title'], total=int(r[0]['statistics'].get('videoCount', 0)), authors=[])
        else:
            k = b.get('id'); x = {}
            if k not in ch or not isinstance(b.get('ok'), bool): abort(400)
        with guard: ch = J(catalog.CH, {}); ch[k] = {**x, **ch.get(k, {}), 'ok': True if u else b['ok']}; catalog.put(catalog.CH, ch); cache.clear()
        if u: threading.Thread(target=read, args=([k],), daemon=True).start()
        return jsonify(id=k, title=ch[k]['title'])
    @app.post('/api/channels/refresh')
    def refresh(): threading.Thread(target=read, daemon=True).start(); return jsonify(ok=True)
    @app.post('/api/bring')
    def bring():
        n, fo = str(request.json.get('file', '')), str(request.json.get('folder', '')).strip().strip('\\/'); d = next((x for x in downloads() if x['file'] == n), None)
        if not d: return jsonify(error='Ese archivo ya no está en Descargas.'), 404
        if not d['ready']: return jsonify(error='Todavía se está descargando. Espera unos segundos.'), 409
        parts = [catalog_name(p) for p in re.split(r'[\\/]', fo)]
        if not fo or not all(p and p != '..' for p in parts): return jsonify(error='Escribe la carpeta del escalador.'), 400
        t = (ROOT.joinpath(*parts)/n).resolve()
        if not t.is_relative_to(ROOT.resolve()): abort(400)
        if t.exists(): return jsonify(error='Ya hay un archivo con ese nombre en esa carpeta. No lo he movido.'), 409
        t.parent.mkdir(parents=True, exist_ok=True)
        try: shutil.move(str(DOWN/n), str(t))
        except OSError: return jsonify(error='No he podido moverlo. ¿Está abierto en otro programa?'), 409
        return jsonify(ok=True)
    @app.post('/api/videoproc')
    def videoproc():
        L = fetch.apps()
        if not L: return jsonify(error='No encuentro VideoProc en este ordenador.'), 404
        p = L[0]
        if front.bring(p): return jsonify(ok=True)  # ya estaba abierto
        try: os.startfile(p, cwd=os.path.dirname(p))
        except OSError as e: return jsonify(error=f'Windows no ha podido abrir VideoProc: {e.strerror}. Ábrelo tú; los enlaces ya están copiados.'), 500
        threading.Thread(target=front.opened, args=(p,), daemon=True).start(); return jsonify(ok=True, slow=True)
    def ideas():
        with guard: M = marks()
        return [w for w in missing() if w['id'] not in M and ready_to_ask(w)]
    return dict(ideas=ideas, start=lambda: (threading.Thread(target=loop, daemon=True).start(), Q.start()), wanted=lambda: sum(ready_to_ask(w) for w in missing() if w['id'] not in marks()), recent=recent, scan=scan)
