"""Cola de descargas con el motor que trae VideoProc: baja los vídeos elegidos uno a uno y los deja en la carpeta de su escalador."""
import glob, os, re, shutil, subprocess, threading, time
from pathlib import Path
MIN_FREE = 10e9  # no llenar el disco
BLOCK = re.compile(r'not a bot|HTTP Error 429|rate.?limit', re.I); NET = re.compile(r'WinError 100\d\d|WinError 110\d\d|timed? ?out|getaddrinfo|connection (?:was|aborted|reset|refused)|unreachable', re.I); GONE = re.compile(r'private|unavailable|removed|not available', re.I)
def apps(): return sorted((p for d in ('ProgramFiles(x86)', 'ProgramFiles') for p in glob.glob(os.path.join(os.environ.get(d, 'C:\\none'), 'Digiarty', 'VideoProc Converter AI*', 'VideoProcConverterAI.exe'))), key=lambda p: (int((re.search(r'AI (\d+)', p) or [0, 0])[1]), p), reverse=True)
def engine():
    """Python, descargador (mejor el que VideoProc mantiene al día) y carpeta del programa."""
    for p in apps():
        d = Path(p).parent; py = d/'youtube'/'python.exe'
        for e in (Path(os.environ.get('APPDATA', 'C:\\none'))/'Digiarty'/d.name, d):
            e = e/'youtube'/'downloader-dlp'/'downloader'
            if py.exists() and e.exists(): return py, e, d
def command(eng, vid, stage):
    py, e, d = eng  # -4: en algunas redes YouTube corta las descargas por IPv6
    return [str(py), '-I', str(e), '--ignore-config', '--no-playlist', '-4', '--newline', '--socket-timeout', '30', '--retries', '5', '--js-runtimes', f"deno:{d/'youtube'/'deno'}", '--ffmpeg-location', str(d),
            '-S', 'res:1080,vcodec:h264,ext:mp4:m4a', '--merge-output-format', 'mp4', '--remux-video', 'mp4', '--progress-template', 'download:PCT %(progress._percent_str)s', '-o', str(stage/f'{vid}.%(ext)s'), 'https://www.youtube.com/watch?v='+vid]
class Queue:
    """marks()/mark(ids, estado, error) guardan la cola en disco; info(id) da título y carpeta de destino, o None si ya no hace falta."""
    def __init__(s, stage, root, marks, mark, info, done):
        s.stage, s.root, s.marks, s.mark, s.info, s.done = Path(stage), Path(root), marks, mark, info, done
        s.lock = threading.Lock(); s.on = False; s.now = None; s.pct = 0; s.msg = ''; s.proc = None; s.skip = False; s.count = 0
    def waiting(s): return [i for i, m in sorted(s.marks().items(), key=lambda x: x[1]['at']) if m['s'] == 'queue']
    def state(s): n = s.now; return dict(on=s.on, now=n['title'] if n else '', pct=s.pct, left=len(s.waiting()), msg=s.msg, count=s.count)
    def start(s):
        with s.lock:
            if s.on or not s.waiting(): return
            s.on = True; s.msg = ''; s.skip = False
        threading.Thread(target=s.run, daemon=True).start()
    def stop(s):
        s.skip = True; ids = s.waiting()
        if ids: s.mark(ids, '')
        if s.proc and s.proc.poll() is None: subprocess.run(['taskkill', '/F', '/T', '/PID', str(s.proc.pid)], capture_output=True)
    def run(s):
        while True:
            try:
                while not s.skip and (L := s.waiting()):
                    if shutil.disk_usage(s.root).free < MIN_FREE: s.msg = 'Quedan menos de 10 GB libres en el disco. He parado las descargas.'; break
                    if not s.one(L[0]): break
                    if not s.skip and s.waiting(): time.sleep(4)  # sin prisas con YouTube
            except Exception as e: s.msg = 'Se han parado las descargas: '+str(e)[:160]
            with s.lock:
                s.now = None
                if s.msg or not s.waiting(): s.on = False; return
                s.skip = False  # han pedido más mientras se paraba
    def one(s, vid):
        w = s.info(vid)
        if not w: s.mark([vid], ''); return True
        s.now, s.pct = w, 0; to = s.root/w['folder']/(w['file']+'.mp4')
        if to.exists(): s.mark([vid], 'fail', 'Ya hay un archivo con ese nombre en su carpeta.'); return True
        eng = engine()
        if not eng: s.msg = 'No encuentro el descargador de VideoProc 9 en este ordenador.'; return False
        s.stage.mkdir(parents=True, exist_ok=True); err = ''
        try:
            s.proc = subprocess.Popen(command(eng, vid, s.stage), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding='utf8', errors='replace', env={**os.environ, 'PYTHONIOENCODING': 'utf8'}, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            for l in s.proc.stdout:
                if m := re.match(r'PCT\s+([\d.]+)', l): s.pct = int(float(m[1]))
                elif l.startswith('ERROR'): err = l.strip()
            code = s.proc.wait(); f = s.stage/(vid+'.mp4')
            if s.skip: return False
            if code or not f.exists():
                if BLOCK.search(err): s.msg = 'YouTube ha frenado las descargas. Espera un rato y pulsa «Seguir».'; return False
                if NET.search(err): s.msg = 'Falla la conexión a internet. No se ha perdido nada: pulsa «Seguir» cuando vaya bien.'; return False
                s.mark([vid], 'fail', 'Ya no está disponible en YouTube.' if GONE.search(err) else 'No se ha podido descargar: '+(re.sub(r'^ERROR:\s*(\[\w+\]\s*[\w-]+:\s*)?', '', err)[:160] or 'error desconocido')); return True
            to.parent.mkdir(parents=True, exist_ok=True); shutil.move(str(f), str(to)); s.count += 1; s.done(vid, w); return True
        finally:
            for p in s.stage.glob(vid+'.*'): p.unlink(missing_ok=True)
