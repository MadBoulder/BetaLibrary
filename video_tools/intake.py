"""Entrada de vídeos: detecta archivos nuevos en tu carpeta, propone sus datos y lista lo que falta descargar.
Descarga los de YouTube que eliges con el motor de VideoProc (fetch.py); los de Instagram, tú con tu extensión. Solo mueve archivos de Descargas cuando pulsas el botón."""
import csv, json, os, re, shutil, subprocess, sys, threading, time
from collections import Counter, defaultdict
from pathlib import Path
from flask import abort, jsonify, request, send_from_directory
import catalog, cross, fetch, front, inventory, joins, mine, wanted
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
                cache['skip'] = [w for L in per for w in L if w['why']]; per = [[w for w in L if not w['why']] for L in per]
                cache['want'] = [L[i] for i in range(max(map(len, per), default=0)) for L in per if i < len(L)]  # uno de cada canal por turnos
            return cache['want']
    def skipped():
        with guard: missing(); return cache['skip']
    every = lambda: missing()+skipped()
    f_ig, f_keep = DATA/'instagram.json', DATA/'keep.json'  # fecha y usuario de Instagram; los de Instagram que has recuperado de Descartados
    def compare():
        """Busca por imagen, en segundo plano, los de Instagram que también están en YouTube."""
        with guard:
            if st.get('cross'): return
            st['cross'] = True
        def go():
            try:
                for _ in range(20):
                    r = subprocess.run([sys.executable, str(HERE/'cross.py'), '120'], capture_output=True, text=True, encoding='utf8', errors='replace', timeout=900, creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0) | getattr(subprocess, 'CREATE_NO_WINDOW', 0), env={**os.environ, 'PYTHONIOENCODING': 'utf8'})
                    if r.returncode: raise RuntimeError(r.stderr.strip()[-160:])
                    j = json.loads(r.stdout.strip().splitlines()[-1])
                    with guard: cache.pop('better', None)
                    if not j['left'] or not j['done']: break
            except Exception as e: st['error'] = f'No he podido comparar Instagram con YouTube: {str(e)[:160]}'
            finally: st['cross'] = False
        threading.Thread(target=go, daemon=True).start()
    def better():
        """{id del archivo de Instagram: el mismo vídeo en YouTube}. here = la versión de YouTube ya la tienes o ya está publicada."""
        with guard:
            W = {w['id']: w for w in every()}
            if 'better' in cache: return cache['better']
            cat = {i: v for x in J(catalog.CAT, {}).values() for i, v in x['videos'].items()}; mine_ = {catalog.clean(stem(v['file'])) for v in list(LIB.values())}; keep = set(J(f_keep, [])); dur = {x['file']: x.get('dur', 0) for x in c.INV}; M = marks(); out = {}
            for f, x in J(DATA/'cross.json', {}).items():
                i = c.fid(f); s, y = (x['hits'] or [[0, '']])[0]
                if s < 45 or i in keep or i not in LIB or y not in cat or cat[y]['dur'] > max(300, 2*dur.get(f, 0)) or M.get(y, {}).get('s') == 'no': continue  # 45: mismo vídeo sin duda; un recopilatorio largo no lo sustituye
                w = W.get(y); here = catalog.clean(cat[y]['t']) in mine_ or bool(w and w['why'].startswith('Ya ') and 'creo' not in w['why'])
                if here or w: out[i] = dict(yt=y, here=here, title=cat[y]['t'], pub=catalog.clean(cat[y]['t']) not in mine_)
            cache['better'] = out; return out
    @app.post('/api/keep')
    def keep():
        i = str(request.json.get('id', ''))
        if i not in LIB: abort(404)
        with guard: catalog.put(f_keep, sorted({*J(f_keep, []), i})); cache.pop('better', None)
        return jsonify(ok=True)
    def insta(ch):
        """Lo que tienes de Instagram de cada persona: {canal o 'ig:nombre': …}. La fecha solo avanza cuando dices que estás al día."""
        S = J(f_ig, {}); G = defaultdict(list); out = {}; dirty = False
        for x in c.INV:
            if d := cross.posted(x): G[cross.channel(x['author'], ch) or 'ig:'+cross.person(x['author'])].append((d, x))
        for k in {*G, *S}:
            if k not in G and not S[k].get('user'): continue
            L = sorted(G.get(k, []), key=lambda t: t[0]); s = S.setdefault(k, {})
            if L and 'guess' not in s: s['guess'] = L[-1][0]; dirty = True
            n = Counter(h for _, x in L if (h := cross.handle(x['author']))); code = L[-1][1].get('ig', '')[:11] if L else ''
            out[k] = dict(user=s.get('user') or (n.most_common(1)[0][0] if n else ''), upto=s.get('upto', s.get('guess', '')), sure='upto' in s, n=len(L), last='https://www.instagram.com/p/'+code+'/' if code else '', folder=Counter(x['file'].rsplit('\\', 1)[0] for _, x in L if '\\' in x['file']).most_common(1)[0][0] if L else '')
        if dirty: catalog.put(f_ig, S)
        return out
    def chans():
        """Cada canal con la fecha hasta la que ya lo tienes todo. La fecha solo avanza sola cuando no queda ninguno pendiente."""
        with guard:
            ch, cat, M = J(catalog.CH, {}), J(catalog.CAT, {}), marks(); by = defaultdict(list); sk = defaultdict(list); out = []; dirty = False
            for w in missing(): by[w['chan']].append(w)
            for w in skipped(): sk[w['chan']].append(w)
            s_ = lambda w: M.get(w['id'], {}).get('s'); I = insta(ch); swap = {b['yt'] for b in better().values() if not b['here']}
            for k, x in ch.items():
                if not x['ok']: continue
                if k in cat and 'guess' not in x: x['guess'] = max((v['date'] for v in cat[k]['videos'].values() if catalog.clean(v['t']) in had), default=''); dirty = True  # se guarda: bajar uno suelto no debe moverla
                up = x.get('upto', x.get('guess', '')); new = [w for w in by[k]+sk[k] if (w['id'] in swap or w['date'] >= up and not w['why']) and s_(w) != 'no']; day = time.strftime('%Y-%m-%d', time.gmtime(cat[k]['at'])) if k in cat else ''
                if 'upto' in x and not new and day > up: x['upto'] = up = day; dirty = True
                go = [w for w in new if s_(w) != 'queue']
                out.append(dict(id=k, title=x['title'], upto=up, sure='upto' in x, read=day, new=len(new), go=len(go), secs=sum(w['dur'] for w in go), fail=sum(s_(w) == 'fail' for w in new), swap=sum(w['id'] in swap for w in new), ids=[w['id'] for w in sorted(new, key=lambda w: w['date'])], ig=I.pop(k, None), old=sum(w['date'] < up and s_(w) != 'no' for w in by[k]), skip=sum(s_(w) != 'no' for w in sk[k]), first=min((w['date'] for w in new), default='')))
            if dirty: catalog.put(catalog.CH, ch)
            solo = [dict(id=k, title=k[3:], only=True, new=0, ig=v) for k, v in I.items() if k.startswith('ig:')]
            return sorted(out, key=lambda x: (not x['new'], x['title'].lower()))+sorted(solo, key=lambda x: x['title'].lower())
    def scan():
        now = {}; gone = []
        for d, _, fs in os.walk(ROOT):
            for f in fs:
                if f.lower().endswith(inventory.EXT):
                    p = os.path.join(d, f)
                    try: now[os.path.relpath(p, ROOT)] = os.path.getsize(p)
                    except OSError: pass
        if not now: return  # disco desconectado: no vaciar la biblioteca
        used = joins.used(load())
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
            if any(cross.posted(rows[f]) for f in new if f in rows): compare()
            st['scan'] = ''
        for f in back: c.add(next(x for x in c.INV if x['file'] == f))
        if new or gone or back:
            with guard: [cache.pop(k, None) for k in ('want', 'better')]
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
            compare()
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
            if not fo and not hit and time.time()-st.get('ig', (0,))[0] < 3*3600: fo = st['ig'][1]  # el último Instagram que has abierto
            seen[p.name] = s; out.append(dict(file=p.name, mb=round(s/1e6, 1), folder=fo, ready=st['down'].get(p.name) == s and s > 0, kind='YouTube' if hit else 'Instagram'))
        st['down'] = seen; return sorted(out, key=lambda x: x['file'].lower())
    marks = lambda: J(f_marks, {})
    def recent(): t = time.time()-7*86400; used = joins.used(load()); return [v for v in list(LIB.values()) if v.get('added', 0) > t and v['file'] not in used]
    def put_marks(ids, s, e=''):
        with guard:
            M = marks()
            for i in ids: M.pop(i, None) if s == '' else M.__setitem__(i, dict(s=s, at=time.time(), **({'e': e} if e else {})))
            catalog.put(f_marks, M)
    def info(i):
        w = next((w for w in every() if w['id'] == i), None)
        if not w: return None
        x = J(catalog.CH, {})[w['chan']]; return dict(title=w['title'], folder=folder_of((x['authors'] or [x['title']])[0], x['title']), file=catalog_name(w['title']) or i)
    def arrived(i, w):
        with guard: had.add(catalog.clean(w['title'])); catalog.put(f_had, sorted(had)); [cache.pop(k, None) for k in ('want', 'better')]
        put_marks([i], '')
    Q = fetch.Queue(DATA/'bajando', ROOT, marks, put_marks, info, arrived)
    def set_upto(k, d):
        with guard: ch = J(catalog.CH, {}); ch[k]['upto'] = d; catalog.put(catalog.CH, ch)
    @app.get('/api/chans')
    def api_chans(): return jsonify(chans=chans(), reading=st['read'], comparing=bool(st.get('cross')))
    @app.post('/api/chans')
    def chan_date():
        k, d = request.json.get('id'), str(request.json.get('upto', ''))
        if request.json.get('net') == 'ig':
            ch = J(catalog.CH, {}); u = request.json.get('user'); d = time.strftime('%Y-%m-%d') if d == 'hoy' else d
            if k not in ch and k not in insta(ch): abort(404)
            if u is not None:
                m = re.fullmatch(r'(?:https?://)?(?:www\.)?(?:instagram\.com/)?@?([A-Za-z0-9._]{1,30})/?(?:\?.*)?', str(u).strip())
                if not m: return jsonify(error='Pega su usuario de Instagram, por ejemplo @nombre'), 400
            elif not re.fullmatch(r'\d{4}-\d\d-\d\d', d) or d > time.strftime('%Y-%m-%d'): return jsonify(error='Esa fecha no vale.'), 400
            with guard: S = J(f_ig, {}); S.setdefault(k, {}).update({'user': m[1]} if u is not None else {'upto': d}); catalog.put(f_ig, S)
            return jsonify(ok=True)
        if d == 'hoy': d = next((x['read'] for x in chans() if x['id'] == k and not x.get('only')), '')  # ya los vi: hasta la última vez que se miró el canal
        if k not in J(catalog.CH, {}) or d and not re.fullmatch(r'\d{4}-\d\d-\d\d', d) or d > time.strftime('%Y-%m-%d'): return jsonify(error='Esa fecha no vale.'), 400
        set_upto(k, d); return jsonify(ok=True)
    @app.post('/api/ig/open')
    def ig_open():  # lo que llegue ahora a Descargas será de esta persona
        ch = J(catalog.CH, {}); k = request.json.get('id'); x = insta(ch).get(k) or abort(404); st['ig'] = (time.time(), x['folder'] or catalog_name(ch[k]['title'] if k in ch else k[3:])+'\\'+x['user']); return jsonify(ok=True)
    @app.post('/api/download')
    def download():
        ids = request.json.get('ids'); k = request.json.get('chan'); W = {w['id'] for w in every()}
        if k:
            row = next((x for x in chans() if x['id'] == k), None) or abort(404)
            if row.get('only'): abort(400)
            ids = row['ids']
        if not isinstance(ids, list) or any(i not in W for i in ids): abort(400)
        if not fetch.engine(): return jsonify(error='No encuentro el descargador de VideoProc 9 en este ordenador.'), 404
        M = marks(); put_marks([i for i in ids if M.get(i, {}).get('s') != 'queue'], 'queue')
        if k: set_upto(k, row['upto'])  # al descargar das por buena la fecha
        Q.start(); return jsonify(ok=len(ids))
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
        elif t in ('cola', 'fallo'): L = [dict(w, error=M[w['id']].get('e', '')) for w in every() if M.get(w['id'], {}).get('s') == {'cola': 'queue', 'fallo': 'fail'}[t]]
        elif t == 'no': L = [w for w in W if M.get(w['id'], {}).get('s') == 'no']
        elif t in ('nuevos', 'aparte', 'viejos'):
            up = next((x['upto'] for x in chans() if x['id'] == a.get('chan')), ''); note = {'queue': 'En cola', 'asked': 'Enlace copiado'}
            sw = {b['yt'] for b in better().values() if not b['here']}
            L = [dict(w, error='La tienes de Instagram: esta es la buena' if w['id'] in sw else w['why'] or M.get(w['id'], {}).get('e', '') or note.get(M.get(w['id'], {}).get('s'), '')) for w in every() if M.get(w['id'], {}).get('s') != 'no' and t == ('nuevos' if w['id'] in sw else 'aparte' if w['why'] else 'viejos' if w['date'] < up else 'nuevos')]
        elif t == 'resto': L = [w for w in free if not full(w)]
        else: L = [w for w in free if full(w) and f"{w['slot']}-{int(w['short'])}" == t]
        if a.get('chan'): L = [w for w in L if w['chan'] == a['chan']]
        L = [w for w in L if all(k in f"{w['title']} {w['zone']} {w['author']}".lower() for k in q)]; n = max(0, a.get('page', 0, int)); ch, cat = J(catalog.CH, {}), J(catalog.CAT, {}); per = Counter(w['chan'] for w in free)
        return jsonify(tab=t, total=len(L), items=L[n*24:n*24+24], slots=slots, resto=sum(not full(w) for w in free), asked=sum(M.get(w['id'], {}).get('s') == 'asked' for w in W), no=sum(M.get(w['id'], {}).get('s') == 'no' for w in W), queue=sum(M.get(w['id'], {}).get('s') == 'queue' for w in every()), fail=sum(M.get(w['id'], {}).get('s') == 'fail' for w in every()),
            channels=sorted((dict(id=k, title=x['title'], ok=x['ok'], total=len(cat.get(k, {}).get('videos', {})), missing=per[k]) for k, x in ch.items()), key=lambda x: x['title'].lower()), reading=st['read'], at=min((cat[k]['at'] for k in ch if ch[k]['ok'] and k in cat), default=0))
    @app.get('/api/intake')
    def api_intake(): return jsonify(dl=Q.state(), downloads=downloads(), recent=len(recent()), scanning=st['scan'], error=st['error'], reading=st['read'], folder=str(ROOT), folders=sorted({x['file'].rsplit('\\', 1)[0] for x in c.INV if '\\' in x['file']}, key=str.lower))
    @app.post('/api/wanted/mark')
    def mark():
        ids, s = request.json.get('ids'), request.json.get('state'); W = {w['id'] for w in every()}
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
    return dict(ideas=ideas, better=better, start=lambda: (threading.Thread(target=loop, daemon=True).start(), Q.start(), compare()), wanted=lambda: sum(ready_to_ask(w) for w in missing() if w['id'] not in marks()), recent=recent, scan=scan)
