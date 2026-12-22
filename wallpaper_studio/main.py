#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Wallpaper Studio — papel de parede por monitor (Windows)
=========================================================
• Detecta as telas conectadas (resolução física, Hz, escala do Windows, posição, principal)
• Papel de parede diferente em cada tela  OU  uma imagem estendida em todas
• Modos iguais aos do Windows: Preencher, Ajustar, Ampliar, Lado a lado, Centralizar, Estender
  — só que individual por tela
• Ajuste fino por tela: posição, escala, rotação, perspectiva H/V, espelhar, cor de fundo
• Mouse: arrastar = mover · roda = zoom · Ctrl+roda = girar · Shift+arrastar = perspectiva
• Aplica no Windows montando UMA imagem do tamanho da área de trabalho virtual
  e usando o estilo "Estender" (Span) — assim cada tela recebe exatamente o seu pedaço.

Rodar:  pip install -r requirements.txt   →   python main.py   (ou F5 no VS Code)
"""
from __future__ import annotations

import ctypes
import json
import math
import os
import sys
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QActionGroup, QBrush, QColor, QFont, QGuiApplication, QIcon,
                           QImage, QImageReader, QKeySequence, QPainter, QPainterPath,
                           QPen, QPixmap, QTransform, QFontDatabase, QFontMetrics)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QColorDialog, QDialog,
                               QDialogButtonBox, QGridLayout,
                               QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea,
                               QSizePolicy, QSlider, QSplitter, QStackedWidget, QStatusBar,
                               QSystemTrayIcon,
                               QToolButton, QVBoxLayout, QWidget)

import animado

IS_WIN = sys.platform == "win32"
APP_NAME = "Wallpaper Studio"
APP_VERSAO = "1.6.0"      # maior.menor.correção — aumente a cada .exe novo (regra do CLAUDE.md)
DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "WallpaperStudio"
CONFIG_FILE = DATA_DIR / "config.json"
IMG_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tif", ".tiff", ".jfif") + animado.VIDEO_EXT
ACCENT = "#0a84ff"        # azul do sistema (Apple, tema escuro)
ICON_NAME = "wallpaper_engine_macos_bigsur_icon_189566.ico"


def resource_path(name: str) -> Path:
    """Arquivo ao lado do main.py, ou dentro do .exe do PyInstaller (sys._MEIPASS)."""
    base = getattr(sys, "_MEIPASS", None)
    return (Path(base) if base else Path(__file__).resolve().parent) / name


def app_icon() -> QIcon:
    return QIcon(str(resource_path(ICON_NAME)))


_ICON_FONT: str | None = None


def glyph_icon(code: str, color: str = "#f5f5f7", size: int = 16) -> QIcon:
    """Ícone desenhado com a fonte de ícones do Windows (Segoe Fluent/MDL2); vazio se não houver."""
    global _ICON_FONT
    if _ICON_FONT is None:
        fams = set(QFontDatabase.families())
        _ICON_FONT = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in fams), "")
    if not _ICON_FONT:
        return QIcon()
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    f = QFont(_ICON_FONT)
    f.setPixelSize(size)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, code)
    p.end()
    return QIcon(pm)


def with_icon(btn, code: str, color: str = "#f5f5f7"):
    """Põe o ícone no botão (alinhado ao texto). Retorna True se conseguiu."""
    ic = glyph_icon(code, color)
    if ic.isNull():
        return False
    btn.setIcon(ic)
    btn.setIconSize(QSize(16, 16))
    if isinstance(btn, QPushButton) and btn.text():
        btn.setText("  " + btn.text())     # respiro entre o ícone e o texto
    return True

# (chave interna, rótulo igual ao do Windows, dica)
FIT_MODES = [
    ("fill", "Preencher", "Cobre a tela inteira, cortando sobras (padrão do Windows)"),
    ("fit", "Ajustar", "Mostra a imagem inteira; sobra vira cor de fundo"),
    ("stretch", "Ampliar", "Estica para o tamanho exato da tela (pode distorcer)"),
    ("tile", "Lado a lado", "Repete a imagem no tamanho original"),
    ("center", "Centralizar", "Tamanho original no centro da tela"),
]


# ════════════════════════════════════════════════════════════════════════════
#  Modelo
# ════════════════════════════════════════════════════════════════════════════
@dataclass
class WallCfg:
    image: str = ""
    mode: str = "fill"
    scale: float = 100.0      # %
    offset_x: float = 0.0     # % da largura da tela
    offset_y: float = 0.0     # % da altura da tela
    rotation: float = 0.0     # graus
    persp_h: float = 0.0      # -100..100  (+ = lado direito "mais longe")
    persp_v: float = 0.0      # -100..100  (+ = topo "mais longe")
    flip_h: bool = False
    flip_v: bool = False
    bg: str = "#000000"

    def copy(self) -> "WallCfg":
        return WallCfg(**asdict(self))

    def key(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)

    def reset_adjust(self):
        self.scale, self.offset_x, self.offset_y = 100.0, 0.0, 0.0
        self.rotation = self.persp_h = self.persp_v = 0.0
        self.flip_h = self.flip_v = False

    @staticmethod
    def from_dict(d: dict) -> "WallCfg":
        """Lê um dict vindo de config/perfil; valor de tipo errado ou fora da faixa vira o padrão."""
        base = WallCfg()
        if not isinstance(d, dict):
            return base
        limits = {"scale": (10, 500), "offset_x": (-200, 200), "offset_y": (-200, 200),
                  "rotation": (-180, 180), "persp_h": (-100, 100), "persp_v": (-100, 100)}
        out = {}
        for f in fields(WallCfg):
            if f.name not in d:
                continue
            v, default = d[f.name], getattr(base, f.name)
            if isinstance(default, bool):
                if isinstance(v, bool):
                    out[f.name] = v
            elif isinstance(default, float):
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                    lo, hi = limits[f.name]
                    out[f.name] = float(max(lo, min(hi, v)))
            elif f.name == "mode":
                if v in {k for k, _, _ in FIT_MODES}:
                    out[f.name] = v
            elif f.name == "bg":
                if isinstance(v, str) and QColor(v).isValid():
                    out[f.name] = v
            elif isinstance(v, str):
                out[f.name] = v
        return WallCfg(**out)


@dataclass
class SpanAdj:
    """Ajuste da parte de UMA tela quando a imagem está estendida em todas."""
    offset_x: float = 0.0     # % da largura da tela
    offset_y: float = 0.0     # % da altura da tela
    scale: float = 100.0      # %

    def key(self) -> tuple:
        return (self.offset_x, self.offset_y, self.scale)

    def is_default(self) -> bool:
        return self.key() == (0.0, 0.0, 100.0)

    @staticmethod
    def from_dict(d: dict) -> "SpanAdj":
        out = SpanAdj()
        if not isinstance(d, dict):
            return out
        for name, lo, hi in (("offset_x", -200, 200), ("offset_y", -200, 200), ("scale", 10, 500)):
            v = d.get(name)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                setattr(out, name, float(max(lo, min(hi, v))))
        return out


@dataclass
class Monitor:
    index: int
    device: str               # \\.\DISPLAY1
    name: str                 # nome amigável
    x: int
    y: int
    w: int
    h: int
    hz: int = 0
    primary: bool = False
    scale_pct: int = 100
    edid_id: str = ""                 # ex.: GSM7768 (vem do DeviceID do Windows)
    size_mm: tuple = (0, 0)           # tamanho físico lido do EDID (0, 0 = desconhecido)
    qscreen: object = field(default=None, repr=False, compare=False)


# ════════════════════════════════════════════════════════════════════════════
#  Detecção de monitores
# ════════════════════════════════════════════════════════════════════════════
def _detect_windows() -> list[Monitor]:
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    try:
        shcore = ctypes.windll.shcore
    except OSError:
        shcore = None

    class RECT(ctypes.Structure):
        _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                    ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT),
                    ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]

    class DISPLAY_DEVICEW(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32),
                    ("DeviceString", wintypes.WCHAR * 128), ("StateFlags", wintypes.DWORD),
                    ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]

    class DEVMODEW(ctypes.Structure):
        _fields_ = [
            ("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD),
            ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD),
            ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
            ("dmPositionX", wintypes.LONG), ("dmPositionY", wintypes.LONG),
            ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD),
            ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short),
            ("dmYResolution", ctypes.c_short), ("dmTTOption", ctypes.c_short),
            ("dmCollate", ctypes.c_short), ("dmFormName", wintypes.WCHAR * 32),
            ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD),
            ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD),
            ("dmDisplayFlags", wintypes.DWORD), ("dmDisplayFrequency", wintypes.DWORD),
            ("dmICMMethod", wintypes.DWORD), ("dmICMIntent", wintypes.DWORD),
            ("dmMediaType", wintypes.DWORD), ("dmDitherType", wintypes.DWORD),
            ("dmReserved1", wintypes.DWORD), ("dmReserved2", wintypes.DWORD),
            ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD),
        ]

    MonitorEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                         ctypes.POINTER(RECT), wintypes.LPARAM)
    user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(RECT),
                                           MonitorEnumProc, wintypes.LPARAM]
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
    user32.EnumDisplaySettingsW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                                            ctypes.POINTER(DEVMODEW)]
    user32.EnumDisplayDevicesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                                           ctypes.POINTER(DISPLAY_DEVICEW), wintypes.DWORD]
    if shcore:
        shcore.GetDpiForMonitor.argtypes = [wintypes.HMONITOR, ctypes.c_int,
                                            ctypes.POINTER(wintypes.UINT),
                                            ctypes.POINTER(wintypes.UINT)]

    handles = []
    proc = MonitorEnumProc(lambda hmon, hdc, rc, lp: handles.append(hmon) or True)
    user32.EnumDisplayMonitors(None, None, proc, 0)

    out = []
    for h in handles:
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if not user32.GetMonitorInfoW(h, ctypes.byref(mi)):
            continue
        dev = mi.szDevice
        r = mi.rcMonitor
        x, y, w, hh, hz = r.left, r.top, r.right - r.left, r.bottom - r.top, 0
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(DEVMODEW)
        if user32.EnumDisplaySettingsW(dev, 0xFFFFFFFF, ctypes.byref(dm)):  # ENUM_CURRENT_SETTINGS
            x, y = dm.dmPositionX, dm.dmPositionY          # sempre em pixels físicos
            w, hh = dm.dmPelsWidth, dm.dmPelsHeight
            hz = dm.dmDisplayFrequency
        name = dev
        dd = DISPLAY_DEVICEW()
        dd.cb = ctypes.sizeof(DISPLAY_DEVICEW)
        if user32.EnumDisplayDevicesW(dev, 0, ctypes.byref(dd), 0) and dd.DeviceString:
            name = dd.DeviceString
        eid = ""
        partes = dd.DeviceID.split("\\")
        if len(partes) > 1 and partes[0].upper() == "MONITOR":
            eid = partes[1]
        scale = 100
        if shcore:
            dx, dy = wintypes.UINT(), wintypes.UINT()
            try:
                if shcore.GetDpiForMonitor(h, 0, ctypes.byref(dx), ctypes.byref(dy)) == 0:
                    scale = round(dx.value / 96 * 100)
            except Exception:
                pass
        out.append(Monitor(0, dev, name, x, y, w, hh, hz, bool(mi.dwFlags & 1), scale, edid_id=eid))
    return out


def _detect_qt() -> list[Monitor]:
    out = []
    prim = QGuiApplication.primaryScreen()
    for s in QGuiApplication.screens():
        g, r = s.geometry(), s.devicePixelRatio()
        out.append(Monitor(0, s.name(), s.model() or s.name(),
                           round(g.x() * r), round(g.y() * r),
                           round(g.width() * r), round(g.height() * r),
                           round(s.refreshRate()),
                           prim is not None and s.name() == prim.name(), round(r * 100)))
    return out


def _attach_qt_screens(mons: list[Monitor]):
    """Liga cada monitor ao QScreen (para o 'Identificar') e pega um nome mais amigável."""
    screens = QGuiApplication.screens()
    for m in mons:
        best, bd = None, float("inf")
        for s in screens:
            if s.name() == m.device:
                best = s
                break
            g, r = s.geometry(), s.devicePixelRatio()
            d = (abs(g.x() * r - m.x) + abs(g.y() * r - m.y)
                 + abs(g.width() * r - m.w) + abs(g.height() * r - m.h))
            if d < bd:
                best, bd = s, d
        m.qscreen = best
        if best is not None:
            nm, model = best.name(), best.model()
            if nm and not nm.startswith("\\\\.\\") and nm != m.device:
                m.name = nm
            elif model:
                m.name = model


def _device_order(dev: str) -> int:
    digits = "".join(c for c in dev if c.isdigit())
    return int(digits) if digits else 999


def detect_monitors() -> list[Monitor]:
    mons: list[Monitor] = []
    if IS_WIN:
        try:
            mons = _detect_windows()
        except Exception as e:  # noqa: BLE001
            print("Detecção Win32 falhou, usando Qt:", e)
    if not mons:
        mons = _detect_qt()
    mons.sort(key=lambda m: _device_order(m.device))
    for m in mons:
        m.size_mm = edid_size_mm(m.edid_id)
    for i, m in enumerate(mons, 1):
        m.index = i
    _attach_qt_screens(mons)
    return mons


def virtual_bbox(mons: list[Monitor]) -> tuple[int, int, int, int]:
    if not mons:
        return 0, 0, 1920, 1080
    minx = min(m.x for m in mons)
    miny = min(m.y for m in mons)
    maxx = max(m.x + m.w for m in mons)
    maxy = max(m.y + m.h for m in mons)
    return minx, miny, maxx - minx, maxy - miny


# ════════════════════════════════════════════════════════════════════════════
#  Imagens
# ════════════════════════════════════════════════════════════════════════════
_VIDEO_FRAMES: dict[str, QImage] = {}      # primeiro quadro de cada vídeo (decodificar custa)


class ImageStore:
    PREVIEW_MAX = 1800

    def __init__(self):
        self._prev: dict[str, tuple] = {}
        self._thumbs: dict[str, QPixmap] = {}

    @staticmethod
    def _read(path: str) -> QImage:
        if not path or not os.path.isfile(path):
            return QImage()
        if animado.is_video(path):
            img = _VIDEO_FRAMES.get(path)
            if img is None:
                img = animado.first_frame(path)
                if img is None:
                    return QImage()
                _VIDEO_FRAMES[path] = img
            return img
        r = QImageReader(path)
        r.setAutoTransform(True)        # respeita rotação EXIF de fotos de celular
        return r.read()

    def preview(self, path: str):
        """(imagem reduzida para pré-visualização, (largura, altura) originais)"""
        if not path:
            return None, (0, 0)
        if path not in self._prev:
            img = self._read(path)
            if img.isNull():
                self._prev[path] = (None, (0, 0))
            else:
                size = (img.width(), img.height())
                if max(size) > self.PREVIEW_MAX:
                    img = img.scaled(self.PREVIEW_MAX, self.PREVIEW_MAX,
                                     Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
                img = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
                self._prev[path] = (img, size)
        return self._prev[path]

    def full(self, path: str):
        img = self._read(path)
        return None if img.isNull() else img

    def thumb(self, path: str, w=128, h=72) -> QPixmap | None:
        key = f"{path}|{w}x{h}"
        if key not in self._thumbs:
            img, _ = self.preview(path)
            if img is None:
                return None
            s = img.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                           Qt.TransformationMode.SmoothTransformation)
            s = s.copy((s.width() - w) // 2, (s.height() - h) // 2, w, h)
            self._thumbs[key] = QPixmap.fromImage(s)
        return self._thumbs[key]

    def forget(self, path: str):
        self._prev.pop(path, None)
        _VIDEO_FRAMES.pop(path, None)
        for k in [k for k in self._thumbs if k.startswith(path + "|")]:
            self._thumbs.pop(k)


# ════════════════════════════════════════════════════════════════════════════
#  Renderização (mesma função para prévia e para o arquivo final)
# ════════════════════════════════════════════════════════════════════════════
def square_to_quad(q) -> QTransform:
    """Homografia do quadrado unitário (0,0)(1,0)(1,1)(0,1) → quadrilátero q."""
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = q
    sx, sy = x0 - x1 + x2 - x3, y0 - y1 + y2 - y3
    if abs(sx) < 1e-9 and abs(sy) < 1e-9:
        return QTransform(x1 - x0, y1 - y0, 0, x3 - x0, y3 - y0, 0, x0, y0, 1)
    dx1, dx2, dy1, dy2 = x1 - x2, x3 - x2, y1 - y2, y3 - y2
    den = dx1 * dy2 - dx2 * dy1
    if abs(den) < 1e-12:
        return QTransform()
    g = (sx * dy2 - dx2 * sy) / den
    h = (dx1 * sy - sx * dy1) / den
    a, b, c = x1 - x0 + g * x1, x3 - x0 + h * x3, x0
    d, e, f = y1 - y0 + g * y1, y3 - y0 + h * y3, y0
    return QTransform(a, d, g, b, e, h, c, f, 1)


def keystone_quad(rect: QRectF, ph: float, pv: float, rot_deg: float):
    """Cantos (TL, TR, BR, BL) do retângulo com perspectiva e rotação aplicadas."""
    k = 0.6
    ph, pv = max(-100.0, min(100.0, ph)) / 100.0, max(-100.0, min(100.0, pv)) / 100.0
    s_r, s_l = 1 - max(ph, 0) * k, 1 + min(ph, 0) * k
    s_t, s_b = 1 - max(pv, 0) * k, 1 + min(pv, 0) * k
    cx, cy = rect.center().x(), rect.center().y()
    hw, hh = rect.width() / 2, rect.height() / 2
    pts = [(cx - hw * s_t, cy - hh * s_l), (cx + hw * s_t, cy - hh * s_r),
           (cx + hw * s_b, cy + hh * s_r), (cx - hw * s_b, cy + hh * s_l)]
    if rot_deg:
        a = math.radians(rot_deg)
        ca, sa = math.cos(a), math.sin(a)
        pts = [(cx + (x - cx) * ca - (y - cy) * sa, cy + (x - cx) * sa + (y - cy) * ca)
               for x, y in pts]
    return pts


def paint_wallpaper(p: QPainter, cfg: WallCfg, img: QImage | None,
                    orig_w: int, orig_h: int, target: QRectF, k: float):
    """
    Desenha o papel de parede de `cfg` dentro de `target`.
    k = pixels de saída por pixel físico da tela (1.0 no arquivo final, <1 na prévia).
    `img` pode ser uma versão reduzida; orig_w/orig_h são as dimensões reais.
    """
    p.save()
    if p.hasClipping():
        p.setClipRect(target, Qt.ClipOperation.IntersectClip)
    else:
        p.setClipRect(target)
    p.fillRect(target, QColor(cfg.bg))
    if img is None or img.isNull() or orig_w <= 0 or orig_h <= 0:
        p.restore()
        return
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    W, H = target.width(), target.height()
    iw, ih = orig_w, orig_h
    su = max(cfg.scale, 1) / 100.0
    if cfg.mode == "fill":
        s = max(W / iw, H / ih)
        bw, bh = iw * s, ih * s
    elif cfg.mode == "fit":
        s = min(W / iw, H / ih)
        bw, bh = iw * s, ih * s
    elif cfg.mode == "stretch":
        bw, bh = W, H
    else:  # center / tile → tamanho original
        bw, bh = iw * k, ih * k
    bw, bh = bw * su, bh * su
    cx = target.center().x() + cfg.offset_x / 100.0 * W
    cy = target.center().y() + cfg.offset_y / 100.0 * H

    if cfg.mode == "tile":
        src = img
        if cfg.flip_h or cfg.flip_v:
            src = img.transformed(QTransform.fromScale(-1 if cfg.flip_h else 1,
                                                       -1 if cfg.flip_v else 1))
        quad = keystone_quad(target, cfg.persp_h, cfg.persp_v, cfg.rotation)
        world = (QTransform.fromTranslate(-target.x(), -target.y())
                 * QTransform.fromScale(1 / W, 1 / H) * square_to_quad(quad))
        p.setTransform(world, True)
        brush = QBrush(src)
        brush.setTransform(QTransform.fromScale(bw / src.width(), bh / src.height())
                           * QTransform.fromTranslate(cx - bw / 2, cy - bh / 2))
        p.fillRect(target.adjusted(-W, -H, W, H), brush)
    else:
        rect = QRectF(cx - bw / 2, cy - bh / 2, bw, bh)
        quad = keystone_quad(rect, cfg.persp_h, cfg.persp_v, cfg.rotation)
        dw, dh = img.width(), img.height()
        pre = QTransform()
        if cfg.flip_h or cfg.flip_v:
            pre = QTransform(-1 if cfg.flip_h else 1, 0, 0, -1 if cfg.flip_v else 1,
                             dw if cfg.flip_h else 0, dh if cfg.flip_v else 0)
        t = pre * QTransform.fromScale(1 / dw, 1 / dh) * square_to_quad(quad)
        p.setTransform(t, True)
        p.drawImage(0, 0, img)
    p.restore()


def paint_span_part(p: QPainter, cfg: WallCfg, adj: SpanAdj, img: QImage | None,
                    orig_w: int, orig_h: int, bbox: QRectF, part: QRectF, k: float):
    """
    Modo estendido: desenha a imagem inteira (`bbox` = área de todas as telas) mas só dentro de
    `part` (uma tela). `adj` desloca/amplia somente o que aparece nessa tela, sem mexer nas outras.
    """
    p.save()
    if p.hasClipping():
        p.setClipRect(part, Qt.ClipOperation.IntersectClip)
    else:
        p.setClipRect(part)
    p.fillRect(part, QColor(cfg.bg))
    c = part.center()
    s = max(adj.scale, 1) / 100.0
    t = (QTransform.fromTranslate(-c.x(), -c.y()) * QTransform.fromScale(s, s)
         * QTransform.fromTranslate(c.x() + adj.offset_x / 100.0 * part.width(),
                                    c.y() + adj.offset_y / 100.0 * part.height()))
    p.setTransform(t, True)
    paint_wallpaper(p, cfg, img, orig_w, orig_h, bbox, k)
    p.restore()


# ════════════════════════════════════════════════════════════════════════════
#  Tamanho real das telas (modo estendido "como fica de verdade")
# ════════════════════════════════════════════════════════════════════════════
@dataclass
class PhysCfg:
    """Uma tela no mundo real: diagonal e posição do canto superior esquerdo, em cm."""
    diag_in: float = 0.0      # polegadas (0 = desconhecido)
    x_cm: float = 0.0
    y_cm: float = 0.0

    def key(self) -> tuple:
        return (self.diag_in, self.x_cm, self.y_cm)

    @staticmethod
    def from_dict(d: dict) -> "PhysCfg":
        out = PhysCfg()
        if not isinstance(d, dict):
            return out
        for name, lo, hi in (("diag_in", 0, 200), ("x_cm", -1000, 1000), ("y_cm", -1000, 1000)):
            v = d.get(name)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                setattr(out, name, float(max(lo, min(hi, v))))
        return out


def parse_edid_size_mm(edid: bytes) -> tuple[int, int]:
    """Tamanho da imagem (mm) do EDID: 1º descritor de timing (mm, preciso) ou bytes 21/22 (cm)."""
    if len(edid) < 128:
        return 0, 0
    if edid[54] or edid[55]:
        w = edid[66] | ((edid[68] >> 4) << 8)
        h = edid[67] | ((edid[68] & 0x0F) << 8)
        if w and h:
            return w, h
    w, h = edid[21] * 10, edid[22] * 10
    return (w, h) if w and h else (0, 0)


def edid_size_mm(eid: str) -> tuple[int, int]:
    """Lê do registro (só leitura) o tamanho físico da tela com este id; (0, 0) se não achar."""
    if not (IS_WIN and eid):
        return 0, 0
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{eid}") as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    with winreg.OpenKey(k, winreg.EnumKey(k, i) + r"\Device Parameters") as kp:
                        r = parse_edid_size_mm(bytes(winreg.QueryValueEx(kp, "EDID")[0]))
                except OSError:
                    continue
                if r != (0, 0):
                    return r
    except OSError:
        pass
    return 0, 0


def phys_size_cm(m: "Monitor", p: PhysCfg) -> tuple[float, float]:
    """Largura e altura reais (cm) a partir da diagonal e da resolução (proporção dos pixels)."""
    hip = math.hypot(m.w, m.h)
    if hip <= 0:
        return 0.0, 0.0
    k = p.diag_in * 2.54 / hip
    return m.w * k, m.h * k


def phys_defaults(mons) -> dict:
    """Valores iniciais: diagonal do EDID (ou estimada) e posição seguindo a disposição do Windows."""
    out: dict = {}
    for m in mons:
        wmm, hmm = m.size_mm
        if wmm > 0 and hmm > 0:
            diag = math.hypot(wmm, hmm) / 25.4
        else:       # sem EDID: chute pela escala do Windows (100% = 96 ppi)
            diag = math.hypot(m.w, m.h) / (96.0 * max(100, m.scale_pct) / 100.0)
        out[m.device] = PhysCfg(round(diag, 1), 0.0, 0.0)
    if not mons:
        return out
    ref = next((m for m in mons if m.primary), mons[0])
    rw, rh = phys_size_cm(ref, out[ref.device])
    if rw <= 0 or rh <= 0:         # tela principal sem pixels: sem como posicionar
        return out
    d_ref = ref.w / rw
    for m in mons:
        if m is ref:
            continue
        w, h = phys_size_cm(m, out[m.device])
        if w <= 0 or h <= 0:
            continue
        if m.x >= ref.x + ref.w:
            x = rw + (m.x - ref.x - ref.w) / d_ref
        elif m.x + m.w <= ref.x:
            x = -w - (ref.x - m.x - m.w) / d_ref
        else:
            x = (m.x - ref.x) / d_ref
        if m.y >= ref.y + ref.h:
            y = rh + (m.y - ref.y - ref.h) / d_ref
        elif m.y + m.h <= ref.y:
            y = -h - (ref.y - m.y - m.h) / d_ref
        else:
            y = (m.y - ref.y) / d_ref
        out[m.device].x_cm, out[m.device].y_cm = x, y
    return out


def span_layout(mons, phys):
    """
    Modo "tamanho real": a imagem fica num PLANO medido em cm e cada tela mostra a janela do plano
    que ela ocupa na vida real. Devolve (retângulo do plano, {device: (parte do plano, transformação
    plano → pixels da tela)}) ou None se faltar dado de alguma tela.
    A unidade do plano é "pixel da tela mais densa" (nada é reduzido).
    """
    itens = []
    for m in mons:
        p = (phys or {}).get(m.device)
        if p is None or p.diag_in <= 0:
            return None
        w, h = phys_size_cm(m, p)
        if w <= 0 or h <= 0:
            return None
        itens.append((m, p, w, h, m.w / w))
    if not itens:
        return None
    x0 = min(p.x_cm for _, p, _, _, _ in itens)
    y0 = min(p.y_cm for _, p, _, _, _ in itens)
    x1 = max(p.x_cm + w for _, p, w, _, _ in itens)
    y1 = max(p.y_cm + h for _, p, _, h, _ in itens)
    s0 = max(d for *_, d in itens)
    plane = QRectF(0, 0, (x1 - x0) * s0, (y1 - y0) * s0)
    parts = {}
    for m, p, w, h, d in itens:
        part = QRectF((p.x_cm - x0) * s0, (p.y_cm - y0) * s0, w * s0, h * s0)
        f = d / s0
        parts[m.device] = (part, QTransform.fromTranslate(-part.x(), -part.y()) * QTransform.fromScale(f, f))
    return plane, parts


def span_overlaps(mons, phys, adj, limite: float = 0.3) -> list:
    """
    Modo estendido: pares de telas (índice, índice) que estão mostrando quase a mesma parte da imagem
    (por escala/posição individual muito afastadas). É isso que parece "uma cópia da imagem".
    """
    lay = span_layout(mons, phys) if phys else None
    if lay is not None:
        rects = {m.device: lay[1][m.device][0] for m in mons}
    else:
        minx, miny, _, _ = virtual_bbox(mons)
        rects = {m.device: QRectF(m.x - minx, m.y - miny, m.w, m.h) for m in mons}
    reg = {}
    for m in mons:
        r = rects[m.device]
        a = (adj or {}).get(m.device) or SpanAdj()
        sc = max(a.scale, 1) / 100.0
        w, h = r.width() / sc, r.height() / sc
        cx = r.center().x() - a.offset_x / 100.0 * r.width() / sc
        cy = r.center().y() - a.offset_y / 100.0 * r.height() / sc
        reg[m.device] = QRectF(cx - w / 2, cy - h / 2, w, h)
    out = []
    for i in range(len(mons)):
        for j in range(i + 1, len(mons)):
            ra, rb = reg[mons[i].device], reg[mons[j].device]
            inter = ra.intersected(rb)
            if inter.isEmpty():
                continue
            menor = min(ra.width() * ra.height(), rb.width() * rb.height())
            if menor > 0 and inter.width() * inter.height() / menor > limite:
                out.append((mons[i].index, mons[j].index))
    return out


def build_composite(mons, cfgs, span_mode, span_cfg, store: ImageStore, span_adj=None, phys=None) -> QImage:
    """Imagem única do tamanho da área de trabalho virtual (pixels físicos)."""
    minx, miny, bw, bh = virtual_bbox(mons)
    out = QImage(bw, bh, QImage.Format.Format_RGB32)
    out.fill(QColor("#000000"))
    p = QPainter(out)
    loaded: dict[str, QImage | None] = {}

    def get(path):
        if path not in loaded:
            loaded[path] = store.full(path) if path else None
        return loaded[path]

    if span_mode:
        img = get(span_cfg.image)
        iw, ih = (img.width(), img.height()) if img else (0, 0)
        for m in mons:
            adj = (span_adj or {}).get(m.device) or SpanAdj()
            lay = span_layout(mons, phys) if phys else None
            if lay is not None:        # tamanho real: cada tela mostra a sua janela do plano em cm
                plane, parts = lay
                part, tf = parts[m.device]
                p.save()
                p.translate(m.x - minx, m.y - miny)
                p.setTransform(tf, True)
                paint_span_part(p, span_cfg, adj, img, iw, ih, plane, part, 1.0)
                p.restore()
                continue
            paint_span_part(p, span_cfg, adj, img, iw, ih, QRectF(0, 0, bw, bh),
                            QRectF(m.x - minx, m.y - miny, m.w, m.h), 1.0)
    else:
        for m in mons:
            c = cfgs[m.device]
            img = get(c.image)
            paint_wallpaper(p, c, img, img.width() if img else 0, img.height() if img else 0,
                            QRectF(m.x - minx, m.y - miny, m.w, m.h), 1.0)
    p.end()
    return out


def set_windows_wallpaper_span(path: str) -> bool:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop", 0,
                        winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "WallpaperStyle", 0, winreg.REG_SZ, "22")   # 22 = Estender
        winreg.SetValueEx(k, "TileWallpaper", 0, winreg.REG_SZ, "0")
        winreg.SetValueEx(k, "JPEGImportQuality", 0, winreg.REG_DWORD, 100)
    SPI_SETDESKWALLPAPER, SPIF = 20, 0x01 | 0x02
    return bool(ctypes.windll.user32.SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, path, SPIF))


# ════════════════════════════════════════════════════════════════════════════
#  Widgets
# ════════════════════════════════════════════════════════════════════════════
def _fit_bold(btn: QPushButton):
    """Botão que fica em negrito (marcado/accent) precisa de largura pelo texto em negrito,
    senão o fim do texto é cortado."""
    f = QFont(btn.font())
    f.setBold(True)
    f.setPointSizeF(10)
    btn.setMinimumWidth(QFontMetrics(f).horizontalAdvance(btn.text()) + 40)


class NoWheelSlider(QSlider):
    """Só reage à roda do mouse se estiver com foco; senão a roda rola o painel."""

    def __init__(self, *a):
        super().__init__(*a)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class NoWheelSpin(QDoubleSpinBox):
    def __init__(self, *a):
        super().__init__(*a)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class NoWheelCombo(QComboBox):
    def __init__(self, *a):
        super().__init__(*a)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class SliderRow(QWidget):
    valueChanged = Signal(float)

    def __init__(self, label, lo, hi, default=0.0, suffix="", decimals=0, step=1.0):
        super().__init__()
        self.setObjectName("pageBody")      # mesmo fundo do painel (senão aparece uma faixa mais escura)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.default = default
        self._mult = 10 ** decimals
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 2)
        v.setSpacing(2)
        top = QHBoxLayout()
        lab = QLabel(label)
        lab.setObjectName("rowLabel")
        lab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # nunca alarga o painel
        lab.setToolTip(label)
        self.spin = NoWheelSpin()
        self.spin.setRange(lo, hi)
        self.spin.setDecimals(decimals)
        self.spin.setSingleStep(step)
        self.spin.setSuffix(suffix)
        self.spin.setFixedWidth(84)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        rst = QToolButton()
        if not with_icon(rst, "", "#98989f"):
            rst.setText("↺")
        rst.setToolTip("Voltar ao padrão")
        rst.setObjectName("mini")
        rst.clicked.connect(lambda: self.setValue(self.default, emit=True))
        top.addWidget(lab, 1)
        top.addWidget(self.spin)
        top.addWidget(rst)
        self.slider = NoWheelSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(int(lo * self._mult), int(hi * self._mult))
        v.addLayout(top)
        v.addWidget(self.slider)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        self.setValue(default)

    def _from_slider(self, iv):
        self.spin.blockSignals(True)
        self.spin.setValue(iv / self._mult)
        self.spin.blockSignals(False)
        self.valueChanged.emit(iv / self._mult)

    def _from_spin(self, fv):
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(fv * self._mult)))
        self.slider.blockSignals(False)
        self.valueChanged.emit(fv)

    def value(self) -> float:
        return self.spin.value()

    def setValue(self, v, emit=False):
        for w in (self.spin, self.slider):
            w.blockSignals(True)
        self.spin.setValue(v)
        self.slider.setValue(int(round(v * self._mult)))
        for w in (self.spin, self.slider):
            w.blockSignals(False)
        if emit:
            self.valueChanged.emit(self.spin.value())


class ThumbView(QWidget):
    """Miniatura da imagem. Desenha sozinha: não tem tamanho próprio, então nunca alarga o painel."""

    def __init__(self):
        super().__init__()
        self._pm: QPixmap | None = None
        self.setFixedHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(1)

    def setPixmap(self, pm: QPixmap):
        self._pm = pm
        self.update()

    def minimumSizeHint(self):
        return QSize(1, 150)

    def sizeHint(self):
        return QSize(1, 150)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.setClipPath(path)
        if self._pm is not None:
            p.drawPixmap(self.rect(), self._pm)
        p.setClipping(False)
        p.setPen(QPen(QColor("#38383a"), 1))
        p.drawPath(path)


class PhysPreview(QWidget):
    """Desenho em escala das telas na posição real (cm)."""

    def __init__(self):
        super().__init__()
        self.rects: list = []            # (rótulo, x, y, w, h) em cm
        self.setMinimumHeight(190)

    def set_rects(self, rects):
        self.rects = rects
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#161618"))
        if not self.rects:
            return
        x0 = min(r[1] for r in self.rects)
        y0 = min(r[2] for r in self.rects)
        x1 = max(r[1] + r[3] for r in self.rects)
        y1 = max(r[2] + r[4] for r in self.rects)
        sc = min((self.width() - 24) / max(1e-6, x1 - x0), (self.height() - 24) / max(1e-6, y1 - y0))
        ox = (self.width() - (x1 - x0) * sc) / 2 - x0 * sc
        oy = (self.height() - (y1 - y0) * sc) / 2 - y0 * sc
        f = QFont(self.font())
        f.setPointSizeF(9)
        f.setBold(True)
        p.setFont(f)
        for label, x, y, w, h in self.rects:
            rc = QRectF(ox + x * sc, oy + y * sc, w * sc, h * sc)
            p.setPen(QPen(QColor(ACCENT), 1.6))
            p.setBrush(QColor("#2c2c2e"))
            p.drawRoundedRect(rc, 5, 5)
            p.setPen(QColor("#f5f5f7"))
            p.drawText(rc, Qt.AlignmentFlag.AlignCenter, label)


class PhysicalDialog(QDialog):
    """Pergunta o tamanho (diagonal) e a posição real de cada tela; a resolução vem do Windows."""

    def __init__(self, mons, phys, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tamanho real das telas")
        self.setMinimumWidth(640)
        self.mons = list(mons)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        intro = QLabel("Informe a <b>diagonal</b> de cada tela e <b>onde ela fica na vida real</b>. "
                       "A resolução o Windows já informa. Com isso o app calcula como a imagem realmente "
                       "aparece: do mesmo tamanho, em centímetros, em todas as telas.<br>"
                       "Posição = canto superior esquerdo da tela, medido a partir do canto superior "
                       "esquerdo da primeira (cm; negativo = à esquerda/acima).")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        v.addWidget(intro)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        for c, t in enumerate(("Tela", "Diagonal", "Tamanho real", "Posição X (cm)", "Posição Y (cm)")):
            lab = QLabel(t)
            lab.setObjectName("rowLabel")
            grid.addWidget(lab, 0, c)
        self.rows: dict = {}
        for r, m in enumerate(self.mons, 1):
            p = phys.get(m.device) or PhysCfg()
            nome = QLabel(f"Tela {m.index}\n{m.w}×{m.h}")
            nome.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            diag = QDoubleSpinBox()
            diag.setRange(3, 200)
            diag.setDecimals(1)
            diag.setSingleStep(0.1)
            diag.setSuffix(" pol")
            diag.setValue(p.diag_in if p.diag_in > 0 else 24.0)
            info = QLabel("")
            info.setObjectName("muted")
            sx, sy = QDoubleSpinBox(), QDoubleSpinBox()
            for sp, val in ((sx, p.x_cm), (sy, p.y_cm)):
                sp.setRange(-1000, 1000)
                sp.setDecimals(2)
                sp.setSingleStep(0.5)
                sp.setSuffix(" cm")
                sp.setValue(val)
            for c, w in enumerate((nome, diag, info, sx, sy)):
                grid.addWidget(w, r, c)
            self.rows[m.device] = (diag, sx, sy, info)
            for sp in (diag, sx, sy):
                sp.valueChanged.connect(self._refresh)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(2, 1)
        v.addLayout(grid)
        self.preview = PhysPreview()
        v.addWidget(self.preview)
        bar = QHBoxLayout()
        self.btn_edid = QPushButton("Ler do monitor")
        self.btn_edid.setToolTip("Preenche de novo com o tamanho que o monitor informa ao Windows (EDID) "
                                 "e a posição da disposição do Windows")
        self.btn_edid.clicked.connect(self._reset)
        bar.addWidget(self.btn_edid)
        bar.addStretch(1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Usar")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        bar.addWidget(self.buttons)
        v.addLayout(bar)
        self._refresh()

    def _reset(self):
        defs = phys_defaults(self.mons)
        for m in self.mons:
            diag, sx, sy, _ = self.rows[m.device]
            d = defs[m.device]
            diag.setValue(d.diag_in)
            sx.setValue(d.x_cm)
            sy.setValue(d.y_cm)

    def result_phys(self) -> dict:
        return {m.device: PhysCfg(float(self.rows[m.device][0].value()), float(self.rows[m.device][1].value()),
                                  float(self.rows[m.device][2].value())) for m in self.mons}

    def _refresh(self, *_):
        ph = self.result_phys()
        rects = []
        for m in self.mons:
            p = ph[m.device]
            w, h = phys_size_cm(m, p)
            self.rows[m.device][3].setText(f"{w:.1f} × {h:.1f} cm · {m.w / w:.0f} px/cm")
            rects.append((str(m.index), p.x_cm, p.y_cm, w, h))
        self.preview.set_rects(rects)


class PropertiesPanel(QWidget):
    changed = Signal()
    choose_image = Signal()
    remove_image = Signal()
    copy_to_all = Signal()
    reset_adjust = Signal()
    recent_picked = Signal(str)
    physical_toggled = Signal(bool)
    physical_edit = Signal()
    screen_picked = Signal(int)
    reset_all_adj = Signal()
    lock_off = Signal()

    def __init__(self, store: ImageStore):
        super().__init__()
        self.store = store
        self.cfg: WallCfg | None = None
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)

        self.title = QLabel("—")
        self.title.setObjectName("panelTitle")
        self.title.setWordWrap(True)
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("muted")
        self.subtitle.setWordWrap(True)
        v.addWidget(self.title)
        v.addWidget(self.subtitle)

        # — abas: cabeçalho e abas ficam fixos; só o conteúdo de cada aba rola
        self.stack = QStackedWidget()
        self.tab_btns: list[QPushButton] = []
        tabs = QHBoxLayout()
        tabs.setSpacing(0)
        grp = QButtonGroup(self)
        for i, (txt, obj) in enumerate((("Imagem", "segL"), ("Ajuste", "segM"), ("Atalhos", "segR"))):
            tb = QPushButton(txt)
            tb.setCheckable(True)
            tb.setObjectName(obj)
            tb.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            tb.setMinimumWidth(0)
            grp.addButton(tb)
            tabs.addWidget(tb, 1)
            tb.clicked.connect(lambda _=False, n=i: self.set_tab(n))
            self.tab_btns.append(tb)
        v.addLayout(tabs)
        v.addWidget(self.stack, 1)

        def page() -> QVBoxLayout:
            sc = QScrollArea()
            sc.setObjectName("pageScroll")
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.Shape.NoFrame)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            body = QWidget()
            body.setObjectName("pageBody")
            lay = QVBoxLayout(body)
            lay.setContentsMargins(0, 4, 8, 12)
            lay.setSpacing(10)
            sc.setWidget(body)
            self.stack.addWidget(sc)
            return lay

        # ═══ aba 1: Imagem ═══
        v1 = page()
        v1.addWidget(self._section("Imagem"))
        self.thumb = ThumbView()
        v1.addWidget(self.thumb)
        self.img_name = QLabel("")
        self.img_name.setObjectName("muted")
        self.img_name.setWordWrap(True)
        v1.addWidget(self.img_name)
        row = QVBoxLayout()       # empilhados: lado a lado não cabem na coluna do painel
        row.setSpacing(6)
        b1 = QPushButton("Imagem ou vídeo…")
        with_icon(b1, "\uE91B", "#ffffff")
        b1.setObjectName("accent")
        _fit_bold(b1)
        b1.clicked.connect(self.choose_image)
        b2 = QPushButton("Cor sólida")
        with_icon(b2, "\uE790")
        b2.setToolTip("Remove a imagem e deixa só a cor de fundo")
        b2.clicked.connect(self.remove_image)
        row.addWidget(b1)
        row.addWidget(b2)
        v1.addLayout(row)

        v1.addWidget(self._section("Como encaixar na tela"))
        self.mode = NoWheelCombo()
        for key, label, tip in FIT_MODES:
            self.mode.addItem(label, key)
            self.mode.setItemData(self.mode.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        self.mode.currentIndexChanged.connect(self._on_mode)
        v1.addWidget(self.mode)
        self.mode_tip = QLabel("")
        self.mode_tip.setObjectName("muted")
        self.mode_tip.setWordWrap(True)
        v1.addWidget(self.mode_tip)
        bg_row = QHBoxLayout()
        bg_row.addWidget(QLabel("Cor de fundo"))
        bg_row.addStretch(1)
        self.bg_btn = QPushButton()
        self.bg_btn.setFixedSize(64, 26)
        self.bg_btn.clicked.connect(self._pick_bg)
        bg_row.addWidget(self.bg_btn)
        v1.addLayout(bg_row)

        v1.addWidget(self._section("Recentes"))
        self.recent = QListWidget()
        self.recent.setViewMode(QListWidget.ViewMode.IconMode)
        self.recent.setIconSize(QSize(96, 54))
        self.recent.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.recent.setMovement(QListWidget.Movement.Static)
        self.recent.setSpacing(4)
        self.recent.setFixedHeight(140)
        self.recent.itemClicked.connect(
            lambda it: self.recent_picked.emit(it.data(Qt.ItemDataRole.UserRole)))
        v1.addWidget(self.recent)
        v1.addStretch(1)

        # ═══ aba 2: Ajuste ═══
        v2 = page()
        # tamanho real das telas (só no modo estendido)
        self.phys_box = QWidget()
        self.phys_box.setObjectName("pageBody")
        pv = QVBoxLayout(self.phys_box)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(6)
        pv.addWidget(self._section("Tamanho real das telas"))
        pn = QLabel("Informe o tamanho (polegadas) e a posição real de cada tela: o app calcula como a "
                    "imagem fica de verdade, do mesmo tamanho em todas.")
        pn.setObjectName("muted")
        pn.setWordWrap(True)
        pn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        pv.addWidget(pn)
        self.btn_phys = QPushButton("Usar tamanho real")
        self.btn_phys.setCheckable(True)
        self.btn_phys.setObjectName("lock")
        self.btn_phys.toggled.connect(self.physical_toggled)
        self.btn_phys_edit = QPushButton("Configurar telas…")
        self.btn_phys_edit.clicked.connect(self.physical_edit)
        self.phys_info = QLabel("")
        self.phys_info.setObjectName("muted")
        self.phys_info.setWordWrap(True)
        self.phys_info.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        for b in (self.btn_phys, self.btn_phys_edit):
            b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            b.setMinimumWidth(0)
        pv.addWidget(self.btn_phys)
        pv.addWidget(self.btn_phys_edit)
        pv.addWidget(self.phys_info)
        v2.addWidget(self.phys_box)
        self.phys_box.setVisible(False)

        # ajuste da parte desta tela (só no modo estendido)
        self.adj: SpanAdj | None = None
        self.adj_box = QWidget()
        self.adj_box.setObjectName("pageBody")
        av = QVBoxLayout(self.adj_box)
        av.setContentsMargins(0, 0, 0, 0)
        av.setSpacing(6)
        self.adj_section = self._section("Ajuste só desta tela")
        av.addWidget(self.adj_section)
        self._screen_btns: list = []
        self.screen_row = QHBoxLayout()
        self.screen_row.setSpacing(6)
        av.addLayout(self.screen_row)
        self.adj_tip = QLabel("Move ou amplia apenas o pedaço da imagem que aparece nesta tela, "
                              "sem mexer nas outras. Clique numa tela e use Alt + arrastar / Alt + roda, "
                              "ou ligue \"Travar tela\" na barra de cima.")
        self.adj_tip.setObjectName("muted")
        self.adj_tip.setWordWrap(True)
        av.addWidget(self.adj_tip)
        self.adj_warn = QLabel("")
        self.adj_warn.setObjectName("warnNote")
        self.adj_warn.setWordWrap(True)
        self.adj_warn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.adj_warn.setVisible(False)
        av.addWidget(self.adj_warn)
        self.a_x = SliderRow("Posição horizontal", -200, 200, 0, " %", 1, 0.5)
        self.a_y = SliderRow("Posição vertical", -200, 200, 0, " %", 1, 0.5)
        self.a_scale = SliderRow("Escala", 10, 500, 100, " %")
        for w in (self.a_x, self.a_y, self.a_scale):
            av.addWidget(w)
        b_adj = QPushButton("Restaurar esta tela")
        with_icon(b_adj, "\uE7A7")
        b_adj.clicked.connect(self._reset_adj)
        av.addWidget(b_adj)
        self.b_adj_all = QPushButton("Voltar a uma imagem só")
        self.b_adj_all.setToolTip("Zera o ajuste individual de TODAS as telas: a imagem volta a ser uma só, "
                                  "esticada nas telas")
        self.b_adj_all.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.b_adj_all.setMinimumWidth(0)
        self.b_adj_all.clicked.connect(self.reset_all_adj)
        av.addWidget(self.b_adj_all)
        v2.insertWidget(0, self.adj_box)
        self.adj_box.setVisible(False)

        self.sec_pos = self._section("Posição e escala")
        v2.addWidget(self.sec_pos)
        self.lock_note = QLabel("🔒 Trava ligada: tudo vale só para a tela escolhida (bloco de cima). "
                                "Os controles da imagem toda ficam escondidos até você desligar a trava.")
        self.lock_note.setObjectName("lockNote")
        self.lock_note.setWordWrap(True)
        self.lock_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lock_note.setVisible(False)
        v2.addWidget(self.lock_note)
        self.btn_unlock = QPushButton("Desligar a trava")
        self.btn_unlock.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_unlock.setMinimumWidth(0)
        self.btn_unlock.clicked.connect(self.lock_off)
        self.btn_unlock.setVisible(False)
        v2.addWidget(self.btn_unlock)
        self.s_scale = SliderRow("Escala", 10, 500, 100, " %")
        self.s_x = SliderRow("Posição horizontal", -200, 200, 0, " %", 1, 0.5)
        self.s_y = SliderRow("Posição vertical", -200, 200, 0, " %", 1, 0.5)
        self.s_rot = SliderRow("Rotação", -180, 180, 0, "°", 1, 0.5)
        for w in (self.s_scale, self.s_x, self.s_y, self.s_rot):
            v2.addWidget(w)

        self.sec_persp = self._section("Perspectiva")
        v2.addWidget(self.sec_persp)
        self.s_ph = SliderRow("Horizontal (esq ↔ dir)", -100, 100, 0, "")
        self.s_pv = SliderRow("Vertical (topo ↔ base)", -100, 100, 0, "")
        v2.addWidget(self.s_ph)
        v2.addWidget(self.s_pv)
        fl = QHBoxLayout()
        self.c_fh = QCheckBox("Espelhar ↔")
        self.c_fv = QCheckBox("Espelhar ↕")
        fl.addWidget(self.c_fh)
        fl.addWidget(self.c_fv)
        fl.addStretch(1)
        v2.addLayout(fl)

        row2 = QHBoxLayout()
        b3 = QPushButton("Restaurar")
        self.b_restore = b3
        b3.setToolTip("Volta escala, posição, rotação e perspectiva ao padrão (tecla R)")
        with_icon(b3, "\uE7A7")
        b3.clicked.connect(self.reset_adjust)
        self.b_copy = QPushButton("Copiar p/ todas")
        self.b_copy.setToolTip("Replica os ajustes desta tela em todas as telas")
        with_icon(self.b_copy, "\uE8C8")
        self.b_copy.clicked.connect(self.copy_to_all)
        for b in (b3, self.b_copy):       # podem encolher com o painel em vez de alargá-lo
            b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            b.setMinimumWidth(0)
        row2.addWidget(b3, 1)
        row2.addWidget(self.b_copy, 1)
        v2.addLayout(row2)
        v2.addStretch(1)

        # ═══ aba 3: Atalhos ═══
        v3 = page()
        tips = QLabel("<b>Na área das telas</b><br>"
                      "• Arrastar → mover a imagem<br>"
                      "• Roda do mouse → zoom<br>"
                      "• Ctrl + roda / Ctrl + arrastar → girar<br>"
                      "• Shift + arrastar → perspectiva<br>"
                      "• Setas → ajuste fino (Shift = 10×)<br>"
                      "• R → restaurar · Tab → próxima tela<br>"
                      "• Duplo clique ou arrastar arquivo do Explorer → trocar imagem<br><br>"
                      "<b>Modo estendido</b><br>"
                      "• Alt + arrastar / Alt + roda / Alt + setas → só a tela escolhida<br>"
                      "• L (ou botão Travar tela) → tudo vale só para a tela escolhida, sem Alt<br><br>"
                      "<b>Geral</b><br>"
                      "• Ctrl + Z → desfazer · Ctrl + Enter → aplicar · F5 → detectar telas")
        tips.setObjectName("tips")
        tips.setWordWrap(True)
        tips.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        v3.addWidget(tips)
        v3.addStretch(1)

        self._locked = False
        self._span = False
        self.set_tab(0)

        # conexões
        self.s_scale.valueChanged.connect(lambda x: self._set("scale", x))
        self.s_x.valueChanged.connect(lambda x: self._set("offset_x", x))
        self.s_y.valueChanged.connect(lambda x: self._set("offset_y", x))
        self.s_rot.valueChanged.connect(lambda x: self._set("rotation", x))
        self.s_ph.valueChanged.connect(lambda x: self._set("persp_h", x))
        self.s_pv.valueChanged.connect(lambda x: self._set("persp_v", x))
        self.c_fh.toggled.connect(lambda b: self._set("flip_h", b))
        self.c_fv.toggled.connect(lambda b: self._set("flip_v", b))
        self.a_x.valueChanged.connect(lambda x: self._set_adj("offset_x", x))
        self.a_y.valueChanged.connect(lambda x: self._set_adj("offset_y", x))
        self.a_scale.valueChanged.connect(lambda x: self._set_adj("scale", x))

    def set_screens(self, labels, selected: int):
        """Botões Tela 1 | Tela 2 …: escolhem qual tela se está ajustando (sem precisar clicar no desenho)."""
        if len(self._screen_btns) != len(labels):
            while self.screen_row.count():
                it = self.screen_row.takeAt(0)
                if it.widget() is not None:
                    it.widget().deleteLater()
            self._screen_btns = []
            for i in range(len(labels)):
                b = QPushButton(labels[i])
                b.setCheckable(True)
                b.setObjectName("screenBtn")
                b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                b.setMinimumWidth(0)
                b.clicked.connect(lambda _=False, n=i: self.screen_picked.emit(n))
                self.screen_row.addWidget(b, 1)
                self._screen_btns.append(b)
        for i, b in enumerate(self._screen_btns):
            b.setText(labels[i])
            b.setChecked(i == selected)

    def set_adj_warning(self, texto: str):
        self.adj_warn.setText(texto)
        self.adj_warn.setVisible(bool(texto))

    def set_phys_state(self, on: bool, resumo: str):
        self.btn_phys.blockSignals(True)
        self.btn_phys.setChecked(on)
        self.btn_phys.blockSignals(False)
        self.btn_phys.setText("Tamanho real: LIGADO" if on else "Usar tamanho real")
        self.phys_info.setText(resumo)

    def set_lock(self, on: bool):
        self._locked = bool(on)          # o que o usuario pediu (vale mesmo no modo individual)
        self._apply_lock()

    def _apply_lock(self):
        """Trava individual: esconde os controles da imagem toda (só vale o ajuste da tela) — só no estendido."""
        on = self._locked and self._span
        self.lock_note.setVisible(on)
        self.btn_unlock.setVisible(on)
        for w in (self.sec_pos, self.s_scale, self.s_x, self.s_y, self.s_rot, self.sec_persp,
                  self.s_ph, self.s_pv, self.c_fh, self.c_fv, self.b_restore):
            w.setVisible(not on)          # escondidos (não só cinza): sobra só o ajuste da tela escolhida
        for w in (self.s_scale, self.s_x, self.s_y, self.s_rot, self.s_ph, self.s_pv,
                  self.c_fh, self.c_fv):
            w.setEnabled(not on)
        self.sec_pos.setToolTip("Bloqueado pela trava individual" if on else "")

    def set_tab(self, i: int):
        self.stack.setCurrentIndex(i)
        for n, b in enumerate(self.tab_btns):
            b.setChecked(n == i)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.refresh_thumb()     # a miniatura acompanha a largura do painel

    def _set_adj(self, attr, val):
        if self.adj is not None:
            setattr(self.adj, attr, val)
            self.changed.emit()

    def _reset_adj(self):
        if self.adj is not None:
            self.adj.offset_x, self.adj.offset_y, self.adj.scale = 0.0, 0.0, 100.0
            self.refresh_values()
            self.changed.emit()

    @staticmethod
    def _section(text):
        lab = QLabel(text.upper())
        lab.setObjectName("section")
        lab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        return lab

    def _set(self, attr, val):
        if self.cfg is not None:
            setattr(self.cfg, attr, val)
            self.changed.emit()

    def _on_mode(self, i):
        key = self.mode.itemData(i)
        self.mode_tip.setText(next(t for k, _, t in FIT_MODES if k == key))
        self._set("mode", key)

    def _pick_bg(self):
        if self.cfg is None:
            return
        c = QColorDialog.getColor(QColor(self.cfg.bg), self, "Cor de fundo")
        if c.isValid():
            self.cfg.bg = c.name()
            self._paint_bg_btn()
            self.refresh_thumb()
            self.changed.emit()

    def _paint_bg_btn(self):
        if self.cfg:
            self.bg_btn.setStyleSheet(f"background:{self.cfg.bg}; border:1px solid #636366;"
                                      "border-radius:6px;")

    def set_target(self, title, subtitle, cfg: WallCfg, span: bool, adj: SpanAdj | None = None,
                   adj_title: str = ""):
        self.cfg = cfg
        self.adj = adj
        self.adj_box.setVisible(adj is not None)
        self.phys_box.setVisible(span)
        if adj is not None:
            self.adj_section.setText(adj_title.upper())
        self.title.setText(title)
        self.subtitle.setText(subtitle)
        self.b_copy.setVisible(not span)
        self.sec_pos.setText("POSIÇÃO E ESCALA — IMAGEM TODA" if span else "POSIÇÃO E ESCALA")
        self._span = bool(span)
        self._apply_lock()
        self.refresh_values()

    def refresh_values(self):
        c = self.cfg
        if c is None:
            return
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(max(0, self.mode.findData(c.mode)))
        self.mode.blockSignals(False)
        self.mode_tip.setText(next(t for k, _, t in FIT_MODES if k == c.mode))
        self.s_scale.setValue(c.scale)
        self.s_x.setValue(c.offset_x)
        self.s_y.setValue(c.offset_y)
        self.s_rot.setValue(c.rotation)
        self.s_ph.setValue(c.persp_h)
        self.s_pv.setValue(c.persp_v)
        for cb, val in ((self.c_fh, c.flip_h), (self.c_fv, c.flip_v)):
            cb.blockSignals(True)
            cb.setChecked(val)
            cb.blockSignals(False)
        if self.adj is not None:
            self.a_x.setValue(self.adj.offset_x)
            self.a_y.setValue(self.adj.offset_y)
            self.a_scale.setValue(self.adj.scale)
        self._paint_bg_btn()
        self.refresh_thumb()

    def refresh_thumb(self):
        c = self.cfg
        w, h = max(self.thumb.width(), 120), 150
        pm = QPixmap(w, h)
        pm.fill(QColor(c.bg if c else "#000"))
        if c and c.image:
            img, size = self.store.preview(c.image)
            if img is not None:
                s = img.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
                p = QPainter(pm)
                p.drawImage((w - s.width()) // 2, (h - s.height()) // 2, s)
                p.end()
                tag = "  ·  ▶ animado" if animado.is_animated(c.image) else ""
                self.img_name.setText(f"{Path(c.image).name}  ·  {size[0]}×{size[1]} px{tag}")
            else:
                self.img_name.setText(f"⚠ Imagem não encontrada: {c.image}")
        else:
            self.img_name.setText("Sem imagem — usando cor sólida")
        self.thumb.setPixmap(pm)

    def set_recents(self, paths):
        self.recent.clear()
        for p in paths:
            pm = self.store.thumb(p, 96, 54)
            if pm is None:
                continue
            it = QListWidgetItem(QIcon(pm), "")
            it.setToolTip(p)
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setSizeHint(QSize(104, 62))
            self.recent.addItem(it)


class LayoutCanvas(QWidget):
    """Área que desenha as telas na disposição real e permite editar com o mouse."""

    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(520, 360)
        self._cache: dict[tuple, QPixmap] = {}
        self._drag = None

    # ——— geometria
    def layout_rects(self):
        mons = self.win.monitors
        if not mons:
            return [], QRectF(), 1.0
        minx, miny, bw, bh = virtual_bbox(mons)
        if bw <= 0 or bh <= 0:
            return [], QRectF(), 1.0
        margin = 40
        sc = max(0.01, min((self.width() - 2 * margin) / bw, (self.height() - 2 * margin) / bh))
        ox = (self.width() - bw * sc) / 2
        oy = (self.height() - bh * sc) / 2
        rects = [QRectF(ox + (m.x - minx) * sc, oy + (m.y - miny) * sc, m.w * sc, m.h * sc)
                 for m in mons]
        return rects, QRectF(ox, oy, bw * sc, bh * sc), sc

    def monitor_at(self, pos: QPointF):
        rects, _, _ = self.layout_rects()
        for i, r in enumerate(rects):
            if r.contains(pos):
                return i
        return None

    # ——— renderização com cache
    def _render(self, key, cfg, w, h, k):
        dpr = self.devicePixelRatioF()
        full_key = (key, cfg.key(), int(w), int(h), dpr)
        pm = self._cache.get(full_key)
        if pm is None:
            if len(self._cache) > 48:
                self._cache.clear()
            pm = QPixmap(max(1, math.ceil(w * dpr)), max(1, math.ceil(h * dpr)))
            pm.setDevicePixelRatio(dpr)
            pm.fill(QColor("#000"))
            img, (iw, ih) = self.win.store.preview(cfg.image)
            p = QPainter(pm)
            paint_wallpaper(p, cfg, img, iw, ih, QRectF(0, 0, w, h), k)
            p.end()
            self._cache[full_key] = pm
        return pm

    def _render_phys_part(self, m: "Monitor", cfg, adj, lay, r: QRectF):
        """Tela `m` no modo tamanho real (pré-visualização reduzida, com cache)."""
        plane, parts = lay
        part, tf = parts[m.device]
        dpr = self.devicePixelRatioF()
        full_key = ("phys", m.device, cfg.key(), adj.key(), int(r.width()), int(r.height()),
                    self.win.phys_sig(), m.w, m.h, dpr)
        pm = self._cache.get(full_key)
        if pm is None:
            if len(self._cache) > 48:
                self._cache.clear()
            pm = QPixmap(max(1, math.ceil(r.width() * dpr)), max(1, math.ceil(r.height() * dpr)))
            pm.setDevicePixelRatio(dpr)
            pm.fill(QColor("#000"))
            img, (iw, ih) = self.win.store.preview(cfg.image)
            p = QPainter(pm)
            p.scale(r.width() / m.w, r.height() / m.h)       # pixels da tela → pixels desta miniatura
            p.setTransform(tf, True)
            paint_span_part(p, cfg, adj, img, iw, ih, plane, part, 1.0)
            p.end()
            self._cache[full_key] = pm
        return pm

    def _render_part(self, key, cfg, adj, bbox: QRectF, r: QRectF, k):
        """Pedaço da imagem estendida que cai na tela `r`, já com o ajuste só dessa tela."""
        dpr = self.devicePixelRatioF()
        w, h = r.width(), r.height()
        full_key = (key, "part", cfg.key(), adj.key(), int(bbox.width()), int(bbox.height()),
                    int(w), int(h), int(r.x() - bbox.x()), int(r.y() - bbox.y()), dpr)
        pm = self._cache.get(full_key)
        if pm is None:
            if len(self._cache) > 48:
                self._cache.clear()
            pm = QPixmap(max(1, math.ceil(w * dpr)), max(1, math.ceil(h * dpr)))
            pm.setDevicePixelRatio(dpr)
            pm.fill(QColor("#000"))
            img, (iw, ih) = self.win.store.preview(cfg.image)
            p = QPainter(pm)
            paint_span_part(p, cfg, adj, img, iw, ih,
                            QRectF(bbox.x() - r.x(), bbox.y() - r.y(), bbox.width(), bbox.height()),
                            QRectF(0, 0, w, h), k)
            p.end()
            self._cache[full_key] = pm
        return pm

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#161618"))
        # grade de pontos
        p.setPen(QPen(QColor("#262629"), 1.6))
        for x in range(12, self.width(), 24):
            for y in range(12, self.height(), 24):
                p.drawPoint(x, y)

        win = self.win
        rects, bbox, sc = self.layout_rects()
        if not rects:
            p.setPen(QColor("#98989f"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Nenhuma tela detectada")
            return
        for i, (m, r) in enumerate(zip(win.monitors, rects)):
            inner = r.adjusted(3, 3, -3, -3)
            path = QPainterPath()
            path.addRoundedRect(inner, 7, 7)
            # sombra
            p.save()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 110))
            p.drawRoundedRect(inner.translated(0, 5), 8, 8)
            p.restore()

            p.save()
            p.setClipPath(path)
            if win.span_mode:
                cfg = win.span_cfg
                adj = win.span_adj.get(m.device) or SpanAdj()
                lay = span_layout(win.monitors, win.active_phys()) if win.active_phys() else None
                if lay is not None:
                    p.drawPixmap(r.topLeft(), self._render_phys_part(m, cfg, adj, lay, r))
                else:
                    p.drawPixmap(r.topLeft(), self._render_part(m.device, cfg, adj, bbox, r, sc))
            else:
                cfg = win.cfgs[m.device]
                p.drawPixmap(r.topLeft(), self._render(m.device, cfg, r.width(), r.height(), sc))
            if not cfg.image or win.store.preview(cfg.image)[0] is None:
                p.setPen(QColor(255, 255, 255, 150))
                f = p.font()
                f.setPointSizeF(9.5)
                p.setFont(f)
                msg = ("⚠ Imagem não encontrada" if cfg.image else
                       "Arraste uma imagem aqui\nou dê dois cliques")
                p.drawText(inner, Qt.AlignmentFlag.AlignCenter, msg)
            p.restore()

            selected = i == win.selected
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(ACCENT) if (selected or win.span_mode) else QColor("#48484a"),
                          2.6 if selected else 1.4))
            p.drawRoundedRect(inner, 7, 7)
            self._draw_badges(p, inner, m, selected)
            if win.span_mode and win.span_lock and i == win.selected:
                p.save()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(ACCENT))
                pill = QRectF(inner.right() - 118, inner.y() + 10, 108, 24)
                p.drawRoundedRect(pill, 12, 12)
                p.setPen(QColor("white"))
                f = QFont(self.font())
                f.setBold(True)
                f.setPointSizeF(8.5)
                p.setFont(f)
                p.drawText(pill, Qt.AlignmentFlag.AlignCenter, "🔒 só esta tela")
                p.restore()

        if win.span_mode:
            p.setPen(QPen(QColor(ACCENT), 1.2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(bbox.adjusted(-8, -8, 8, 8), 10, 10)
            p.setPen(QColor(ACCENT))
            f = p.font()
            f.setPointSizeF(9)
            f.setBold(True)
            p.setFont(f)
            p.drawText(QRectF(bbox.x() - 8, bbox.y() - 28, 760, 18),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       ("ESTENDIDO 🔒 TRAVA INDIVIDUAL — tudo vale só para a tela escolhida"
                        if win.span_lock else
                        "ESTENDIDO — arraste = imagem toda · Alt + arrastar = só a tela escolhida")
                       + ("   ·   TAMANHO REAL" if win.active_phys() else ""))

    def _draw_badges(self, p: QPainter, r: QRectF, m: Monitor, selected: bool):
        # número da tela
        badge = QRectF(r.x() + 10, r.y() + 10, 28, 28)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT) if selected else QColor(20, 22, 28, 210))
        p.drawEllipse(badge)
        p.setPen(QColor("white"))
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(10.5)
        p.setFont(f)
        p.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(m.index))
        # legenda
        f.setBold(False)
        f.setPointSizeF(8.5)
        p.setFont(f)
        txt = f"{m.w}×{m.h}" + (f" · {m.hz} Hz" if m.hz else "") + (" · ★ Principal" if m.primary else "")
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(txt) + 16
        if tw < r.width() - 16:
            pill = QRectF(r.x() + 10, r.bottom() - 30, tw, 22)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(15, 17, 21, 200))
            p.drawRoundedRect(pill, 11, 11)
            p.setPen(QColor("#f5f5f7"))
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, txt)

    # ——— mouse / teclado
    def _ref_rect(self):
        rects, bbox, _ = self.layout_rects()
        if self.win.span_mode:
            return bbox
        return rects[self.win.selected] if rects else QRectF(0, 0, 1, 1)

    def _alt(self, mods) -> bool:
        """No estendido, mexe só na tela escolhida (não na imagem toda) quando a trava individual
        está ligada ou com Alt apertado."""
        return self.win.span_mode and (self.win.span_lock
                                       or bool(mods & Qt.KeyboardModifier.AltModifier))

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        i = self.monitor_at(e.position())
        if i is not None and i != self.win.selected:
            self.win.select(i)
        if i is not None:
            c = self.win.active_cfg()
            a = self.win.active_adj()
            self._drag = (e.position(), c.offset_x, c.offset_y, c.persp_h, c.persp_v, c.rotation,
                          a.offset_x if a else 0.0, a.offset_y if a else 0.0)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag is None:
            self.setCursor(Qt.CursorShape.OpenHandCursor if self.monitor_at(e.position()) is not None
                           else Qt.CursorShape.ArrowCursor)
            return
        start, ox, oy, ph, pv, rot, aox, aoy = self._drag
        dx, dy = e.position().x() - start.x(), e.position().y() - start.y()
        c = self.win.active_cfg()
        mods = e.modifiers()
        clamp = lambda v, lo, hi: max(lo, min(hi, v))  # noqa: E731
        if self._alt(mods):
            a = self.win.active_adj()
            r = self.layout_rects()[0][self.win.selected]
            a.offset_x = round(clamp(aox + dx / r.width() * 100, -200, 200), 1)
            a.offset_y = round(clamp(aoy + dy / r.height() * 100, -200, 200), 1)
            self.win.on_cfg_edited(from_canvas=True)
            return
        ref = self._ref_rect()
        if mods & Qt.KeyboardModifier.ShiftModifier:
            c.persp_h = round(clamp(ph + dx / ref.width() * 200, -100, 100))
            c.persp_v = round(clamp(pv - dy / ref.height() * 200, -100, 100))
        elif mods & Qt.KeyboardModifier.ControlModifier:
            c.rotation = round(clamp(rot + dx * 0.5, -180, 180), 1)
        else:
            c.offset_x = round(clamp(ox + dx / ref.width() * 100, -200, 200), 1)
            c.offset_y = round(clamp(oy + dy / ref.height() * 100, -200, 200), 1)
        self.win.on_cfg_edited(from_canvas=True)

    def mouseReleaseEvent(self, e):
        self._drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor if self.monitor_at(e.position()) is not None
                       else Qt.CursorShape.ArrowCursor)

    def mouseDoubleClickEvent(self, e):
        i = self.monitor_at(e.position())
        if i is not None:
            self.win.select(i)
            self.win.choose_image()

    def wheelEvent(self, e):
        i = self.monitor_at(e.position())
        if i is None:
            return
        if i != self.win.selected:
            self.win.select(i)
        steps = (e.angleDelta().y() or e.angleDelta().x()) / 120.0   # Alt pode trocar o eixo da roda
        c = self.win.active_cfg()
        if self._alt(e.modifiers()):
            a = self.win.active_adj()
            a.scale = max(10, min(500, round(a.scale * (1.06 ** steps))))
        elif e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            c.rotation = max(-180, min(180, round(c.rotation + steps * 2, 1)))
        else:
            c.scale = max(10, min(500, round(c.scale * (1.06 ** steps))))
        self.win.on_cfg_edited(from_canvas=True)

    def keyPressEvent(self, e):
        c = self.win.active_cfg()
        step = 5.0 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 0.5
        k = e.key()
        if k == Qt.Key.Key_Tab and self.win.monitors:     # troca de tela (também no estendido)
            self.win.select((self.win.selected + 1) % len(self.win.monitors))
            return
        if self._alt(e.modifiers()):
            a = self.win.active_adj()
            if k == Qt.Key.Key_Left:
                a.offset_x -= step
            elif k == Qt.Key.Key_Right:
                a.offset_x += step
            elif k == Qt.Key.Key_Up:
                a.offset_y -= step
            elif k == Qt.Key.Key_Down:
                a.offset_y += step
            elif k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
                a.scale = min(500, a.scale + (10 if step > 1 else 1))
            elif k == Qt.Key.Key_Minus:
                a.scale = max(10, a.scale - (10 if step > 1 else 1))
            elif k == Qt.Key.Key_R:
                a.offset_x, a.offset_y, a.scale = 0.0, 0.0, 100.0
            else:
                return super().keyPressEvent(e)
            self.win.on_cfg_edited(from_canvas=True)
            return
        if k == Qt.Key.Key_Left:
            c.offset_x -= step
        elif k == Qt.Key.Key_Right:
            c.offset_x += step
        elif k == Qt.Key.Key_Up:
            c.offset_y -= step
        elif k == Qt.Key.Key_Down:
            c.offset_y += step
        elif k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            c.scale = min(500, c.scale + (10 if step > 1 else 1))
        elif k == Qt.Key.Key_Minus:
            c.scale = max(10, c.scale - (10 if step > 1 else 1))
        elif k == Qt.Key.Key_R:
            c.reset_adjust()
        else:
            return super().keyPressEvent(e)
        self.win.on_cfg_edited(from_canvas=True)

    def focusNextPrevChild(self, nxt):  # deixa o Tab trocar de tela
        return False

    # ——— arrastar arquivo do Explorer
    @staticmethod
    def _image_from_mime(md):
        if md.hasUrls():
            for u in md.urls():
                pth = u.toLocalFile()
                if pth.lower().endswith(IMG_EXT):
                    return pth
        return None

    def dragEnterEvent(self, e):
        if self._image_from_mime(e.mimeData()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if self._image_from_mime(e.mimeData()):
            i = self.monitor_at(e.position())
            if i is not None and i != self.win.selected and not self.win.span_mode:
                self.win.select(i)
            e.acceptProposedAction()

    def dropEvent(self, e):
        pth = self._image_from_mime(e.mimeData())
        if not pth:
            return
        i = self.monitor_at(e.position())
        if i is not None:
            self.win.select(i)
        self.win.set_image(pth)
        e.acceptProposedAction()


class IdentifyOverlay(QWidget):
    """Número grande em cada tela, igual ao 'Identificar' do Windows."""

    def __init__(self, m: Monitor):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.m = m
        g: QRect = m.qscreen.geometry()
        self.resize(240, 240)
        self.move(g.x() + 48, g.y() + 48)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(15, 17, 21, 225))
        p.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 22, 22)
        p.setPen(QColor("white"))
        f = QFont(self.font())
        f.setPointSize(84)
        f.setBold(True)
        p.setFont(f)
        p.drawText(self.rect().adjusted(0, -20, 0, -20), Qt.AlignmentFlag.AlignCenter, str(self.m.index))
        f.setPointSize(10)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor("#aab2c5"))
        p.drawText(self.rect().adjusted(10, 160, -10, -10), Qt.AlignmentFlag.AlignHCenter,
                   f"{self.m.w}×{self.m.h}\n{self.m.name}")


# ════════════════════════════════════════════════════════════════════════════
#  Janela principal
# ════════════════════════════════════════════════════════════════════════════
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSAO}")
        self.setWindowIcon(app_icon())      # canto da janela e barra de tarefas
        self.resize(1380, 820)
        self.store = ImageStore()
        self.monitors: list[Monitor] = []
        self.cfgs: dict[str, WallCfg] = {}
        self.span_cfg = WallCfg()
        self.span_lock = False       # estendido: gestos valem só para a tela escolhida
        self.span_physical = False   # estendido: usa o tamanho real (cm) das telas
        self.phys: dict[str, PhysCfg] = {}
        self.live_on = False         # papel de parede animado ligado (volta a rodar ao reabrir)
        self.live_fps = animado.FPS_PADRAO
        self.live_pause_full = True  # pausa sozinho com jogo/app em tela cheia
        self._quitting = False
        self._tray_avisou = False
        self._live_sig = None
        self.span_adj: dict[str, SpanAdj] = {}   # ajuste só de uma tela no modo estendido
        self.span_mode = False
        self.selected = 0
        self.recents: list[str] = []
        self._overlays = []
        self._restoring = False

        self._load_config()
        self._build_ui()
        self.panel.set_lock(self.span_lock)
        self.live = animado.LiveWallpaper()
        self.live.fps = self.live_fps
        self.live.pause_fullscreen = self.live_pause_full
        self.live.state_changed.connect(self._on_live_state)
        self._build_tray()

        self._save_timer = QTimer(self, singleShot=True, interval=700)
        self._save_timer.timeout.connect(self._commit)
        self._redetect_timer = QTimer(self, singleShot=True, interval=600)
        self._redetect_timer.timeout.connect(self.redetect)

        app = QGuiApplication.instance()
        app.screenAdded.connect(self._watch_screens)
        app.screenRemoved.connect(lambda *_: self._redetect_timer.start())
        self._watch_screens()

        self.redetect()
        self.history = [self._snapshot()]
        QTimer.singleShot(900, self._live_autostart)

    # ——— UI
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QFrame()
        bar.setObjectName("toolbar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(14, 10, 14, 10)
        h.setSpacing(6)
        logo = QLabel("Wallpaper Studio")
        logo.setObjectName("logo")
        h.addWidget(logo)
        h.addSpacing(14)

        self.btn_ind = QPushButton("Individual")
        self.btn_span = QPushButton("Estendido")
        grp = QButtonGroup(self)
        seg = QHBoxLayout()
        seg.setSpacing(0)
        for i, b in enumerate((self.btn_ind, self.btn_span)):
            b.setCheckable(True)
            b.setObjectName("segL" if i == 0 else "segR")
            _fit_bold(b)
            grp.addButton(b)
            seg.addWidget(b)
        h.addLayout(seg)
        h.addSpacing(14)
        self.btn_ind.setChecked(not self.span_mode)
        self.btn_span.setChecked(self.span_mode)
        self.btn_ind.setToolTip("Uma imagem diferente em cada tela")
        self.btn_span.setToolTip("Uma imagem só cobrindo todas as telas")
        self.btn_ind.clicked.connect(lambda: self.set_span(False))
        self.btn_span.clicked.connect(lambda: self.set_span(True))

        self.btn_lock = QPushButton("Travar tela")
        self.btn_lock.setCheckable(True)
        self.btn_lock.setObjectName("lock")
        self.btn_lock.setToolTip("Estendido: ligado, arrastar, roda e setas mexem SÓ na tela escolhida "
                                 "(a imagem toda fica parada). Atalho: L")
        self.btn_lock.setChecked(self.span_lock)
        self._lock_icons()
        _fit_bold(self.btn_lock)
        self.btn_lock.setVisible(self.span_mode)
        self.btn_lock.toggled.connect(self.set_lock)
        h.addWidget(self.btn_lock)
        h.addSpacing(14)

        for text, tip, slot, ico in (("Detectar", "Lê de novo monitores e resoluções (F5)", self.redetect, "\uE72C"),
                                     ("Identificar", "Mostra o número em cada tela", self.identify, "\uE7F4"),
                                     ("Desfazer", "Ctrl+Z", self.undo, "\uE7A7")):
            b = QPushButton(text)
            b.setToolTip(tip)
            ok_icon = with_icon(b, ico)
            if ok_icon and text in ("Detectar", "Desfazer"):   # só ícone: o texto fica na dica
                b.setText("")
                b.setProperty("iconOnly", True)
                b.setMinimumWidth(b.sizeHint().width())
            b.clicked.connect(slot)
            h.addWidget(b)
        self.btn_live = QPushButton("Animado")
        self.btn_live.setToolTip("Papel de parede animado (vídeo ou GIF): iniciar, pausar, parar e opções")
        with_icon(self.btn_live, "\uE768")
        ml = QMenu(self.btn_live)
        self.act_live = ml.addAction("Iniciar animação", self._toggle_live)
        self.act_live_pause = ml.addAction("Pausar", self._toggle_live_pause)
        ml.addSeparator()
        self.act_pause_full = ml.addAction("Pausar com jogo em tela cheia")
        self.act_pause_full.setCheckable(True)
        self.act_pause_full.setChecked(self.live_pause_full)
        self.act_pause_full.toggled.connect(self._set_pause_full)
        mf = ml.addMenu("Quadros por segundo")
        self.fps_group = QActionGroup(self)
        for n in animado.FPS_OPCOES:
            a = mf.addAction(f"{n} fps")
            a.setCheckable(True)
            a.setChecked(n == self.live_fps)
            self.fps_group.addAction(a)
            a.triggered.connect(lambda _=False, n=n: self._set_live_fps(n))
        ml.addSeparator()
        self.act_autostart = ml.addAction("Iniciar com o Windows")
        self.act_autostart.setCheckable(True)
        self.act_autostart.setChecked(animado.autostart_get())
        self.act_autostart.toggled.connect(self._set_autostart)
        self.act_live_pause.setEnabled(False)
        self.btn_live.setMenu(ml)
        h.addWidget(self.btn_live)
        h.addStretch(1)
        b = QPushButton("Perfil")
        b.setToolTip("Salvar ou abrir um perfil (ex.: trabalho, jogo)")
        with_icon(b, "\uE74E")
        mp = QMenu(b)
        mp.addAction("Abrir perfil…", self.load_profile)
        mp.addAction("Salvar perfil…", self.save_profile)
        b.setMenu(mp)
        h.addWidget(b)
        self.btn_apply = QPushButton("Aplicar no Windows" if IS_WIN else "Gerar imagem")
        self.btn_apply.setObjectName("accent")
        with_icon(self.btn_apply, "\uE73E", "#ffffff")
        _fit_bold(self.btn_apply)
        self.btn_apply.setToolTip("Ctrl+Enter")
        self.btn_apply.clicked.connect(self.apply)
        h.addWidget(self.btn_apply)
        root.addWidget(bar)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.canvas = LayoutCanvas(self)
        split.addWidget(self.canvas)
        self.panel = PropertiesPanel(self.store)
        self.panel.setMinimumWidth(360)
        self.panel.setMaximumWidth(520)
        split.addWidget(self.panel)
        split.setStretchFactor(0, 1)
        split.setSizes([1000, 400])
        root.addWidget(split, 1)
        self.setCentralWidget(central)

        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status_lbl = QLabel("")
        self.status.addWidget(self.status_lbl)

        self.panel.changed.connect(lambda: self.on_cfg_edited(from_canvas=False))
        self.panel.choose_image.connect(self.choose_image)
        self.panel.remove_image.connect(lambda: self.set_image(""))
        self.panel.copy_to_all.connect(self.copy_to_all)
        self.panel.physical_toggled.connect(self.set_span_physical)
        self.panel.physical_edit.connect(self.edit_physical)
        self.panel.screen_picked.connect(self.select)
        self.panel.reset_all_adj.connect(self.reset_all_adj)
        self.panel.lock_off.connect(lambda: self.set_lock(False))
        self.panel.reset_adjust.connect(self.reset_adjust)
        self.panel.recent_picked.connect(self.set_image)
        self.panel.set_recents(self.recents)

        for seq, slot in (("Ctrl+Z", self.undo), ("Ctrl+O", self.choose_image),
                          ("Ctrl+Return", self.apply), ("F5", self.redetect),
                          ("L", lambda: self.span_mode and self.set_lock(not self.span_lock))):
            a = QAction(self)
            a.setShortcut(QKeySequence(seq))
            a.triggered.connect(slot)
            self.addAction(a)

    def _build_tray(self):
        """Ícone perto do relógio: clique abre/traz a janela; menu com Abrir, Aplicar e Sair."""
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu(self)
        menu.addAction("Abrir Wallpaper Studio", self._show_front)
        menu.addAction("Aplicar no Windows" if IS_WIN else "Gerar imagem", self.apply)
        menu.addAction("Pausar / retomar animação", self._toggle_live_pause)
        menu.addAction("Parar animação", self.stop_live)
        menu.addSeparator()
        menu.addAction("Sair", self._quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda r: self._show_front() if r in (QSystemTrayIcon.ActivationReason.Trigger,
                                                  QSystemTrayIcon.ActivationReason.DoubleClick)
            else None)
        self.tray.show()

    # ——— papel de parede animado
    # ——— tamanho real das telas (estendido)
    def _ensure_phys(self):
        for dev, p in phys_defaults(self.monitors).items():
            atual = self.phys.get(dev)
            if atual is None or atual.diag_in <= 0:      # ausente ou invalido no config: usa o padrao
                self.phys[dev] = p

    def active_phys(self):
        """Dados físicos para desenhar, ou None quando o modo está desligado/incompleto."""
        if not (self.span_mode and self.span_physical and self.monitors):
            return None
        if any(m.device not in self.phys or self.phys[m.device].diag_in <= 0 for m in self.monitors):
            return None
        return self.phys

    def phys_sig(self):
        ph = self.active_phys()
        return None if ph is None else tuple((m.device,) + ph[m.device].key() for m in self.monitors)

    def _phys_summary(self) -> str:
        partes = []
        for m in self.monitors:
            p = self.phys.get(m.device)
            if p and p.diag_in > 0:
                w, _ = phys_size_cm(m, p)
                if w <= 0:
                    continue
                partes.append(f"Tela {m.index}: {p.diag_in:.1f}″ ({m.w / w:.0f} px/cm)")
        return "  ·  ".join(partes)

    def _sync_phys_box(self):
        self.panel.set_phys_state(self.span_physical, self._phys_summary())
        self.panel.set_screens([f"Tela {m.index}" for m in self.monitors], self.selected)
        self._sync_adj_warning()

    def _sync_adj_warning(self):
        """Avisa quando duas telas mostram a mesma parte da imagem (parece uma cópia)."""
        pares = span_overlaps(self.monitors, self.active_phys(), self.span_adj) if (
            self.span_mode and len(self.monitors) > 1) else []
        txt = ""
        if pares:
            a, b = pares[0]
            txt = (f"⚠ A tela {b} está mostrando quase a mesma parte da imagem que a tela {a}, por isso "
                   f"parece uma cópia. Use \"Voltar a uma imagem só\" ou arraste/escale de novo.")
        self.panel.set_adj_warning(txt)

    def reset_all_adj(self):
        self.span_adj.clear()
        self.canvas._cache.clear()
        self.refresh_panel()
        self.on_cfg_edited()
        self.status.showMessage("Ajustes individuais zerados: a imagem voltou a ser uma só nas telas.", 4000)
    def set_span_physical(self, on: bool):
        on = bool(on)
        if on and any(not a.is_default() for a in self.span_adj.values()):
            r = QMessageBox.question(
                self, APP_NAME, "Zerar os ajustes manuais por tela (escala e posição)?\n\n"
                                "Com o tamanho real ligado o app já iguala o tamanho nas telas; manter os "
                                "ajustes manuais antigos pode contar em dobro.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if r == QMessageBox.StandardButton.Yes:
                self.span_adj.clear()
        self.span_physical = on
        self._ensure_phys()
        self.refresh_panel()
        self.canvas._cache.clear()
        self.on_cfg_edited()
        self.status.showMessage("Tamanho real das telas LIGADO." if on else "Tamanho real desligado.", 3500)

    def edit_physical(self):
        self._ensure_phys()
        dlg = PhysicalDialog(self.monitors, self.phys, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.phys.update(dlg.result_phys())
            if self.span_physical:
                self.refresh_panel()
                self.canvas._cache.clear()
                self.on_cfg_edited()
            else:
                self.set_span_physical(True)

    def _live_painter(self, m: Monitor):
        """Função que a janela animada da tela `m` chama a cada quadro (lê o estado atual do editor)."""
        def paint(p, rect, img):
            iw, ih = (img.width(), img.height()) if img is not None else (0, 0)
            if self.span_mode:
                adj = self.span_adj.get(m.device) or SpanAdj()
                lay = span_layout(self.monitors, self.active_phys()) if self.active_phys() else None
                if lay is not None:
                    plane, parts = lay
                    part, tf = parts[m.device]
                    p.setTransform(tf, True)
                    paint_span_part(p, self.span_cfg, adj, img, iw, ih, plane, part, 1.0)
                    return
                minx, miny, bw, bh = virtual_bbox(self.monitors)
                ox, oy = m.x - minx, m.y - miny
                p.translate(-ox, -oy)
                paint_span_part(p, self.span_cfg, adj, img, iw, ih,
                                QRectF(0, 0, bw, bh), QRectF(ox, oy, m.w, m.h), 1.0)
            else:
                paint_wallpaper(p, self.cfgs[m.device], img, iw, ih, rect, 1.0)
        return paint

    def _live_specs(self) -> list:
        specs = []
        if self.span_mode:
            path = self.span_cfg.image
            if animado.is_animated(path):
                specs = [animado.LiveSpec(m.device, m.x, m.y, m.w, m.h, path, self._live_painter(m))
                         for m in self.monitors]
        else:
            for m in self.monitors:
                path = self.cfgs[m.device].image
                if animado.is_animated(path):
                    specs.append(animado.LiveSpec(m.device, m.x, m.y, m.w, m.h, path, self._live_painter(m)))
        return specs

    def _live_signature(self):
        """Muda quando troca modo, arquivo ou disposição das telas (aí a animação reinicia)."""
        paths = (self.span_cfg.image,) if self.span_mode else tuple(
            self.cfgs[m.device].image for m in self.monitors)
        return (self.span_mode, paths, tuple((m.device, m.x, m.y, m.w, m.h) for m in self.monitors))

    def start_live(self, quiet: bool = False) -> bool:
        specs = self._live_specs()
        if not specs:
            if not quiet:
                QMessageBox.information(
                    self, APP_NAME, "Escolha um vídeo (MP4, WebM, MKV…) ou um GIF animado numa tela "
                                    "(ou no modo Estendido) e tente de novo.")
            self.live.stop()
            if self.live_on:               # nada mais para animar: não religa sozinho ao abrir
                self.live_on = False
                self._save_timer.start()
            return False
        self.live.pause_fullscreen = self.live_pause_full
        if not self.live.start(specs, self.live_fps):
            if not quiet:
                QMessageBox.warning(self, APP_NAME, f"Não consegui iniciar a animação:\n{self.live.error}")
            return False
        self._live_sig = self._live_signature()
        if not self.live_on:
            self.live_on = True
            self._save_timer.start()
        return True

    def stop_live(self):
        self.live.stop()
        if self.live_on:
            self.live_on = False
            self._save_timer.start()

    def _toggle_live(self):
        if self.live.running:
            self.stop_live()
        else:
            self.start_live()

    def _toggle_live_pause(self):
        if self.live.running:
            self.live.set_user_paused(not self.live.user_paused)

    def _set_pause_full(self, on: bool):
        self.live_pause_full = bool(on)
        self.live.pause_fullscreen = self.live_pause_full
        self._save_timer.start()

    def _set_live_fps(self, n: int):
        self.live_fps = n
        self.live.set_fps(n)
        self._save_timer.start()

    def _set_autostart(self, on: bool):
        if not getattr(sys, "frozen", False):
            QMessageBox.information(self, APP_NAME, "'Iniciar com o Windows' só funciona no WallpaperStudio.exe.")
        elif not animado.autostart_set(on, sys.executable):
            QMessageBox.warning(self, APP_NAME, "Não consegui gravar a opção de iniciar com o Windows.")
        else:
            self.status.showMessage("Vai iniciar com o Windows (na bandeja)." if on
                                    else "Não inicia mais com o Windows.", 4000)
            return
        self.act_autostart.blockSignals(True)
        self.act_autostart.setChecked(animado.autostart_get())
        self.act_autostart.blockSignals(False)

    def _on_live_state(self, st: str):
        rodando = st != "parado"
        self.act_live.setText("Parar animação" if rodando else "Iniciar animação")
        self.act_live_pause.setEnabled(rodando)
        self.act_live_pause.setText("Retomar" if self.live.user_paused else "Pausar")
        ic = "\uE769" if st == "pausado" else "\uE768"
        with_icon_only = glyph_icon(ic, "#ffffff" if rodando else "#f5f5f7")
        if not with_icon_only.isNull():
            self.btn_live.setIcon(with_icon_only)
        self.btn_live.setStyleSheet(f"background:{ACCENT}; color:white; font-weight:600;" if rodando else "")
        msg = {"rodando": "Animação rodando.",
               "pausado": ("Animação pausada." if self.live.user_paused
                           else "Animação pausada: app em tela cheia detectado (volta sozinha)."),
               "parado": "Animação parada."}[st]
        if hasattr(self, "status"):
            self.status.showMessage(msg, 4000)

    def _live_changed(self):
        """Chamado quando algo muda no editor: troca de arquivo/modo reinicia; o resto só redesenha."""
        live = getattr(self, "live", None)
        if live is None or not live.running:
            return
        if self._live_signature() != self._live_sig:
            self.start_live(quiet=True)
        else:
            live.refresh()

    def _live_after_apply(self):
        if self._live_specs():
            if self.start_live(quiet=True):
                self.status.showMessage("Animação iniciada. Pausar/parar: botão Animado ou ícone da "
                                        "bandeja.", 7000)
        elif self.live.running:
            self.stop_live()

    def _live_autostart(self):
        if self.live_on and not self.live.running:
            if not self.start_live(quiet=True):
                self.live_on = False

    def _quit(self):
        self._quitting = True
        self.close()

    def _show_front(self):
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def _watch_screens(self, *_):
        if not hasattr(self, "_watched"):
            self._watched = set()
        for s in QGuiApplication.screens():
            if id(s) not in self._watched:   # liga cada tela uma vez só
                self._watched.add(id(s))
                s.geometryChanged.connect(lambda *_a: self._redetect_timer.start())
                s.refreshRateChanged.connect(lambda *_a: self._redetect_timer.start())
        if _:
            self._redetect_timer.start()

    # ——— estado
    def active_cfg(self) -> WallCfg:
        if self.span_mode or not self.monitors:
            return self.span_cfg
        return self.cfgs[self.monitors[self.selected].device]

    def active_adj(self) -> "SpanAdj | None":
        """Ajuste só da tela escolhida (só existe no modo estendido)."""
        if not self.span_mode or not self.monitors:
            return None
        return self.span_adj.setdefault(self.monitors[self.selected].device, SpanAdj())

    def redetect(self):
        self.monitors = detect_monitors()
        for m in self.monitors:
            self.cfgs.setdefault(m.device, WallCfg())
        self._ensure_phys()
        self.selected = min(self.selected, max(0, len(self.monitors) - 1))
        self.canvas._cache.clear()
        self.refresh_panel()
        self.canvas.update()
        minx, miny, bw, bh = virtual_bbox(self.monitors)
        parts = [f"{m.index}: {m.w}×{m.h}" + (f"@{m.hz}Hz" if m.hz else "") for m in self.monitors]
        self.status_lbl.setText(f"{len(self.monitors)} tela(s) detectada(s)  ·  área total {bw}×{bh} px"
                                f"  ·  " + "   ".join(parts))
        self._live_changed()

    def select(self, i: int):
        self.selected = i
        self.refresh_panel()
        self.canvas.update()

    def refresh_panel(self):
        if not self.monitors:
            return
        self._sync_phys_box()
        if self.span_mode:
            _, _, bw, bh = virtual_bbox(self.monitors)
            m = self.monitors[self.selected]
            self.panel.set_target("Todas as telas — Estendido",
                                  f"Uma imagem sobre a área total de {bw}×{bh} px "
                                  f"({len(self.monitors)} telas). Clique numa tela para ajustar só ela.",
                                  self.span_cfg, True, self.active_adj(),
                                  f"Ajuste só da tela {m.index} ({m.w}×{m.h})")
        else:
            m = self.monitors[self.selected]
            sub = (f"{m.w}×{m.h} px" + (f" · {m.hz} Hz" if m.hz else "")
                   + f" · Escala {m.scale_pct}%\nPosição ({m.x}, {m.y})"
                   + (" · ★ Tela principal" if m.primary else ""))
            self.panel.set_target(f"Tela {m.index} — {m.name}", sub, self.cfgs[m.device], False)

    def on_cfg_edited(self, from_canvas=False):
        if from_canvas:
            self.panel.refresh_values()
        self.canvas.update()
        self._sync_adj_warning()
        self._live_changed()
        if not self._restoring:
            self._save_timer.start()

    def _lock_icons(self):
        if not with_icon(self.btn_lock, "\uE72E" if self.span_lock else "\uE785"):
            self.btn_lock.setText(("🔒 " if self.span_lock else "🔓 ") + "Travar tela")
        else:
            self.btn_lock.setText("  Travar tela")

    def set_lock(self, on: bool):
        on = bool(on)
        if self.btn_lock.isChecked() != on:
            self.btn_lock.blockSignals(True)
            self.btn_lock.setChecked(on)
            self.btn_lock.blockSignals(False)
        self.span_lock = on
        self.btn_lock.setIcon(glyph_icon("\uE72E" if on else "\uE785",
                                         "#ffffff" if on else "#f5f5f7"))
        self.panel.set_lock(on)
        self.status.showMessage("Trava individual LIGADA: tudo vale só para a tela escolhida."
                                if on else "Trava individual desligada.", 3500)
        self.canvas.update()
        if not self._restoring:
            self._save_timer.start()

    def set_span(self, on: bool):
        self.span_mode = on
        self.btn_lock.setVisible(on)
        if on and not self.span_cfg.image and self.monitors:
            self.span_cfg.image = self.cfgs[self.monitors[self.selected].device].image
        self.btn_span.setChecked(on)
        self.btn_ind.setChecked(not on)
        self.refresh_panel()
        self.on_cfg_edited()

    def set_image(self, path: str):
        if path:
            self.store.forget(path)
            if self.store.preview(path)[0] is None:
                QMessageBox.warning(self, APP_NAME, f"Não consegui abrir a imagem:\n{path}")
                return
            self.recents = [path] + [r for r in self.recents if r != path]
            self.recents = self.recents[:16]
            self.panel.set_recents(self.recents)
        if self.span_mode and os.path.normcase(path) != os.path.normcase(self.span_cfg.image) and any(not a.is_default() for a in self.span_adj.values()):
            self.span_adj.clear()      # ajustes por tela eram da imagem antiga: viram "cópias" na nova
            self.canvas._cache.clear()
            self.refresh_panel()      # o painel guarda o SpanAdj da tela: sem isto edita um objeto orfao
            self.status.showMessage("Imagem nova: os ajustes individuais das telas foram zerados "
                                    "(Ctrl+Z desfaz).", 6000)
        self.active_cfg().image = path
        self.panel.refresh_values()
        self.on_cfg_edited()

    def choose_image(self):
        start = os.path.dirname(self.active_cfg().image) if self.active_cfg().image else str(Path.home() / "Pictures")
        path, _ = QFileDialog.getOpenFileName(
            self, "Escolher imagem, GIF ou vídeo", start,
            "Imagens, GIFs e vídeos (" + " ".join("*" + e for e in IMG_EXT) + ");;Todos os arquivos (*)")
        if path:
            self.set_image(path)

    def copy_to_all(self):
        src = self.active_cfg()
        for m in self.monitors:
            self.cfgs[m.device] = src.copy()
        self.refresh_panel()
        self.on_cfg_edited()
        self.status.showMessage("Configuração copiada para todas as telas.", 3000)

    def reset_adjust(self):
        self.active_cfg().reset_adjust()
        self.panel.refresh_values()
        self.on_cfg_edited()

    # ——— identificar
    def identify(self):
        for o in self._overlays:
            o.close()
        self._overlays = [IdentifyOverlay(m) for m in self.monitors if m.qscreen is not None]
        for o in self._overlays:
            o.show()
        QTimer.singleShot(2500, lambda: [o.close() for o in self._overlays])

    # ——— aplicar
    def apply(self):
        if not self.monitors:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            t0 = time.time()
            img = build_composite(self.monitors, self.cfgs, self.span_mode, self.span_cfg, self.store,
                                  self.span_adj, self.active_phys())
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            out = DATA_DIR / f"wallpaper_{int(time.time())}.png"   # nome novo força o Windows a recarregar
            if not img.save(str(out), "PNG", 90):
                raise OSError(f"não consegui gravar {out}")
            ok = set_windows_wallpaper_span(str(out)) if IS_WIN else True
            if ok:   # só apaga os antigos depois de o novo estar aplicado
                for old in DATA_DIR.glob("wallpaper_*.png"):
                    if old != out:
                        try:
                            old.unlink()
                        except OSError:
                            pass
            self._commit()
        except Exception as e:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, APP_NAME, f"Erro ao aplicar:\n{e}")
            return
        QApplication.restoreOverrideCursor()
        dt = time.time() - t0
        if IS_WIN and ok:
            self.status.showMessage(f"Papel de parede aplicado ({img.width()}×{img.height()} px, "
                                    f"{dt:.1f}s).", 6000)
        elif IS_WIN:
            QMessageBox.warning(self, APP_NAME, "O Windows recusou o papel de parede.")
        else:
            QMessageBox.information(self, APP_NAME, f"Imagem gerada (fora do Windows não aplica):\n{out}")
        self._live_after_apply()

    # ——— persistência
    def _to_dict(self, with_recents=True):
        d = {"version": 1, "span_mode": self.span_mode, "span": asdict(self.span_cfg),
             "monitors": {k: asdict(v) for k, v in self.cfgs.items()}}
        # números sempre como float (50 vs 50.0 mudaria o snapshot e travaria o desfazer)
        d["span_adj"] = {k: asdict(a) for k, a in self.span_adj.items() if not a.is_default()}
        d["span_physical"] = self.span_physical
        d["physical"] = {k: asdict(v) for k, v in self.phys.items()}
        for c in [d["span"], *d["monitors"].values(), *d["span_adj"].values(), *d["physical"].values()]:
            for k, v in c.items():
                if isinstance(v, int) and not isinstance(v, bool):
                    c[k] = float(v)
        if with_recents:
            d["recents"] = self.recents
            d["span_lock"] = self.span_lock
            d["live_on"] = self.live_on
            d["live_fps"] = self.live_fps
            d["live_pause_full"] = self.live_pause_full
        return d

    def _from_dict(self, d: dict, with_recents=True):
        if not isinstance(d, dict):
            raise ValueError("o arquivo não tem o formato esperado")
        mons = d.get("monitors", {})
        self.span_mode = d.get("span_mode", False) is True
        self.span_cfg = WallCfg.from_dict(d.get("span", {}))
        self.cfgs = ({k: WallCfg.from_dict(v) for k, v in mons.items()}
                     if isinstance(mons, dict) else {})
        for m in self.monitors:
            self.cfgs.setdefault(m.device, WallCfg())
        self.span_physical = d.get("span_physical", False) is True
        ph = d.get("physical", {})
        self.phys = ({k: PhysCfg.from_dict(v) for k, v in ph.items() if isinstance(k, str)}
                     if isinstance(ph, dict) else {})
        adj = d.get("span_adj", {})
        self.span_adj = ({k: SpanAdj.from_dict(v) for k, v in adj.items() if isinstance(k, str)}
                         if isinstance(adj, dict) else {})
        if with_recents:
            self.span_lock = d.get("span_lock", False) is True
            self.live_on = d.get("live_on", False) is True
            fps = d.get("live_fps")
            self.live_fps = fps if fps in animado.FPS_OPCOES else animado.FPS_PADRAO
            self.live_pause_full = d.get("live_pause_full", True) is not False
            rec = d.get("recents", [])
            self.recents = [p for p in rec if isinstance(p, str)] if isinstance(rec, list) else []

    def _load_config(self):
        try:
            self._from_dict(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
        except (OSError, ValueError):   # arquivo ausente, ilegível ou fora do formato: começa do zero
            pass

    def _snapshot(self):
        return json.dumps(self._to_dict(with_recents=False), sort_keys=True)

    def _commit(self):
        """Salva no disco e registra um ponto de desfazer."""
        self._save_timer.stop()
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            CONFIG_FILE.write_text(json.dumps(self._to_dict(), indent=2, ensure_ascii=False),
                                   encoding="utf-8")
        except OSError as e:
            print("Não salvei a configuração:", e)
        snap = self._snapshot()
        if not self.history or self.history[-1] != snap:
            self.history.append(snap)
            self.history = self.history[-100:]

    def undo(self):
        self._commit()
        if len(self.history) < 2:
            self.status.showMessage("Nada para desfazer.", 2000)
            return
        self.history.pop()
        self._restoring = True
        self._from_dict(json.loads(self.history[-1]), with_recents=False)
        self.btn_span.setChecked(self.span_mode)
        self.btn_ind.setChecked(not self.span_mode)
        self.btn_lock.setVisible(self.span_mode)
        self.btn_lock.blockSignals(True)
        self.btn_lock.setChecked(self.span_lock)
        self.btn_lock.blockSignals(False)
        self.refresh_panel()
        self.canvas.update()
        self._live_changed()
        self._restoring = False
        self._commit()   # grava o estado desfeito (o snapshot é igual ao último, não duplica o histórico)

    def save_profile(self):
        path, _ = QFileDialog.getSaveFileName(self, "Salvar perfil", str(Path.home() / "wallpaper_perfil.json"),
                                              "Perfil (*.json)")
        if path:
            Path(path).write_text(json.dumps(self._to_dict(False), indent=2, ensure_ascii=False),
                                  encoding="utf-8")
            self.status.showMessage(f"Perfil salvo: {path}", 4000)

    def load_profile(self):
        path, _ = QFileDialog.getOpenFileName(self, "Abrir perfil", str(Path.home()), "Perfil (*.json)")
        if not path:
            return
        try:
            self._from_dict(json.loads(Path(path).read_text(encoding="utf-8")), with_recents=False)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, APP_NAME, f"Perfil inválido:\n{e}")
            return
        self.set_span(self.span_mode)
        self.status.showMessage(f"Perfil carregado: {Path(path).name}", 4000)

    def closeEvent(self, e):
        self._commit()
        tray = getattr(self, "tray", None)
        if not self._quitting and self.live.running and tray is not None:
            e.ignore()            # a animação continua rodando; "Sair" fica no ícone da bandeja
            self.hide()
            if not self._tray_avisou:
                self._tray_avisou = True
                tray.showMessage(APP_NAME, "A animação continua rodando. Clique com o botão direito "
                                           "no ícone para pausar ou sair.",
                                 QSystemTrayIcon.MessageIcon.Information, 5000)
            return
        self.live.stop()
        if tray is not None:
            tray.hide()           # não deixa ícone fantasma na bandeja
        super().closeEvent(e)
        QApplication.quit()


# ════════════════════════════════════════════════════════════════════════════
STYLE = f"""
* {{ font-family: 'SF Pro Text', 'Segoe UI Variable Text', 'Segoe UI', sans-serif; font-size: 10pt; }}
QMainWindow, QWidget {{ background: #1c1c1e; color: #f5f5f7; }}
#toolbar {{ background: #232326; border-bottom: 1px solid #38383a; }}
#logo {{ font-size: 12pt; font-weight: 700; color: #ffffff; }}
QPushButton {{ background: #3a3a3c; border: none; border-radius: 9px;
               padding: 7px 14px; color: #f5f5f7; }}
QPushButton:hover {{ background: #48484a; }}
QPushButton:pressed {{ background: #2c2c2e; }}
QPushButton#accent {{ background: {ACCENT}; color: white; font-weight: 600; }}
QPushButton#accent:hover {{ background: #409cff; }}
QPushButton#accent:pressed {{ background: #0071e3; }}
QPushButton#segL {{ border-top-right-radius: 0; border-bottom-right-radius: 0; }}
QPushButton#segR {{ border-top-left-radius: 0; border-bottom-left-radius: 0; }}
QPushButton#segL:checked, QPushButton#segM:checked, QPushButton#segR:checked {{ background: {ACCENT}; color: white; font-weight: 600; }}
QToolButton#mini {{ background: transparent; border: none; color: #98989f; padding: 0 4px; }}
QToolButton#mini:hover {{ color: white; }}
#panel {{ background: #232326; border-left: 1px solid #38383a; }}
#pageScroll, #pageBody, QWidget#qt_scrollarea_viewport {{ background: #232326; border: none; }}
QPushButton#segM {{ border-radius: 0; }}
#lockNote {{ color: {ACCENT}; background: #0a2a4d; border-radius: 10px; padding: 8px 10px; font-size: 9pt; }}
QSlider::groove:horizontal:disabled {{ background: #38383a; }}
QSlider::sub-page:horizontal:disabled {{ background: #55555a; }}
QSlider::handle:horizontal:disabled {{ background: #6e6e73; }}
QDoubleSpinBox:disabled {{ color: #636366; background: #262629; border-color: #38383a; }}
#rowLabel:disabled {{ color: #636366; }}
QCheckBox:disabled {{ color: #636366; }}
QToolButton#mini:disabled {{ color: #48484a; }}
#toolbar QPushButton {{ padding: 6px 11px; }}
#toolbar QPushButton[iconOnly="true"] {{ padding: 6px 9px; }}
QPushButton#screenBtn:checked {{ background: {ACCENT}; color: white; font-weight: 600; }}
#warnNote {{ color: #ffcc66; background: #3a2e10; border-radius: 10px; padding: 8px 10px; font-size: 9pt; }}
QPushButton#lock:checked {{ background: {ACCENT}; color: white; font-weight: 600; }}
QSlider {{ background: transparent; }}
#panelScroll {{ border: none; border-left: 1px solid #38383a; background: #232326; }}
#panelTitle {{ font-size: 13pt; font-weight: 700; color: white; }}
#muted {{ color: #98989f; font-size: 9pt; }}
#section {{ color: #8e8e93; font-size: 8pt; font-weight: 700; letter-spacing: 1px;
            padding-top: 10px; border-top: 1px solid #38383a; margin-top: 4px; }}
#rowLabel {{ color: #d1d1d6; }}
#thumb {{ background: #161618; border: 1px solid #38383a; border-radius: 12px; }}
#tips {{ color: #98989f; font-size: 8.5pt; background: #2c2c2e; border-radius: 12px; padding: 10px; }}
QLabel, QCheckBox {{ background: transparent; }}
QComboBox {{ background: #2c2c2e; border: 1px solid #48484a; border-radius: 8px;
               padding: 5px 10px; color: #f5f5f7; }}
QDoubleSpinBox {{ background: #2c2c2e; border: 1px solid #48484a; border-radius: 8px;
               padding: 2px 6px; color: #f5f5f7; min-height: 22px; }}
QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0px; height: 0px; border: none; }}
QComboBox QAbstractItemView {{ background: #2c2c2e; border: 1px solid #48484a; border-radius: 8px;
               selection-background-color: {ACCENT}; outline: none; }}
QSlider::groove:horizontal {{ height: 4px; background: #48484a; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 16px; height: 16px; margin: -6px 0;
               border-radius: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid #636366;
               background: #2c2c2e; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QListWidget {{ background: #161618; border: 1px solid #38383a; border-radius: 10px; padding: 4px; }}
QListWidget::item:selected {{ background: #0a3d73; border-radius: 8px; }}
QStatusBar {{ background: #232326; color: #98989f; border-top: 1px solid #38383a; }}
QStatusBar QLabel {{ background: transparent; color: #98989f; padding: 2px 8px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #48484a; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QSplitter::handle {{ background: #38383a; width: 1px; }}
QToolTip {{ background: #2c2c2e; color: #f5f5f7; border: 1px solid #48484a; border-radius: 6px; padding: 4px; }}
QMenu {{ background: #2c2c2e; border: 1px solid #48484a; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT}; color: white; }}
QMenu::separator {{ height: 1px; background: #48484a; margin: 5px 8px; }}
QMessageBox {{ background: #2c2c2e; }}
"""


def main():
    if IS_WIN:
        try:  # ícone próprio na barra de tarefas
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("gian.wallpaperstudio")
        except Exception:  # noqa: BLE001
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)   # a animação vive nas janelas de fundo e na bandeja
    app.setStyleSheet(STYLE)
    w = MainWindow()
    if not ("--bandeja" in sys.argv and w.tray is not None and w.live_on):
        w.show()           # com --bandeja e animação salva, fica só na bandeja
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
