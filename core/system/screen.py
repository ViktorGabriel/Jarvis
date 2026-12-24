"""Captura da tela principal em PNG, sem dependências além do numpy.

Usa a API gráfica do Windows (GDI) e gera o PNG à mão com zlib. A imagem só sai do
computador quando o usuário pede para o Jarvis olhar a tela.
"""
import ctypes
import struct
import sys
import zlib

import numpy as np

MAX_WIDTH = 2560  # telas 4K são reduzidas pela metade: o texto continua legível e o envio fica leve
_SRCCOPY, _CAPTUREBLT = 0x00CC0020, 0x40000000


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32), ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32), ("biClrImportant", ctypes.c_uint32),
    ]


def _gdi():
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    handle = ctypes.c_void_p
    # Em 64 bits os handles não cabem no int padrão do ctypes
    user32.GetDC.restype = handle
    user32.GetDC.argtypes = [handle]
    user32.ReleaseDC.argtypes = [handle, handle]
    gdi32.CreateCompatibleDC.restype = handle
    gdi32.CreateCompatibleDC.argtypes = [handle]
    gdi32.CreateCompatibleBitmap.restype = handle
    gdi32.CreateCompatibleBitmap.argtypes = [handle, ctypes.c_int, ctypes.c_int]
    gdi32.SelectObject.restype = handle
    gdi32.SelectObject.argtypes = [handle, handle]
    gdi32.BitBlt.argtypes = [handle, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             handle, ctypes.c_int, ctypes.c_int, ctypes.c_uint32]
    gdi32.GetDIBits.argtypes = [handle, handle, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
    gdi32.DeleteObject.argtypes = [handle]
    gdi32.DeleteDC.argtypes = [handle]
    return user32, gdi32


def capture_bgra() -> np.ndarray:
    """Pixels da tela principal, linha a linha de cima para baixo, em BGRA."""
    if sys.platform != "win32":
        raise OSError("captura de tela só no Windows")
    user32, gdi32 = _gdi()
    try:
        user32.SetProcessDPIAware()  # sem isso, com escala de 125% a captura sai cortada
    except (AttributeError, OSError):
        pass
    width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    screen_dc = user32.GetDC(None)
    if not screen_dc:
        raise OSError("tela indisponível (sessão bloqueada?)")
    memory_dc = gdi32.CreateCompatibleDC(screen_dc)
    bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
    try:
        gdi32.SelectObject(memory_dc, bitmap)
        if not gdi32.BitBlt(memory_dc, 0, 0, width, height, screen_dc, 0, 0, _SRCCOPY | _CAPTUREBLT):
            raise OSError("o Windows recusou a captura")
        header = _BitmapInfoHeader(ctypes.sizeof(_BitmapInfoHeader), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        buffer = ctypes.create_string_buffer(width * height * 4)
        if gdi32.GetDIBits(memory_dc, bitmap, 0, height, buffer, ctypes.byref(header), 0) != height:
            raise OSError("não consegui ler os pixels da tela")
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory_dc)
        user32.ReleaseDC(None, screen_dc)
    pixels = np.frombuffer(buffer.raw, dtype=np.uint8).reshape(height, width, 4)
    return pixels[::2, ::2] if width > MAX_WIDTH else pixels


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def to_png(bgra: np.ndarray) -> bytes:
    height, width = bgra.shape[:2]
    rgb = np.ascontiguousarray(bgra[..., [2, 1, 0]]).reshape(height, width * 3)
    rows = np.hstack([np.zeros((height, 1), dtype=np.uint8), rgb])  # filtro 0 em cada linha
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(rows.tobytes(), 6)) + _chunk(b"IEND", b""))


def capture_png() -> bytes:
    return to_png(capture_bgra())
