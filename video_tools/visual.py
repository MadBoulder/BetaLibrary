"""Compara fotogramas de vídeos locales con las miniaturas públicas de YouTube. Solo lectura. Resultado: data/visual.json"""
import json, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import cv2, numpy as np
DATA = Path(__file__).parent/'data'; ROOT = Path.home()/'Videos'/'VideoProc Converter'; TH = DATA/'thumbs'; TH.mkdir(exist_ok=True)
cv2.setNumThreads(1); T0 = time.time(); BUDGET = float(sys.argv[1]) if len(sys.argv) > 1 else 55
def thumbs(vid):
    out = []
    for n in '123':
        f = TH/f'{vid}_{n}.jpg'
        if not f.exists() or not f.stat().st_size:
            try: f.write_bytes(urllib.request.urlopen(f'https://i.ytimg.com/vi/{vid}/hq{n}.jpg', timeout=8).read())
            except Exception: continue
        im = cv2.imdecode(np.fromfile(str(f), np.uint8), 0)
        if im is not None:
            ys, xs = np.where(im > 18); out.append(im[ys.min():ys.max()+1, xs.min():xs.max()+1] if len(ys) else im)
    return out
def frames(path, dur, n=5):
    out = []
    for i in range(n):
        r = subprocess.run(['ffmpeg','-v','error','-threads','1','-ss',str(dur*(i+.7)/(n+.4)),'-i',str(path),'-frames:v','1','-vf','scale=480:480:force_original_aspect_ratio=decrease','-f','image2pipe','-c:v','mjpeg','-'], capture_output=True, timeout=25)
        im = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), 0) if r.stdout else None
        if im is not None: out.append(im)
    return out
def feats(ims):
    s = cv2.SIFT_create(700); return [x for x in (s.detectAndCompute(i, None) for i in ims) if x[1] is not None and len(x[1]) > 8]
def score(A, B):
    best = 0; bf = cv2.BFMatcher()
    for ka, da in A:
        for kb, db in B:
            g = [m[0] for m in bf.knnMatch(da, db, k=2) if len(m) == 2 and m[0].distance < .72*m[1].distance]
            if len(g) < 8: continue
            H, k = cv2.findHomography(np.float32([ka[m.queryIdx].pt for m in g]), np.float32([kb[m.trainIdx].pt for m in g]), cv2.RANSAC, 5)
            if k is not None: best = max(best, int(k.sum()))
    return best
if __name__ == '__main__':
    inv = json.loads((DATA/'inventory.json').read_text(encoding='utf8')); f = DATA/'visual.json'
    res = json.loads(f.read_text()) if f.exists() else {}
    todo = [r for r in inv if r['dup'] and f"{r['file']}|{r['match_url'][-11:]}" not in res]
    def one(r):
        if time.time()-T0 > BUDGET: return
        try: res[f"{r['file']}|{r['match_url'][-11:]}"] = score(feats(frames(ROOT/r['file'], r['dur'])), feats(thumbs(r['match_url'][-11:])))
        except Exception as e: print('ERR', r['file'][-50:], e)
    with ThreadPoolExecutor(6) as ex: list(ex.map(one, todo))
    f.write_text(json.dumps(res)); print('hechos', len(res), 'faltaban', len(todo), 'seg', round(time.time()-T0))
    for d in ('mismo autor','mismo bloque','variante','dudoso'):
        l = sorted(((res.get(f"{r['file']}|{r['match_url'][-11:]}"), r) for r in inv if r['dup'] == d and f"{r['file']}|{r['match_url'][-11:]}" in res), key=lambda x: -x[0])
        print('==', d, len(l), [x[0] for x in l])
        for sc, r in l[:6]+l[-5:]: print('  ', sc, r['file'][-60:], '=>', r['match'], '|', r['match_climber'])
