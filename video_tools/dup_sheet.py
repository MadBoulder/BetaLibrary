"""Hojas para validar repetidos: 3 momentos del archivo local (arriba) y 3 del vídeo publicado (abajo)."""
import csv, subprocess, numpy as np, visual as V
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw, ImageFont, ImageOps
OUT = V.DATA.parent/'review'; F = lambda s: ImageFont.truetype('arial.ttf', s); FJ = ImageFont.truetype('msgothic.ttc', 19)
rows = [r for r in csv.DictReader(open(V.DATA/'duplicados_revisados.csv', encoding='utf-8-sig'), delimiter=';') if r['revision'] == 'repetido claro']
W, H = 250, 190
def cell(im): c = Image.new('RGB', (W, H), '#111'); im = ImageOps.contain(im, (W, H)); c.paste(im, ((W-im.width)//2, (H-im.height)//2)); return c
def card(a):
    n, r = a; c = Image.new('RGB', (W*3+20, H*2+100), 'white'); d = ImageDraw.Draw(c); font = FJ if any(ord(x) > 0x3000 for x in r['title']) else F(19)
    d.text((8, 6), f"{n}. {r['title']}"[:72], fill='black', font=font); d.text((8, 30), 'Tu archivo: '+r['file'].split('\\')[-1][:75], fill='#b00', font=FJ if font is FJ else F(15))
    V.thumbs(r['url'][-11:])
    for i, q in enumerate((.25, .5, .75)):
        x = subprocess.run(['ffmpeg','-v','error','-threads','1','-ss',str(float(r['dur'])*q),'-i',str(V.ROOT/r['file']),'-frames:v','1','-vf','scale=500:500:force_original_aspect_ratio=decrease','-f','image2pipe','-c:v','mjpeg','-'], capture_output=True, timeout=25).stdout
        if x: c.paste(cell(Image.open(BytesIO(x)).convert('RGB')), (5+i*(W+5), 52))
        t = V.TH/f"{r['url'][-11:]}_{i+1}.jpg"
        if t.exists() and t.stat().st_size: c.paste(cell(Image.open(t).convert('RGB')), (5+i*(W+5), 52+H+22))
    d.text((8, 52+H+2), 'Publicado: '+r['url']+f"   ({r['views']} visitas)", fill='#06c', font=F(15)); return ImageOps.expand(c, 3, '#888')
with ThreadPoolExecutor(5) as ex: C = list(ex.map(card, enumerate(rows, 1)))
for p in range(0, len(C), 8):
    k = C[p:p+8]; w, h = k[0].size; s = Image.new('RGB', (w*2, h*((len(k)+1)//2)), 'white')
    for i, x in enumerate(k): s.paste(x, ((i%2)*w, (i//2)*h))
    s.save(OUT/f'repetidos_{p//8+1}.jpg', quality=88)
print(len(C))
