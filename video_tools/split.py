"""Parte un recopilatorio usando los minutos de la descripción original, ajustados al corte de plano más cercano.
Uso: split.py <video> <plan.json> <carpeta_salida>   plan = [[segundos, "nombre", "grado"], ...]. No modifica el original."""
import json, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
def cuts(v):
    r = subprocess.run(['ffmpeg','-hide_banner','-threads','8','-i',v,'-an','-vf','scale=320:-2,scdet=threshold=6','-f','null','-'], capture_output=True, text=True, encoding='utf8', errors='replace')
    return [float(x) for x in re.findall(r'lavfi\.scd\.time: *([\d.]+)', r.stderr)]
def main(v, plan, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True); P = json.loads(Path(plan).read_text(encoding='utf8'))
    C = cuts(v); dur = float(subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',v], capture_output=True, text=True).stdout)
    S = []
    for t, *_ in P:
        n = [c for c in C if abs(c-t) <= 4]; S.append((min(n, key=lambda c: abs(c-t)), True) if n else (t, False))
    J = []
    for i, (t, name, grade) in enumerate(P):
        a = S[i][0]; b = S[i+1][0] if i+1 < len(S) else dur
        J.append(dict(n=i+1, name=name, grade=grade, start=round(a, 2), end=round(b, 2), dicho=t, corte=S[i][1], file=re.sub(r'[\\/:*?"<>|]', '_', f'{i+1:02d} {name}, {grade}.mp4')))
    def cut(j):
        r = subprocess.run(['ffmpeg','-v','error','-y','-ss',str(j['start']+.08),'-i',v,'-t',str(j['end']-j['start']-.16),'-c:v','h264_nvenc','-preset','p5','-cq','19','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k',str(out/j['file'])], capture_output=True, text=True); j['error'] = r.stderr[:200]
    with ThreadPoolExecutor(2) as ex: list(ex.map(cut, J))
    (out/'clips.json').write_text(json.dumps(J, ensure_ascii=False, indent=1), encoding='utf8')
    for j in J: print(j['n'], j['name'], j['grade'], j['start'], '->', j['end'], 'corte' if j['corte'] else 'SIN CORTE', j['error'])
if __name__ == '__main__': main(*sys.argv[1:])
