"""Qué vídeos del catálogo te faltan: ni en tu carpeta, ni publicados, ni vías/charlas. No descarga nada."""
import re
from collections import Counter, defaultdict
from slugify import slugify
import catalog
NOT = re.compile(r'(?i)(?<![\w.])5\.1?\d[abcd+-]?(?!\d)|rock ?climbing (?:trip|gear)|\b(?:sport ?climb\w*|trad\b|lead climb\w*|via ferrata|big ?wall|multi ?pitch|route ?s(?:e|te)tt?\w*|coordination|asana|vlog|podcast|interview|entrevista|review|unboxing|giveaway|tutorial|training|entren\w+|workout|hangboard|campus ?board|moon ?board|kilter\w*|tension board|spray ?wall|comp(?:etition)?|world cup|ifsc|gym|indoor|rocódromo|rocodromo|boulderhal\w*|campeonato|copa|final|finals|sala|fail(?:ed)?|attempts?|intentos?|probando|projecting|trailer|teaser|highway|hwy|ski\w*|surf\w*)\b')
norm = lambda s: '-'+slugify(re.sub(r"['’`´]", '', s or ''))+'-'
flat = lambda s: slugify(s or '').replace('-', '')
class Finder:
    def __init__(s, PUB, zones, GRADE, tidy_name, slot_of, level):
        s.G, s.name, s.slot, s.level = GRADE, tidy_name, slot_of, level; n = Counter(v['zone'] for v in PUB['videos']); Z = {}
        for z in sorted(zones, key=lambda z: n[z]): Z[norm(z)] = z  # la grafía más usada
        s.zones = sorted(((k, z) for k, z in Z.items() if len(z) > 4), key=lambda x: -len(x[0])); s.pub = PUB['videos']; s.byc = defaultdict(list); s.byn = defaultdict(list)
        for v in s.pub:
            s.byc[flat(v['climber'])].append(v); n = norm(re.sub(r'\(.*?\)', '', v['name'] or ''))
            if len(n) > 5: s.byn[n].append(v)
    def whose(s, names):
        k = {flat(x) for n in names for x in n.split(' / ')}-{''}; return [v for c, L in s.byc.items() if len(c) > 4 and any(c == a or len(a) > 5 and (a in c or c in a) for a in k) for v in L]
    def zone(s, *texts):
        for t in texts:
            n = norm(t); z = next((z for k, z in s.zones if k in n), '')
            if z: return z
        return ''
    def data(s, v):
        t, d = v['t'], v['d']; g = s.G.search(t) or s.G.search(d[:300]); g = re.sub(r'\s*[-_/]\s*V?', '/', g[1]) if g else ''; z = s.zone(t, d[:500], ' '.join(re.findall(r'#(\w+)', d)))
        return dict(name=s.name(t, z), grade=g, zone=z)
    def find(s, chan, videos, local):
        out = []; mine = [(norm(re.sub(r'\(.*?\)', '', v['name'] or '')), v) for v in s.whose([chan['title'], *chan['authors']])]; mine = [(n, v) for n, v in mine if len(n) > 5 and not n.startswith('-unknown')]
        for i, v in videos.items():
            t, d = v['t'], v['d']
            if catalog.clean(t) in local: continue
            n = norm(t); why = 'Demasiado corto' if v['dur'] < 8 else 'Dura más de media hora' if v['dur'] > 1800 else 'Parece vía, sala u otra cosa' if NOT.search(t) or re.search(r'(?i)#(?:sportclimbing|tradclimbing|indoor\w*|moonboard|kilter\w*)', t+d) else 'Ya publicado de este escalador' if any(k in n for k, _ in mine) else ''
            w = s.data(v); nm, g, z = w['name'], w['grade'], w['zone']; same = [x for x in s.byn.get(norm(nm), []) if z and slugify(x['zone'] or '') == slugify(z)]
            if same and not why: why = 'Ya hay una beta de ese bloque'
            out.append(dict(id=i, title=t, date=v['date'], dur=v['dur'], short=v['short'], name=nm, grade=g, zone=z, slot=s.slot(z, g, v['short']) if g else None, long=v['dur'] > 300, why=why))  # why: por qué no te lo propongo
        return out
