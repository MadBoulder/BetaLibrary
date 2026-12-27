"""Inventario de vídeos pendientes. SOLO LECTURA sobre los vídeos: escribe data/inventory.json y .csv.
Uso: env/Scripts/python.exe video_tools/inventory.py [--refresh]"""
import csv, json, os, re, subprocess, sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).parent; DATA = Path(os.environ.get('REVIEW_DATA', HERE / 'data')); sys.path.insert(0, str(HERE.parent))
from slugify import slugify
ROOT = Path(os.environ.get('REVIEW_ROOT', Path.home() / 'Videos' / 'VideoProc Converter'))
EXT = ('.mp4', '.webm', '.mov', '.avi', '.mkv')
IG = re.compile(r'^([BCD][A-Za-z0-9_-]{10})(?:_(\d+))?$')
IG_IN = re.compile(r'(?<![A-Za-z0-9_-])([BCD][A-Za-z0-9_-]{10})(?![A-Za-z0-9])')
DATED = re.compile(r'^(.+?)__(\d{4}-\d\d-\d\dT\d{6})')
GRADE = re.compile(r'(?<![A-Za-z0-9])(?:f)?([4-9][abc]\+?|v\s?1?\d\+?)(?:\s?[/_-]\s?(?:v?1?\d\+?|[4-9]?[abc]?\+?))?(?![A-Za-z0-9])', re.I)
FONT = ['4','5','5+','6a','6a+','6b','6b+','6c','6c+','7a','7a+','7b','7b+','7c','7c+','8a','8a+','8b','8b+','8c','8c+','9a']
V2F = {0:(0,1),1:(1,3),2:(2,4),3:(3,6),4:(5,7),5:(7,8),6:(9,9),7:(10,10),8:(11,12),9:(13,13),10:(14,14),11:(15,15),12:(16,16),13:(17,17),14:(18,18),15:(19,19),16:(20,20),17:(21,21)}
def grade_range(g):
    g = (g or '').lower().replace(' ', '')
    m = re.match(r'v(\d+)', g)
    if m: return V2F.get(int(m[1]))
    m = re.match(r'([4-9][abc]?\+?)', g)
    return (FONT.index(m[1]),)*2 if m and m[1] in FONT else None
def grades_ok(a, b):
    a, b = grade_range(a), grade_range(b)
    return None if not a or not b else a[0]-1 <= b[1] and b[0] <= a[1]+1
def published(refresh):
    f = DATA/'published.json'
    if refresh or not f.exists():
        import utils.MadBoulderDatabase as D
        vids = [{k: x.get(k) for k in ('id','name','grade','climber','zone','zone_code','title','date','viewCount')} for z in D.getAllVideoData().values() for x in z.values()]
        areas = {k: {'name': a['name'], 'country': a.get('country')} for k, a in D.getAreasData().items()}
        f.write_text(json.dumps({'videos': vids, 'areas': areas}, ensure_ascii=False), encoding='utf8')
    return json.loads(f.read_text(encoding='utf8'))
def probe(p):
    r = subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height:stream_side_data=rotation:format=duration,size,bit_rate','-of','json',str(p)], capture_output=True, timeout=20)
    j = json.loads(r.stdout); s = j['streams'][0]; w, h = s['width'], s['height']
    if any(abs(int(x.get('rotation', 0))) in (90, 270) for x in s.get('side_data_list', [])): w, h = h, w
    return dict(w=w, h=h, dur=round(float(j['format']['duration']),1), mb=round(int(j['format']['size'])/1e6,1), kbps=int(j['format'].get('bit_rate',0))//1000)
VARIANT = set('sit sitstart sds assis assise sentado sentada stand standing low lower lowball direct directe directo directa left right gauche droite izquierda derecha extension extended variation variante variant eliminate link linkup dyno traverse traversia travesia meio project part start block dalt baix esquerra dreta cortado cortada super alternative alt 2 3 ii iii b c up down full short long high center centre'.split())
NOISE = set('the a an el la le les los las lo il o os as de del di da do of en in a at y and et i e bouldering boulder boulders climbing climb bloc bloque block escalada sector secteur settore linea fa first ascent sends uncut video beta by v f fb font vs'.split())
norm = lambda s: '-' + slugify(re.sub(r"['’`´]", '', s or '')) + '-'
def main():
    os.chdir(HERE.parent); pub = published('--refresh' in sys.argv); areas = pub['areas']
    cache_f = DATA/'probe.json'; cache = json.loads(cache_f.read_text(encoding='utf8')) if cache_f.exists() else {}
    files = [Path(d)/f for d,_,x in os.walk(ROOT) for f in x if f.lower().endswith(EXT)]
    def get(p):
        k = f'{p.relative_to(ROOT)}|{p.stat().st_size}'
        if k not in cache:
            try: cache[k] = probe(p)
            except Exception as e: cache[k] = {'error': str(e)[:100]}
        return cache[k]
    with ThreadPoolExecutor(6) as ex: meta = list(ex.map(get, files))
    cache_f.write_text(json.dumps(cache), encoding='utf8')
    names = defaultdict(list)
    for v in pub['videos']:
        n = norm(re.sub(r'\(.*?\)', '', v['name'] or ''))
        if len(n) >= 6 and not n.startswith('-unknown'): names[n].append(v)
    zones = sorted(((norm(a['name']), k) for k, a in areas.items()), key=lambda x: -len(x[0]))
    climbers = {v['climber'] for v in pub['videos'] if v['climber']}
    cl = {c: slugify(re.sub(r'@', '', c)).replace('-', '') for c in climbers}
    def is_climber(folder, c):
        f = folder.replace('-', ''); x = cl.get(c, '')
        return len(x) > 4 and len(f) > 4 and (x in f or f in x)
    rows = []
    for p, m in zip(files, meta):
        rel = p.relative_to(ROOT); st = p.stem
        parts = [re.sub(r' - (Videos|Shorts)$', '', x) for x in rel.parts[:-1] if x not in ('USA','UK')]
        folders = [slugify(x) for x in parts]
        r = dict(file=str(rel), author=' / '.join(parts), **m); ig = IG.match(st) if re.search(r'[\d_-]|[a-z][A-Z]', st[1:]) else None; dt = DATED.match(st)
        inn = None if ig else next((c for c in IG_IN.findall(st) if re.search(r'\d', c) and re.search(r'[a-z]', c) and re.search(r'[A-Z]', c)), None)
        r['ig'] = ig[1] if ig else inn or ''; r['ig_date'] = dt[2] if dt else ''
        t = norm(st); g = GRADE.search(st); r['grade'] = g[1] if g else ''
        r['zone'] = next((areas[k]['name'] for z, k in zones if len(z) > 6 and z in t), '')
        best = (0, None)
        if not ig and not dt:
            base = re.sub(r'\([^)]*\)', lambda q: q[0] if set(slugify(q[0]).split('-')) & VARIANT else ' ', st) if parts[:1] == ['dedopodicrew'] else st
            tok = norm(base).strip('-').split('-')
            for i in range(len(tok)):
                for j in range(i+1, min(len(tok), i+9)+1):
                    n = '-' + '-'.join(tok[i:j]) + '-'
                    for v in names.get(n, ()):
                        if slugify(v['zone'] or '') == n.strip('-'): continue
                        zmatch = norm(v['zone']) in t; gm = grades_ok(r['grade'], v['grade']); a = any(is_climber(f, v['climber']) for f in folders)
                        s = 1 + 3*zmatch + 3*a + (1 if gm else -2 if gm is False else 0) + min(len(n)-2, 20)/20 + (1 if i == 0 else 0)
                        if r['zone'] and not zmatch and not a: s -= 2
                        if s > best[0]: best = (s, v, a, zmatch, tok[:i], tok[j:], gm)
        r['match'] = ''; r['match_url'] = ''; r['dup'] = ''
        if best[1]:
            v = best[1]; r['match'] = v['title']; r['match_url'] = 'https://youtu.be/' + v['id']; r['match_climber'] = v['climber']
            pt = set(norm(v['title']).strip('-').split('-')); au = set('-'.join(folders).split('-'))
            skip = pt | au | NOISE | set(slugify(r['grade']).split('-')) | set(slugify(r['zone']).split('-'))
            rest = [x for x in best[4] + best[5] if x not in skip and not re.fullmatch(r'v?\d+[abc]?|[abc]', x)]
            diff = (set(best[4] + best[5]) & VARIANT - {'a','b','c','2','3','block'}) ^ (pt & VARIANT - set(norm(v['name']).strip('-').split('-')) - {'a','b','c','2','3','block'})
            same = not diff and len([x for x in best[4] if x in rest]) == 0 and best[6] is not False
            r['rest'] = ' '.join(rest)
            r['dup'] = '' if best[0] < 3 else 'variante' if diff and best[0] >= 5 else 'dudoso' if not same or best[0] < 5 else 'mismo autor' if best[2] else 'mismo bloque'
            if not r['dup']: r['match'] = r['match_url'] = ''
        r['name_state'] = 'solo código Instagram' if ig or dt else 'formato correcto' if re.match(r'^.+\. [^.]+$', st) and r['zone'] and st.lower().endswith(r['zone'].lower()) and not slugify(st).startswith('unknown') else 'zona y grado en el nombre' if r['zone'] and r['grade'] else 'incompleto'
        lo = min(m.get('w', 0), m.get('h', 0)); r['short'] = bool(m.get('h', 0) >= m.get('w', 1) and m.get('dur', 999) <= 180)
        r['quality'] = 'error' if 'error' in m else 'muy baja' if lo < 480 else 'baja' if lo < 720 else 'ok'
        rows.append(r)
    (DATA/'inventory.json').write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding='utf8')
    cols = ['file','author','name_state','grade','zone','dup','match','match_climber','match_url','ig','ig_date','short','quality','w','h','dur','mb','kbps']
    with open(DATA/'inventory.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, cols, delimiter=';', extrasaction='ignore'); w.writeheader(); w.writerows(rows)
    print(len(rows), Counter(r['name_state'] for r in rows), Counter(r['dup'] for r in rows), Counter(r['quality'] for r in rows), sep='\n')
if __name__ == '__main__': main()
