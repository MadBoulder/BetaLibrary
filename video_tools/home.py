"""Portada y biblioteca: qué falta por programar, trabajo pendiente por área y sugerencias. Se monta desde review_app.py. No sube nada."""
import csv, hashlib, json, os, re, statistics, subprocess, threading, time, unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from flask import abort, jsonify, request, send_file, send_from_directory
from slugify import slugify
import intake, joins, schedule, split
import wanted
from functools import lru_cache
from types import SimpleNamespace
from trash import trash
HERE = Path(__file__).resolve().parent
SLOTS = [(23, -1, 'us', 'Fuera de Europa'), (7, 0, 'easy', 'Europa, grado bajo'), (19, 0, 'hard', 'Europa, grado alto')]  # horas UTC de utils/prompts.py
EU = set('spain italy switzerland united-kingdom france germany czech-republic sweden austria slovenia finland norway andorra portugal poland belgium greece slovakia ireland croatia bulgaria iceland denmark hungary romania serbia luxembourg'.split())
FONT = '3 4 5 5+ 6a 6a+ 6b 6b+ 6c 6c+ 7a 7a+ 7b 7b+ 7c 7c+ 8a 8a+ 8b 8b+ 8c 8c+ 9a'.split()
VS = ['4', '5', '5+', '6a', '6b+', '6c', '7a', '7a+', '7b', '7c', '7c+', '8a', '8a+', '8b', '8b+', '8c', '8c+', '9a']
GRADE = re.compile(r'(?<![^\W_])([Vv]\d{1,2}(?:\s*[-/_]\s*[Vv]?\d{1,2})?|[3-9][abcABC]\+?(?:\s*[-/_]\s*(?:[3-9]?[abcABC]\+?|\+))?)(?:_V\d{1,2}(?:_\d{1,2})?)?(?![^\W_])')
TS = re.compile(r'\b(?:(\d):)?(\d{1,2}):(\d{2})\b')
def level(g):
    m = re.match(r'V(\d+)', g or '', re.I)
    if m: return FONT.index(VS[min(int(m[1]), 17)])
    m = re.match(r'[3-9][abc]?\+?', (g or '').lower()); return FONT.index(m[0]) if m and m[0] in FONT else None
def tidy(s): return re.sub(r'\s+', ' ', ''.join(c for c in s if unicodedata.category(c) not in ('So', 'Cs', 'Cn') and c not in '\ufe0f\u200d')).strip(' .,;:-_[]|"“”')
def balance(s):
    s = s+')' if s.count('(') > s.count(')') else s; return tidy(re.sub(r'\(\s*\)', '', s.strip('( ') if s.count('(') != s.count(')') else s))
def guess_name(stem, zone):
    s = re.sub(r'\[.*?\]', '', stem); m = GRADE.search(s); head = s[:m.start()] if m else s
    for w in (zone, r'boulder(?:ing)?(?: beta)?', r'climbing'): head = re.sub(r'(?i)(?<!\w)'+(re.escape(w) if w == zone else w)+r'(?!\w)', '', head) if w else head
    return balance(head)
def parse_list(desc):
    out = []
    for l in desc.splitlines():
        m = TS.search(l)
        if not m: continue
        r = tidy(l[:m.start()]+' '+l[m.end():]); g = GRADE.search(r)
        n = re.split(r'\s*\((?=\s*(?:V?\d|OS|Flash|FA))|\s*[-–]\s*(?:Climbed|FA\b)|;', r)[0]; g2 = GRADE.search(n); n = n[:g2.start()] if g2 and g2.start() > 2 else n
        out.append((int(m[1] or 0)*3600+int(m[2])*60+int(m[3]), balance(n), re.sub(r'\s*[-_/]\s*V?', '/', g[1]) if g else '', r))
    return sorted(out)
def setup(app, load, save, lock, by_name, key, PUB, ROOT, OUT, DATA, ZONES, DEFAULTS):
    J = lambda p, d: json.loads((DATA/p).read_text(encoding='utf8')) if (DATA/p).exists() else d
    fid = lambda f: hashlib.sha1(f.encode()).hexdigest()[:10]
    INV = J('inventory.json', []); COMP = J('compilations.json', {}); VA = J('visual_author.json', {})
    country = {'cederberg': 'south-africa', 'the-airstrip': 'new-zealand', **{slugify(a['name']): a.get('country') for a in PUB['areas'].values()}};  # las dos primeras aún no están en la web
    zslug = sorted(((z, slugify(z)) for z in ZONES if len(z) > 4), key=lambda x: -len(x[1]))
    names, rev = {}, {}
    p = HERE/'review'/'nombres_lote1.csv'
    if p.exists():
        for r in csv.DictReader(p.open(encoding='utf-8-sig'), delimiter=';'): names[r['ruta']] = r
    p = DATA/'duplicados_revisados.csv'
    if p.exists():
        for r in csv.DictReader(p.open(encoding='utf-8-sig'), delimiter=';'): rev[r['file']] = r
    LIB = {}; ADDED = J('added.json', {}); talk = lambda f: bool(re.match(r'(?i)(evento inteligencia|directo con )', f.split('\\')[-1]))  # charlas, no boulder
    def entry(x):
        f, n = x['file'], names.get(x['file']); stem = f.split('\\')[-1].rsplit('.', 1)[0]
        if 'error' in x or talk(f) or not (ROOT/f).exists(): return None
        g, z = (n['grade'], n['zone']) if n else (x['grade'], x['zone']); ig = x['name_state'] == 'solo código Instagram'
        nm = n['name'] if n else '' if ig else guess_name(stem, z); d = rev.get(f); s = (VA.get(f) or [[0, '']])[0]
        a = ADDED.get(fid(f), {}); return dict(added=a.get('at', 0), id=fid(f), file=f, stem=stem, author=x['author'] or a.get('author', ''), name=nm, grade=re.sub(r'^v(?=\d)', 'V', g).replace('_', '/'), zone=z, dur=x['dur'], w=x['w'], h=x['h'], quality=x['quality'], ig=x['ig'],
            sure=not n or n['estado'].startswith('A'), dup=(d['url'] if d else x['match_url'] if x['dup'] else f'https://youtu.be/{s[1]}' if s[0] >= 25 else ''), dup_note=(d['revision'] if d else x['dup'] or ('imagen parecida' if s[0] >= 25 else '')),
            state='nombre' if not nm else 'datos' if not (g and z) else 'completo', short=x['h'] > x['w'] and 0 < x['dur'] <= 180)
    for x in INV:
        if v := entry(x): LIB[v['id']] = v
    # nombres validados en /validar: mandan sobre lo que dice el archivo
    names_file = Path(os.environ.get('REVIEW_NAMES', DATA/'names.json')); NAMES = J(names_file, {}); BASE = {i: dict(v) for i, v in LIB.items()}
    def apply(i):
        v, n = LIB.get(i), NAMES.get(i)
        if not v: return
        v.clear(); v.update(BASE[i])
        if not n or n['action'] == 'skip': return
        v.update({k: n[k] for k in ('name', 'grade', 'zone')}, author=n.get('climber') or v['author'], sure=True, state='completo', dup='', confirmed=True)
        if n['action'] == 'dup': v.update(dup=n['dup'], dup_note='repetido')
    for i in list(NAMES): apply(i)
    def add(x):  # un archivo recién llegado
        ADDED.update(J('added.json', {})); v = entry(x)
        if v: BASE[v['id']] = dict(v); LIB[v['id']] = v; apply(v['id'])
    props = lambda: {**J('auto_proposals.json', {}), **J('proposals.json', {})}
    def parts(): return joins.groups(LIB, props(), key)
    def proposals():
        out = []; B = IN['better'](); P = props(); G = joins.groups(LIB, P, key)
        for i, p in P.items():
            v = LIB.get(i)
            if v and i in G:  # partes de un mismo vídeo: se validan juntas, en la primera
                if G[i][0]['id'] != i: continue
                v = joins.whole(v, G[i])
            if not v or i in NAMES or i in B or v['state'] == 'completo': continue  # en B: está en YouTube, no hace falta ni validarlo
            same = [dict(id=x['id'], title=x['title'], climber=x['climber']) for x in by_name.get(key(p['name']), []) if slugify(x['zone']) == slugify(p['zone'])][:2] if key(p['name']) else []
            if not same and v['dup']: m = v['dup'].split('/')[-1]; same = [dict(id=x['id'], title=x['title'], climber=x['climber']) for x in PUB['videos'] if x['id'] == m and slugify(x['zone']) == slugify(p['zone'])]
            out.append(dict(p, id=i, climber=p['climber'] or v['author'], dur=v['dur'], short=v['short'], quality=v['quality'], parts=v.get('parts', 1), lone=i not in G and joins.lone(P, i), files=[x['file'] for x in G.get(i, [v])], same=same, group='dup' if same else 'probable' if not p['sure'] else 'grado' if not p['grade'] else 'seguro'))
        return out
    def discarded(q):
        out = []; alive = Counter(f for x in q if x['status'] != 'discarded' for f in joins.files(x)); mb = lambda x: round(sum((ROOT/f).stat().st_size for f in joins.files(x) if (ROOT/f).exists())/1e6)
        for x in q:
            if x['status'] != 'discarded': continue
            v = LIB.get(fid(x['src'])); clip = x['src'] in COMP or bool(alive[x['src']]) or sum(y['src'] == x['src'] for y in q) > 1
            out.append(dict(id=x['id'], kind='clip' if clip else 'file', why='review', name=x['name'], grade=x['grade'], zone=x['zone'], author=x['climber'], src=x['src'].split('\\')[-1], thumb=f"/thumb/{fid(x['src'])}?t={(x['start']+x['end'])/2:.0f}" if v else '', mb=mb(x) if not clip else 0))
        seen = joins.used(q)
        for i, n in list(NAMES.items()):
            v = LIB.get(i)
            if n['action'] == 'dup' and v and v['file'] not in seen: out.append(dict(id=i, kind='file', why='dup', name=v['name'], grade=v['grade'], zone=v['zone'], author=v['author'], src=v['stem'], thumb='/thumb/'+i, dup=v['dup'], mb=round((ROOT/v['file']).stat().st_size/1e6) if (ROOT/v['file']).exists() else 0))
        for i, b in IN['better']().items():  # de Instagram, y ya tienes el mismo de YouTube
            v = LIB.get(i)
            if v and b['here'] and v['file'] not in seen and NAMES.get(i, {}).get('action') != 'dup': out.append(dict(id=i, kind='file', why='yt', name=v['name'] or b['title'], grade=v['grade'] if v['name'] else '', zone=v['zone'] if v['name'] else '', author=v['author'], src=v['stem'], thumb='/thumb/'+i, dup='https://youtu.be/'+b['yt'], pub=b['pub'], mb=round((ROOT/v['file']).stat().st_size/1e6) if (ROOT/v['file']).exists() else 0))
        return out
    def finished(q):
        # recopilatorios de los que ya no queda nada por sacar: cada trozo está exportado (o ya en YouTube) o descartado
        by = {}; out = []; on = online()
        for x in q: by.setdefault(x['src'], []).append(x)
        for src, L in by.items():
            f = ROOT/src
            if (src not in COMP and len(L) < 2) or not f.exists() or jobs.get(fid(src)) == 'working': continue
            ok = [x for x in L if x['status'] == 'approved' and x.get('output') and ((OUT/x['output']).exists() or slugify(Path(x['output']).stem) in on)]
            no = [x for x in L if x['status'] in ('discarded', 'removed')]
            if len(ok)+len(no) != len(L): continue
            c = COMP.get(src, {}); v = LIB.get(fid(src)) or {}
            out.append(dict(id=fid(src), kind='comp', why='comp', name=c.get('title') or f.stem, grade='', zone='', author=v.get('author', ''), src=f.name, thumb='/thumb/'+fid(src) if v else '', mb=round(f.stat().st_size/1e6), saved=len(ok), dropped=len(no), listed=max(0, (c.get('ts') or 0)-len(L))))
        return out
    def uploads(q):
        # originales de un solo vídeo cuya copia editada ya está en YouTube. Se apunta en uploaded.json porque la lista del canal solo llega a 30 días
        now = {slugify(v['title']): v['id'] for v in list(sched.get('videos', []))}; out = []; n = Counter(x['src'] for x in q)
        with lock:
            UP = J('uploaded.json', {}); new = {s: now[s] for x in q if x['status'] == 'approved' and x.get('output') and (s := slugify(Path(x['output']).stem)) in now and UP.get(s) != now[s]}
            if new: UP.update(new); t = DATA/'uploaded.tmp'; t.write_text(json.dumps(UP, ensure_ascii=False, indent=1), encoding='utf8'); os.replace(t, DATA/'uploaded.json')
        for x in q:
            F = [f for n_ in joins.files(x) if (f := ROOT/n_).exists()]
            if x['status'] != 'approved' or not x.get('output') or x['src'] in COMP or n[x['src']] > 1 or jobs.get(fid(x['src'])) == 'working' or not F or (OUT/x['output']).exists(): continue  # si la copia sigue en la carpeta de subidas, aún no se ha subido
            vid = UP.get(slugify(Path(x['output']).stem))
            if vid: out.append(dict(id=x['id'], kind='up', why='up', name=x['name'], grade=x['grade'], zone=x['zone'], author=x['climber'], src=', '.join(f.name for f in F), thumb='/thumb/'+fid(x['src']) if fid(x['src']) in LIB else '', mb=round(sum(f.stat().st_size for f in F)/1e6), url='https://youtu.be/'+vid))
        return out
    def disposable(q): return finished(q)+uploads(q)+discarded(q)
    @app.get('/descartados')
    def discarded_page(): return send_from_directory(HERE, 'discarded.html')
    @app.get('/api/discarded')
    def api_discarded(): return jsonify(items=disposable(load()))
    @app.post('/api/trash')
    def do_trash():
        ids = request.json.get('ids'); done = []; errors = []
        if not isinstance(ids, list) or not 0 < len(ids) <= 500: abort(400)
        for i in ids:
            with lock:  # se vuelve a comprobar cada uno: solo sale lo que sigue descartado
                q = load(); d = next((x for x in disposable(q) if x['id'] == i), None)
                if not d: errors.append('Uno ya no se puede quitar: ha cambiado desde que abriste la página.'); continue
                x = next((x for x in q if x['id'] == i), None)
                if d['kind'] == 'clip': x['status'] = 'removed'; save(q); done.append(i); continue
                src = next(y['src'] for y in q if fid(y['src']) == i) if d['kind'] == 'comp' else x['src'] if d['why'] in ('review', 'up') else LIB[i]['file']; S = joins.files(x) if x and x['src'] == src else [src]; F = [(ROOT/s).resolve() for s in S]; gone = []
                try:
                    if not all(f.is_relative_to(ROOT.resolve()) for f in F): raise RuntimeError('Está fuera de tu carpeta de vídeos.')
                    if x: joins.forget(ROOT, DATA, x) if all(f.exists() for f in F) else None
                    for f in F:
                        if f.exists() or len(F) == 1: trash(f); gone.append(f)
                except RuntimeError as e: errors.append(f"{d['name'] or d['src']}: {e}")
                new = not (DATA/'papelera.csv').exists()
                with (DATA/'papelera.csv').open('a', encoding='utf-8-sig' if new else 'utf8', newline='') as h: csv.writer(h, delimiter=';').writerows([datetime.now().isoformat(timespec='seconds'), str(f), d['name'], d['why']] for f in gone)
                if len(F) > 1 and any(f.exists() for f in F) or len(F) == 1 and not gone: continue  # algo no se ha podido tirar: sigue en la lista
                if d['kind'] == 'comp': save([y for y in q if y['src'] != src or y['status'] == 'approved'])
                elif x and d['kind'] != 'up': save([y for y in q if y['id'] != i])
                for s in S: LIB.pop(fid(s), None)
                done.append(i)
        return jsonify(done=done, errors=errors)
    @app.get('/validar')
    def validate_page(): return send_from_directory(HERE, 'validate.html')
    @app.get('/lib/<i>')
    def lib_video(i): return send_file(ROOT/(LIB.get(i) or abort(404))['file'], conditional=True)
    @app.get('/api/proposals')
    def api_proposals():
        P = proposals(); g = request.args.get('group', ''); L = [p for p in P if not g or p['group'] == g]
        return jsonify(counts=Counter(p['group'] for p in P), total=len(L), items=L[:20], zones=ZONES)
    @app.post('/api/validate')
    def validate():
        L = request.json.get('items'); ok = []
        if not isinstance(L, list) or len(L) > 50: abort(400)
        for x in L:
            i, a = x.get('id'), x.get('action'); d = {k: str(x.get(k) or '').strip()[:120] for k in ('name', 'grade', 'zone', 'climber')}
            if i not in LIB or a not in ('ok', 'dup', 'skip', 'undo'): abort(400)
            if a in ('ok', 'dup') and not (d['name'] and d['zone']): return jsonify(error='Faltan el nombre o la zona.'), 400
            u = str(x.get('dup') or '')
            if a == 'dup' and not re.fullmatch(r'https://youtu\.be/[\w-]{11}', u): abort(400)
            ok.append((i, dict(d, action=a, dup=u, at=datetime.now().isoformat(timespec='seconds'))))
        with lock:
            G = parts()
            for i, d in ok:
                if d['action'] == 'undo':
                    rest = [k for k, n in NAMES.items() if n.get('with') == i]
                    for k in (i, *rest): NAMES.pop(k, None)
                else:
                    rest = [v['id'] for v in G.get(i, []) if v['id'] != i and v['id'] not in NAMES]; NAMES[i] = d
                    for k in rest: NAMES[k] = dict(d, **{'with': i})
                for k in (i, *rest): apply(k)
            t = names_file.with_suffix('.tmp'); t.write_text(json.dumps(NAMES, ensure_ascii=False, indent=1), encoding='utf8'); t.replace(names_file)
        return jsonify(ok=len(ok))
    sched = dict(J('schedule.json', {})); busy = {'sched': False}; seen_files = set(); jobs = {}
    def refresh():
        if busy['sched']: return
        busy['sched'] = True
        def go():
            try: v = schedule.scheduled(days_past=30); sched.clear(); sched.update(at=time.time(), videos=v, error=''); (DATA/'schedule.json').write_text(json.dumps(sched, ensure_ascii=False), encoding='utf8')
            except Exception as e: sched['error'] = f'No he podido leer YouTube: {str(e)[:160]}'
            finally: busy['sched'] = False
        threading.Thread(target=go, daemon=True).start()
    def slot_of(zone, grade, short, file=''):
        c = country.get(slugify(zone)); us = c not in EU if c else file.startswith('USA\\') or grade.upper().startswith('V') or bool(re.search('[\u3040-\u9fff]', zone+grade))
        if us: return 'us'
        l = level(grade); return None if l is None else 'hard' if l >= FONT.index('7b+' if short else '7a') else 'easy'
    def online(): return {slugify(v['title']) for v in sched.get('videos', [])}
    shapes = {}
    def shape(f):
        k = (f.name, f.stat().st_mtime)
        if k not in shapes:
            r = subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height:format=duration','-of','json',str(f)], capture_output=True, text=True, timeout=20)
            try: j = json.loads(r.stdout); w, h, d = j['streams'][0]['width'], j['streams'][0]['height'], float(j['format']['duration']); shapes[k] = h >= w and 0 < d <= 180
            except (ValueError, KeyError, IndexError): shapes[k] = None
        return shapes[k]
    def ready(q):
        on = online(); by = {x['output']: x for x in q if x.get('output') and x['status'] == 'approved'}; out = []
        for f in sorted(OUT.glob('*.mp4')) if OUT.exists() else []:
            x = by.get(f.name); stem = f.stem; m = re.match(r'(.+?)(?:, ([^,.]+))?\. (.+)$', stem); up = slugify(stem) in on; short = shape(f)
            out.append(dict(file=f.name, item=x['id'] if x and (ROOT/x['src']).exists() else '', name=x['name'] if x else m[1] if m else stem, grade=x['grade'] if x else (m[2] or '').replace('_', '/') if m else '', zone=x['zone'] if x else m[3] if m else '', author=x['climber'] if x else '', short=short, uploaded=up))
        return out
    def published(n, z): return any(slugify(v['zone']) == slugify(z) for v in by_name.get(key(n), []))
    def pool(q):
        used = joins.used(q); B = IN['better'](); P = props(); G = joins.groups(LIB, P, key); seen = {slugify(f"{v['title']}") for v in sched.get('videos', [])}; out = []
        for v in list(LIB.values()):
            if v['id'] in B: continue  # el de YouTube tiene mejor calidad
            if v['id'] in G:  # en partes: solo se propone entero, a nombre de la primera
                if G[v['id']][0] is not v or any(x['file'] in used for x in G[v['id']]): continue
                v = joins.whole(v, G[v['id']])
            elif joins.lone(P, v['id']): continue  # falta la otra parte
            if v['state'] != 'completo' or not v['sure'] or v['dup'] or v['quality'] == 'muy baja' or v['file'] in used or not 8 <= v['dur'] <= 300: continue
            if slugify(v['name']) in ('unknown', '') or (not v.get('confirmed') and published(v['name'], v['zone'])) or slugify(f"{v['name']}, {v['grade']}. {v['zone']}") in seen: continue
            out.append(v)
        return out
    views = defaultdict(list)
    for v in PUB['videos']:
        if v.get('viewCount') not in ('0', None): views[slugify(v['zone'])].append(int(v['viewCount']))
    def quiet(zone):  # zona poco famosa: pocas vistas típicas en tu canal, o casi sin vídeos
        x = views.get(slugify(zone), []); return len(x) < 3 or statistics.median(x) < 200
    @lru_cache(20000)
    def people(a): return {k for p in (a or '').split(' / ') if len(k := flat(re.sub(r'(?i)^uploads from ', '', p))) > 2}
    flat = lru_cache(20000)(wanted.flat)
    def same_one(a, K): return any(x == k or min(len(x), len(k)) > 5 and (x in k or k in x) for x in people(a) for k in K)
    def day(d, q, P, R, taken, E):
        cells = []; vids = sched.get('videos', []); now = datetime.now(timezone.utc); who, where = set(), set(); inside = []
        for h, off, k, lab in SLOTS:
            t = datetime(d.year, d.month, d.day, h, tzinfo=timezone.utc)+timedelta(days=off)
            for short in (False, True):
                got = [v for v in vids if v['short'] == short and v['at'][:13] == t.strftime('%Y-%m-%dT%H')]; inside += got
                cells.append(dict(t=t.isoformat(), slot=k, label=lab, short=short, videos=got, past=t < now))
        for v in inside: who |= people(v['climber']); where.add(flat(v['zone']))
        near, spot = set(), set()  # lo ya sugerido en otros huecos del día
        for c in cells:
            if c['videos'] or c['past']: c['ideas'] = []; continue
            seed = d.toordinal(); ok = lambda a, z: not same_one(a, who) and flat(z) not in where; ideas = []
            for r in R:
                if r['file'] not in taken and not r['uploaded'] and r['short'] == c['short'] and slot_of(r['zone'], r['grade'], c['short']) == c['slot']: ideas.append(dict(kind='ready', **r))
            L = [v for v in P if v['id'] not in taken and v['short'] == c['short'] and slot_of(v['zone'], v['grade'], v['short'], v['file']) == c['slot']]
            L.sort(key=lambda v: (v['quality'] != 'ok', hashlib.md5(f"{seed}{v['id']}".encode()).hexdigest())); au = Counter(); lib = []
            for v in L: lib.append((au[v['author']], dict(kind='library', **v))); au[v['author']] += 1
            ideas += [v for _, v in sorted(lib, key=lambda x: x[0])]  # por rondas: uno de cada escalador, luego el segundo de cada uno...
            ideas += [x for x in E if x['id'] not in taken and x['short'] == c['short'] and x['slot'] == c['slot']]  # con nombre y zona por confirmar
            ideas = [v for v in ideas if ok(v['author'], v['zone'])]  # nunca el escalador o la zona de algo ya programado ese día
            if c['slot'] == 'easy' and not c['short']:  # regla de las 08:00: detrás del grado bajo, grado más alto de zonas poco famosas
                far = [dict(r, kind='ready') for r in R if not r['uploaded'] and r['file'] not in taken]+[dict(v, kind='library') for v in P if v['id'] not in taken]+[x for x in E if x['id'] not in taken]
                far = [dict(v, quiet=True) for v in far if not v['short'] and slot_of(v['zone'], v['grade'], False, v['file'] if v['kind'] == 'library' else '') == 'hard' and quiet(v['zone']) and ok(v['author'], v['zone'])]
                ideas += sorted(far, key=lambda v: (v.get('quality') == 'baja', level(v['grade'])))
            rank = {'ready': 0, 'library': 0, 'proposal': 1}; ideas.sort(key=lambda v: (v.get('quiet', False), rank[v['kind']], same_one(v['author'], near) or flat(v['zone']) in spot))
            c['ideas'] = ideas
            if ideas: taken.add(ideas[0].get('id') or ideas[0]['file']); near |= people(ideas[0]['author']); spot.add(flat(ideas[0]['zone']))
        return cells
    def comps(q):
        used = {x['src'] for x in q}; out = []
        for f, c in COMP.items():
            if (ROOT/f).exists(): out.append(dict(id=fid(f), title=c['title'], url='https://youtu.be/'+c['id'], n=c['ts'], lines=c['lineas'], done=f in used, job=jobs.get(fid(f))))
        return sorted(out, key=lambda c: (c['done'], c['n']))
    @app.get('/revisar')
    def review_page(): return send_from_directory(HERE, 'review.html')
    @app.get('/app.<ext>')
    def assets(ext): return send_from_directory(HERE, 'app.'+ext) if ext in ('css', 'js') else abort(404)
    def frame(src, at, t):
        if not t.exists():
            with slots:
                tmp = t.with_name(f'{t.stem}.{threading.get_ident()}.tmp.jpg')
                subprocess.run(['ffmpeg','-v','error','-y','-threads','2','-ss',str(at),'-i',str(src),'-frames:v','1','-vf','scale=240:240:force_original_aspect_ratio=decrease',str(tmp)], capture_output=True, timeout=25)
                if not tmp.exists(): abort(404)
                tmp.replace(t)
        return send_file(t, max_age=86400)
    @app.get('/ready-video/<name>')
    def ready_video(name): return send_file(next((f for f in OUT.glob('*.mp4') if f.name == name), None) or abort(404), conditional=True)
    @app.get('/thumb-ready/<name>')
    def ready_thumb(name):
        f = next((f for f in OUT.glob('*.mp4') if f.name == name), None) or abort(404); (DATA/'libthumbs').mkdir(exist_ok=True)
        return frame(f, 3, DATA/'libthumbs'/f'r{fid(name+str(f.stat().st_mtime))}.jpg')
    @app.get('/biblioteca')
    def library_page(): return send_from_directory(HERE, 'library.html')
    @app.get('/api/home')
    def home():
        if (time.time()-sched.get('at', 0) > 1800 and not sched.get('error')) or 'refresh' in request.args: sched['error'] = ''; refresh()
        q = load(); P, R = pool(q), ready(q); names = {r['file'] for r in R}
        if seen_files-names and not busy['sched']: refresh()  # algo ha salido de la carpeta de subidas: se habrá subido
        seen_files.clear(); seen_files.update(names); C = comps(q); taken = set(); today = date.today(); off = max(0, min(6, request.args.get('day', 1, int))); days = []
        used = joins.used(q)
        E = [dict(id=p['id'], kind='proposal', name=p['name'], grade=p['grade'], zone=p['zone'], author=p['climber'], short=p['short'], quality=p['quality'], parts=p['parts'], slot=slot_of(p['zone'], p['grade'], p['short'], LIB[p['id']]['file'])) for p in proposals() if p['group'] in ('seguro', 'probable') and p['name'] and p['zone'] and p['grade'] and p['quality'] != 'muy baja' and 8 <= p['dur'] <= 300 and not p['lone'] and not used & set(p['files'])]
        W = Counter((w['slot'], w['short']) for w in IN['ideas']()); H = Counter((slot_of(v['zone'], v['grade'], v['short'], v['file']), v['short']) for v in P)
        for i in range(7):
            d = today+timedelta(days=i); c = day(d, q, P, R, taken, E); days.append(dict(off=i, date=d.isoformat(), slots=[dict(short=x['short'], state='ok' if x['videos'] else 'past' if x['past'] else 'gap') for x in c], missing=sum(not x['videos'] and not x['past'] for x in c), cells=c if i == off else None))
        st = Counter(v['state'] for v in list(LIB.values()) if v['file'] not in used); known = {fid(f) for f in COMP}
        return jsonify(wanted=sorted((dict(slot=s, short=k, have=H[(s, k)], n=W[(s, k)]) for s in ('us', 'easy', 'hard') for k in (False, True)), key=lambda x: x['have']), day=off, days=days, youtube=dict(at=sched.get('at'), loading=busy['sched'], error=sched.get('error', '')), ready=R, compilations=[c for c in C if c['n']],
            counts=dict(download=IN['wanted'](), fresh=len(IN['recent']()), discarded=len(disposable(q)), validate=len(proposals()), review=sum(x['status'] == 'pending' for x in q), nozone=sum(x['status'] == 'pending' and not x['zone'] for x in q), ready=sum(not r['uploaded'] for r in R), pool=len(P), nombre=st['nombre'], datos=st['datos'],
            dups=sum(bool(v['dup']) and v['file'] not in used for v in list(LIB.values())), split=sum(1 for c in C if c['n'] and not c['done']), lists=sum(1 for c in C if not c['n'] and c['lines'] >= 3), long=sum(v['dur'] >= 170 and v['quality'] != 'muy baja' and v['id'] not in known for v in list(LIB.values()))))
    @app.get('/api/library')
    def library():
        a = request.args; w = slugify(a.get('q', '')).split('-'); q = load(); used = {f: x for x in q for f in joins.files(x)}; G = parts(); P = {v['id'] for v in pool(q)}; st = a.get('state', ''); L = []; fresh = IN['recent']()
        for v in list(LIB.values()):
            if a.get('author') and v['author'] != a['author']: continue
            if st == 'listos' and v['id'] not in P or st in ('nombre', 'datos') and v['state'] != st or st == 'repetidos' and not v['dup'] or st == 'nuevos' and v not in fresh or st == 'largos' and (v['dur'] < 170 or v['quality'] == 'muy baja'): continue
            if st and v['file'] in used: continue
            if w != [''] and not all(k in slugify(f"{v['stem']} {v['name']} {v['zone']} {v['author']}") for k in w): continue
            L.append(v)
        if st == 'nuevos': L.sort(key=lambda v: -v['added'])
        n = max(0, a.get('page', 0, int)); return jsonify(total=len(L), items=[dict(v, part=[G[v['id']].index(v)+1, len(G[v['id']])] if v['id'] in G else None, queued=used[v['file']]['id'] if v['file'] in used else '') for v in L[n*40:n*40+40]], authors=Counter(v['author'] for v in list(LIB.values()) if v['author']).most_common())
    slots = threading.Semaphore(3)
    @app.get('/thumb/<i>')
    def thumb(i):
        v = LIB.get(i) or abort(404); d = DATA/'libthumbs'; d.mkdir(exist_ok=True); t = request.args.get('t', type=int); at = v['dur']*.4 if t is None else min(max(t, 0), v['dur'])
        return frame(ROOT/v['file'], at, d/(f'{i}.jpg' if t is None else f'{i}_{t}.jpg'))
    @app.post('/api/prepare/<i>')
    def prepare(i):
        v = LIB.get(i) or abort(404)
        if v['state'] != 'completo' and (p := next((p for p in proposals() if p['id'] == i), None)): v = {**v, 'name': p['name'], 'grade': p['grade'], 'zone': p['zone'], 'author': p['climber'], 'sure': p['sure']}  # propuesta: se confirma en Revisar
        q = load(); L = parts().get(i, []); solo = any(x['file'] in joins.used(q) for x in L); F = [x['file'] for x in L] if L and not solo else [v['file']]  # si otra parte ya está en revisión por separado, esta también
        if v['file'] in joins.used(q): F = []
        try: end = length(F) if len(F) > 1 else v['dur']
        except (RuntimeError, OSError) as e: return jsonify(error=str(e)), 500
        with lock:
            q = load(); x = next((x for x in q if v['file'] in joins.files(x)), None)
            if not x:
                note = ' '.join(s for s in ('Falta el nombre.' if not v['name'] else '', '' if v['sure'] else 'El nombre no es seguro.', f"Archivo: {v['stem']}", f"Instagram: https://www.instagram.com/p/{v['ig']}/" if v['ig'] else '', 'Es solo una parte y no tienes el resto: no está completo.' if not L and joins.lone(props(), i) else '') if s)
                m = re.match(r'https://youtu\.be/(.+)', v['dup']); pv = next((p for p in PUB['videos'] if m and p['id'] == m[1]), None)
                x = {**DEFAULTS, **dict(id=i, src=F[0], join=F if len(F) > 1 else [], solo=bool(L) and solo, name=v['name'], grade=v['grade'], zone=v['zone'], climber=v['author'], start=0, end=round(end, 2), speed=1, light=1, stab=False, mute=False, status='pending', note=note, dups=[dict(id=pv['id'], title=pv['title'], climber=pv['climber'])] if pv else [], error='', output='')}
                q.append(x); save(q)
        return jsonify(id=x['id'])
    def length(F): return joins.probe(joins.origin(ROOT, DATA, dict(src=F[0], join=F)))[2]
    def siblings(x):
        # los vídeos de su misma publicación, para unir, separar u ordenar en Revisar
        L = joins.siblings(LIB, x['src']); return [dict(id=v['id'], file=v['file'], n=joins.split(v['file'])[1], dur=v['dur'], name=v['name']) for v in L] if len(L) > 1 else []
    def rejoin(i, F, solo):
        end = length(F) if len(F) > 1 else LIB[fid(F[0])]['dur']
        with lock:
            q = load(); x = next((x for x in q if x['id'] == i), None)
            if not x or x['status'] != 'pending' or any(y['id'] != i and set(F) & set(joins.files(y)) for y in q): raise RuntimeError('Ha cambiado mientras lo unía. Vuelve a cargar la página.')
            x.update(src=F[0], join=F if len(F) > 1 else [], solo=solo, start=0, end=round(end, 2), fast=[], error=''); save(q); return x  # otro vídeo: el recorte de antes ya no vale
    @app.post('/api/item/<i>/join')
    def join(i):
        F = request.json.get('files'); q = load(); x = next((x for x in q if x['id'] == i), None) or abort(404); ok = {v['file'] for v in joins.siblings(LIB, x['src'])}
        if not isinstance(F, list) or not 0 < len(F) <= 20 or not all(isinstance(f, str) and f in ok for f in F) or len(set(F)) != len(F): abort(400)
        if x['status'] != 'pending': return jsonify(error='Devuélvelo a pendientes para cambiar las partes.'), 409
        if any(y['id'] != i and set(F) & set(joins.files(y)) for y in q): return jsonify(error='Esa parte ya está en otro vídeo de esta lista. Descártalo y quítalo de la lista primero.'), 409
        try: return jsonify(rejoin(i, F, len(F) == 1))
        except (RuntimeError, OSError) as e: return jsonify(error=str(e)), 409
    def complete():
        # lo que se preparó suelto antes de saber unir partes, si aún no se ha recortado
        G = parts()
        for x in load():
            L = G.get(fid(x['src'])); F = [v['file'] for v in L or []]
            if not L or x['status'] != 'pending' or x.get('join') or x.get('solo') or x['start'] or x.get('fast') or abs(x['end']-LIB[fid(x['src'])]['dur']) > .3: continue
            try: rejoin(x['id'], F, False)
            except (RuntimeError, OSError) as e: print('No he podido unir', F, e)
    @app.post('/api/split/<i>')
    def do_split(i):
        f = next((f for f, c in COMP.items() if fid(f) == i and c['ts']), None) or abort(404)
        with lock:
            if jobs.get(i) == 'working' or any(x['src'] == f for x in load()): return jsonify(error='Ese recopilatorio ya está en revisión.'), 409
            jobs[i] = 'working'
        def go():
            try:
                c = COMP[f]; L = parse_list(c['desc']); cuts = split.cuts(str(ROOT/f)); dur = next(x['dur'] for x in INV if x['file'] == f); S = []
                for t, *_ in L: n = [k for k in cuts if abs(k-t) <= 4]; S.append(min(n, key=lambda k: abs(k-t)) if n else t)
                head = slugify(c['title']); zone = next((z for z, s in zslug if re.search(rf'(^|-){re.escape(s)}(-|$)', head)), ''); v = LIB[i]; new = []
                for k, (t, name, grade, raw) in enumerate(L):
                    a, b = S[k], S[k+1] if k+1 < len(S) else dur
                    if b-a < 2: continue
                    new.append({**DEFAULTS, **dict(id=fid(f'{f}|{k+1}'), src=f, name=name, grade=grade, zone=zone, climber=v['author'], start=round(a+.1, 2), end=round(b-.1, 2), speed=1, light=1, stab=False, mute=False, status='pending', note=('' if zone else 'Falta la zona. ')+f'Texto original: {raw}', dups=[dict(id=p['id'], title=p['title'], climber=p['climber']) for p in by_name.get(key(name), []) if slugify(p['zone']) == slugify(zone)][:3] if key(name) else [], error='', output='')})
                with lock: q = load(); have = {x['id'] for x in q}; save(q+[x for x in new if x['id'] not in have])
                jobs[i] = 'done'
            except Exception as e: jobs[i] = 'error: '+str(e)[:150]
        threading.Thread(target=go, daemon=True).start(); return jsonify(ok=True)
    IN = intake.setup(app, SimpleNamespace(ROOT=ROOT, DATA=DATA, LIB=LIB, INV=INV, PUB=PUB, ZONES=ZONES, GRADE=GRADE, guess_name=guess_name, level=level, slot_of=slot_of, pool=pool, lock=lock, load=load, by_name=by_name, key=key, fid=fid, skip=talk, add=add))
    return dict(siblings=siblings, complete=complete, intake=IN, parse=parse_list, pool=pool, LIB=LIB, slot_of=slot_of)
