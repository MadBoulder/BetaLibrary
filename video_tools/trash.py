"""Manda un archivo a la papelera de Windows (recuperable). Nunca borra de forma definitiva sin que Windows lo pregunte."""
import ctypes, os
from ctypes import wintypes
class OP(ctypes.Structure):
    _fields_ = [('hwnd', wintypes.HWND), ('wFunc', wintypes.UINT), ('pFrom', wintypes.LPCWSTR), ('pTo', wintypes.LPCWSTR), ('fFlags', ctypes.c_uint16), ('fAnyOperationsAborted', wintypes.BOOL), ('hNameMappings', ctypes.c_void_p), ('lpszProgressTitle', wintypes.LPCWSTR)]
def trash(path):
    p = os.path.abspath(path)
    if not os.path.isfile(p): raise RuntimeError('El archivo ya no está en su carpeta.')
    if ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(p)[0]+'\\') != 3: raise RuntimeError('Ese disco no tiene papelera; no lo borro.')
    ctypes.windll.ole32.CoInitialize(None)
    try:
        buf = ctypes.create_unicode_buffer(p+'\0'); op = OP(None, 3, ctypes.cast(buf, wintypes.LPCWSTR), None, 0x40 | 0x10 | 0x4 | 0x4000, False, None, None)  # deshacer, sin confirmar, sin ventana, avisar si no cabe en la papelera
        r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    finally: ctypes.windll.ole32.CoUninitialize()
    if r or op.fAnyOperationsAborted or os.path.exists(p): raise RuntimeError('Windows no ha podido moverlo. ¿Está abierto en otro programa?')
