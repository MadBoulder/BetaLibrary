"""Junta lo leído (data/yt_read.txt y data/ig_read.txt) en data/proposals.json, que se valida en /validar.
Líneas: clave|nombre|grado|zona|s(eguro) o p(robable)|nota. Vacío = lo que ya se leía del archivo."""
import json, re
import sources as S
def main():
    A = {x['id']: x for x in S.pending()}; f = S.D/'names.json'; O = json.loads((S.D/'order.json').read_text()); M = json.loads((S.D/'yt_match.json').read_text(encoding='utf8')); f = S.D/'proposals.json'; P = json.loads(f.read_text(encoding='utf8')) if f.exists() else {}
    stem = {x['stem']: x for x in A.values()}; new = 0
    for src, name in (('yt', 'yt_read.txt'), ('ig', 'ig_read.txt')):
        for l in (S.D/name).read_text(encoding='utf8').splitlines():
            k, n, g, z, c, note = (l.split('|')+['']*6)[:6]; x = A.get(O[int(k)]) if src == 'yt' else stem.get(k)
            if not x or not c: continue
            st = x['stem']
            if 'BERRUTI' in x['author']:
                m = re.search(r'\(([4-9][abc]?\+?(?:_(?:[4-9][abc]|\+)\+?|_[abc]\b)?)[ _]*-?V?', st); g = g or (m[1].replace('_', '/') if m else '')
                n = n or re.split(r',? *\((?=[4-9]|Fa\b|FA\b|stand)|, *(?=[\(📍F])|📍| FA\b', re.sub(r'^\W+', '', st))[0].strip(' ,')
            t = M.get(x['id'], {}); w = re.search(r'Escala ([^,.]+)', note)
            P[x['id']] = dict(name=n or x['name'], grade=(g or x['grade']).replace('_', '/'), zone=z or x['zone'], climber=w[1] if w else '', sure=c == 's', note=note, text=' '.join(filter(None, [t.get('title', st), re.sub(r'\s+', ' ', t.get('desc', ''))[:200]])) if src == 'yt' else st,
                url='https://youtu.be/'+t['id'] if t else 'https://www.instagram.com/p/'+x['ig']+'/' if x['ig'] else ''); new += 1
    f.write_text(json.dumps(P, ensure_ascii=False, indent=1), encoding='utf8'); print(new, 'propuestas', len(P)); return P
if __name__ == '__main__': main()
