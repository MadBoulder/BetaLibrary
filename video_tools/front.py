"""Pone delante la ventana de un programa (Windows la deja detrás del navegador si la abre otro proceso)."""
import ctypes, os, time
from ctypes import wintypes as w
U, K = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32'); PROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
U.EnumWindows.argtypes = [PROC, w.LPARAM]; U.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
for f in (U.IsWindowVisible, U.IsIconic, U.SetForegroundWindow, U.GetWindowTextLengthW): f.argtypes = [w.HWND]
U.ShowWindow.argtypes = [w.HWND, ctypes.c_int]; U.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
K.OpenProcess.restype = w.HANDLE; K.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]; K.CloseHandle.argtypes = [w.HANDLE]; K.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
def exe(pid):
    h = K.OpenProcess(0x1000, False, pid)
    if not h: return ''
    b = ctypes.create_unicode_buffer(1024); n = w.DWORD(1024); ok = K.QueryFullProcessImageNameW(h, 0, b, ctypes.byref(n)); K.CloseHandle(h); return b.value if ok else ''
def windows(path):
    out = []
    def each(h, _):
        if U.IsWindowVisible(h) and U.GetWindowTextLengthW(h):
            p = w.DWORD(); U.GetWindowThreadProcessId(h, ctypes.byref(p))
            if os.path.normcase(exe(p.value)) == os.path.normcase(path): out.append(h)
        return True
    U.EnumWindows(PROC(each), 0); return out
def bring(path, wait=0):
    end = time.time()+wait
    while not (L := windows(path)):
        if time.time() >= end: return False
        time.sleep(.3)
    h = L[0]
    if U.IsIconic(h): U.ShowWindow(h, 9)
    for top in (-1, -2): U.SetWindowPos(h, top, 0, 0, 0, 0, 0x43)  # encima de todo y luego normal: queda delante
    U.SetForegroundWindow(h); return True
def opened(path):
    """Recién lanzado: primero sale la portada y luego la ventana buena."""
    if bring(path, 40):
        L = set(windows(path)); time.sleep(3)
        if set(windows(path))-L: bring(path)
