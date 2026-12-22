# -*- coding: utf-8 -*-
"""
Wallpaper animado do Wallpaper Studio (vídeo e GIF)
====================================================
O Windows só aceita imagem estática como papel de parede. O truque (o mesmo do Wallpaper Engine
e do Lively) é criar, para cada monitor, uma janela SEM borda pendurada na janela da área de
trabalho (Progman/WorkerW), ATRÁS dos ícones, e desenhar nela os quadros do vídeo/GIF.

• Fontes de quadros: GIF (QMovie) e vídeo (QMediaPlayer + QVideoSink, sem áudio, em loop).
• Uma fonte por arquivo (várias telas com o mesmo vídeo dividem a mesma decodificação).
• Pausa sozinho quando há jogo/app em tela cheia (SHQueryUserNotificationState + janela cobrindo o monitor).
• Nada é gravado no Windows: se o app fechar, a janela some e volta a imagem estática de sempre.

Este módulo não depende do main.py; o main.py passa, para cada tela, uma função de desenho.
"""
from __future__ import annotations

import ctypes
import os
import sys
import time
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QEventLoop, QObject, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QImageReader, QMovie, QPainter
from PySide6.QtWidgets import QApplication, QWidget

IS_WIN = sys.platform == "win32"

VIDEO_EXT = (".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".wmv")
GIF_EXT = (".gif",)
ANIM_EXT = GIF_EXT + VIDEO_EXT
FPS_OPCOES = (15, 24, 30, 60)
FPS_PADRAO = 30


def is_video(path: str) -> bool:
    return bool(path) and path.lower().endswith(VIDEO_EXT)


def is_animated(path: str) -> bool:
    """Vídeo, ou GIF com mais de um quadro (GIF de um quadro só é tratado como imagem)."""
    if not path or not os.path.isfile(path):
        return False
    if is_video(path):
        return True
    if path.lower().endswith(GIF_EXT):
        try:
            return QImageReader(path).imageCount() != 1
        except Exception:  # noqa: BLE001
            return False
    return False


# ════════════════════════════════════════════════════════════════════════════
#  Fontes de quadros
# ════════════════════════════════════════════════════════════════════════════
class FrameSource(QObject):
    """Entrega o quadro mais recente em `image` e avisa por `changed`."""
    changed = Signal()

    def __init__(self, path: str, fps: int = FPS_PADRAO):
        super().__init__()
        self.path = path
        self.image: QImage | None = None
        self.error = ""
        self._min_dt = 1.0 / max(1, fps)
        self._last = 0.0

    def set_fps(self, fps: int):
        self._min_dt = 1.0 / max(1, fps)

    def _deliver(self, img: QImage) -> None:
        """Limita a taxa: não converte/entrega mais quadros do que o FPS escolhido."""
        now = time.monotonic()
        if self.image is not None and now - self._last < self._min_dt * 0.9:
            return
        self._last = now
        self.image = img
        self.changed.emit()

    def start(self): ...
    def stop(self): ...
    def set_paused(self, on: bool): ...


class GifSource(FrameSource):
    def __init__(self, path: str, fps: int = FPS_PADRAO):
        super().__init__(path, fps)
        self.movie = QMovie(path)
        self.movie.setCacheMode(QMovie.CacheMode.CacheNone)
        self.movie.frameChanged.connect(lambda _n: self._deliver(self.movie.currentImage()))
        self.movie.finished.connect(self.movie.start)          # volta ao início (loop infinito)
        if not self.movie.isValid():
            self.error = "GIF inválido"

    def start(self):
        self.movie.start()

    def stop(self):
        self.movie.stop()

    def set_paused(self, on: bool):
        self.movie.setPaused(on)


class VideoSource(FrameSource):
    def __init__(self, path: str, fps: int = FPS_PADRAO):
        super().__init__(path, fps)
        from PySide6.QtMultimedia import QMediaPlayer, QVideoSink   # só quando há vídeo
        self._QMediaPlayer = QMediaPlayer
        self.player = QMediaPlayer()
        self.sink = QVideoSink()
        self.player.setVideoSink(self.sink)            # sem QAudioOutput = sem som
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self.player.errorOccurred.connect(self._on_error)
        self.player.setSource(QUrl.fromLocalFile(path))

    def _on_frame(self, vf):
        if vf.isValid():
            img = vf.toImage()
            if not img.isNull():
                self._deliver(img)

    def _on_error(self, _err, msg=""):
        self.error = msg or "erro ao abrir o vídeo"
        self.changed.emit()

    def start(self):
        self.player.play()

    def stop(self):
        self.player.stop()

    def set_paused(self, on: bool):
        self.player.pause() if on else self.player.play()


def make_source(path: str, fps: int = FPS_PADRAO) -> FrameSource:
    return VideoSource(path, fps) if is_video(path) else GifSource(path, fps)


def first_frame(path: str, timeout_ms: int = 6000) -> QImage | None:
    """Primeiro quadro (para pré-visualização e para o papel de parede estático de reserva)."""
    if not path or not os.path.isfile(path):
        return None
    if not is_video(path):
        r = QImageReader(path)
        r.setAutoTransform(True)
        img = r.read()
        return None if img.isNull() else img
    src = VideoSource(path, fps=1000)
    loop = QEventLoop()
    src.changed.connect(loop.quit)
    limite = QTimer()
    limite.setSingleShot(True)
    limite.timeout.connect(loop.quit)
    limite.start(timeout_ms)
    src.start()
    loop.exec()
    limite.stop()
    img = src.image.copy() if src.image is not None else None
    src.stop()
    src.deleteLater()
    return img


# ════════════════════════════════════════════════════════════════════════════
#  Windows: janela atrás dos ícones, tela cheia, iniciar com o Windows
# ════════════════════════════════════════════════════════════════════════════
if IS_WIN:
    from ctypes import wintypes
    _u32 = ctypes.windll.user32
    _HWND = ctypes.c_void_p
    _u32.FindWindowW.restype = _HWND
    _u32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    _u32.FindWindowExW.restype = _HWND
    _u32.FindWindowExW.argtypes = [_HWND, _HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    _u32.SendMessageTimeoutW.restype = ctypes.c_void_p
    _u32.SendMessageTimeoutW.argtypes = [_HWND, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p,
                                         wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    _u32.SetParent.restype = _HWND
    _u32.SetParent.argtypes = [_HWND, _HWND]
    _u32.SetWindowPos.restype = wintypes.BOOL
    _u32.SetWindowPos.argtypes = [_HWND, _HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  wintypes.UINT]
    _u32.IsWindow.argtypes = [_HWND]
    _u32.ScreenToClient.argtypes = [_HWND, ctypes.POINTER(wintypes.POINT)]
    _u32.GetForegroundWindow.restype = _HWND
    _u32.GetWindowRect.argtypes = [_HWND, ctypes.POINTER(wintypes.RECT)]
    _u32.GetClassNameW.argtypes = [_HWND, wintypes.LPWSTR, ctypes.c_int]
    _u32.MonitorFromWindow.restype = _HWND
    _u32.MonitorFromWindow.argtypes = [_HWND, wintypes.DWORD]
    _u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    _u32.GetWindowLongPtrW.argtypes = [_HWND, ctypes.c_int]
    _u32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    _u32.SetWindowLongPtrW.argtypes = [_HWND, ctypes.c_int, ctypes.c_ssize_t]
    _u32.GetWindowThreadProcessId.argtypes = [_HWND, ctypes.POINTER(wintypes.DWORD)]

    _ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, _HWND, ctypes.c_void_p)
    _u32.EnumWindows.argtypes = [_ENUMPROC, ctypes.c_void_p]

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    _u32.GetMonitorInfoW.argtypes = [_HWND, ctypes.POINTER(_MONITORINFO)]

GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_POPUP, WS_CHILD = 0x80000000, 0x40000000
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, WS_EX_NOACTIVATE = 0x80, 0x40000, 0x08000000
SWP_NOACTIVATE, SWP_FRAMECHANGED, SWP_SHOWWINDOW = 0x10, 0x20, 0x40
HWND_BOTTOM = 1


def desktop_parent() -> tuple[int, int, str] | None:
    """
    Acha a janela onde pendurar o papel de parede: (pai, "inserir depois de" ou 0, modo).
    • Windows 11 24H2+ : o DefView (ícones) e o WorkerW são filhos do Progman → pendura no Progman,
      logo abaixo do DefView.
    • Windows 10 / 11 antigo: depois da mensagem 0x052C surge um WorkerW irmão do que guarda o
      DefView → pendura nele.
    """
    if not IS_WIN:
        return None
    progman = _u32.FindWindowW("Progman", None)
    if not progman:
        return None
    r = ctypes.c_size_t()
    # 0xD/1 é o que o Windows 11 24H2 exige; sem parâmetros serve para as versões antigas
    _u32.SendMessageTimeoutW(progman, 0x052C, 0xD, 1, 0, 1000, ctypes.byref(r))
    _u32.SendMessageTimeoutW(progman, 0x052C, 0, 0, 0, 1000, ctypes.byref(r))
    defview = _u32.FindWindowExW(progman, None, "SHELLDLL_DefView", None)
    if defview:
        return int(progman), int(defview), "progman"
    achado = []

    def cb(hwnd, _lp):
        if _u32.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None):
            w = _u32.FindWindowExW(None, hwnd, "WorkerW", None)
            if w:
                achado.append(int(w))
        return True

    _u32.EnumWindows(_ENUMPROC(cb), 0)
    if achado:
        return achado[0], 0, "workerw"
    return None


def attach_window(hwnd: int, parent: int, after: int, x: int, y: int, w: int, h: int) -> bool:
    """Pendura `hwnd` no `parent` cobrindo o retângulo (x, y, w, h) em PIXELS FÍSICOS da tela."""
    if not IS_WIN or not hwnd or not parent:
        return False
    pt = wintypes.POINT(int(x), int(y))
    _u32.ScreenToClient(parent, ctypes.byref(pt))            # tela → coordenadas do pai
    st = _u32.GetWindowLongPtrW(hwnd, GWL_STYLE)
    _u32.SetWindowLongPtrW(hwnd, GWL_STYLE, (st & ~WS_POPUP) | WS_CHILD)
    ex = _u32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    _u32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, (ex & ~WS_EX_APPWINDOW) | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
    _u32.SetParent(hwnd, parent)
    return bool(_u32.SetWindowPos(hwnd, after or HWND_BOTTOM, pt.x, pt.y, int(w), int(h),
                                  SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW))


def window_alive(hwnd: int) -> bool:
    return bool(IS_WIN and hwnd and _u32.IsWindow(hwnd))


def _class_name(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    _u32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def fullscreen_busy() -> bool:
    """True se há jogo/app em tela cheia (ou apresentação) no momento."""
    if not IS_WIN:
        return False
    try:
        estado = ctypes.c_int()
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(estado)) == 0 \
                and estado.value in (2, 3, 4):            # BUSY, D3D em tela cheia, apresentação
            return True
        fg = _u32.GetForegroundWindow()
        if not fg or _class_name(fg) in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return False
        pid = wintypes.DWORD()
        _u32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
        if pid.value == os.getpid():
            return False
        rc = wintypes.RECT()
        _u32.GetWindowRect(fg, ctypes.byref(rc))
        mon = _u32.MonitorFromWindow(fg, 2)               # MONITOR_DEFAULTTONEAREST
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if not mon or not _u32.GetMonitorInfoW(mon, ctypes.byref(mi)):
            return False
        m = mi.rcMonitor
        return rc.left <= m.left and rc.top <= m.top and rc.right >= m.right and rc.bottom >= m.bottom
    except Exception:  # noqa: BLE001
        return False


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_cmd(exe: str) -> str:
    return f'"{exe}" --bandeja'


def autostart_get(name: str = "WallpaperStudio") -> bool:
    if not IS_WIN:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            winreg.QueryValueEx(k, name)
            return True
    except OSError:
        return False


def autostart_set(on: bool, exe: str = "", name: str = "WallpaperStudio") -> bool:
    """Liga/desliga 'iniciar com o Windows' (chave Run do usuário atual; reversível)."""
    if not IS_WIN:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, autostart_cmd(exe))
            else:
                try:
                    winreg.DeleteValue(k, name)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


# ════════════════════════════════════════════════════════════════════════════
#  Janela de uma tela e gerenciador
# ════════════════════════════════════════════════════════════════════════════
# função de desenho: (painter em PIXELS FÍSICOS, retângulo físico da janela, quadro ou None)
PaintFn = Callable[[QPainter, QRectF, "QImage | None"], None]


@dataclass
class LiveSpec:
    key: str            # ex.: o device do monitor
    x: int              # posição e tamanho em pixels físicos da área de trabalho virtual
    y: int
    w: int
    h: int
    path: str           # vídeo/GIF desta tela
    paint: PaintFn


class LiveWindow(QWidget):
    def __init__(self, spec: LiveSpec, source: FrameSource):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowDoesNotAcceptFocus
                         | Qt.WindowType.WindowTransparentForInput)
        self.spec = spec
        self.source = source
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setWindowTitle("Wallpaper Studio — animação")
        self.parent_hwnd = 0
        self.after_hwnd = 0

    def paintEvent(self, _e):
        p = QPainter(self)
        dpr = self.devicePixelRatioF() or 1.0
        p.scale(1 / dpr, 1 / dpr)                          # daqui em diante: pixels físicos
        self.spec.paint(p, QRectF(0, 0, self.width() * dpr, self.height() * dpr), self.source.image)

    def reposition(self) -> bool:
        s = self.spec
        return attach_window(int(self.winId()), self.parent_hwnd, self.after_hwnd, s.x, s.y, s.w, s.h)


class LiveWallpaper(QObject):
    """Cria uma janela por tela animada, toca as fontes e cuida de pausar/retomar."""
    state_changed = Signal(str)        # "parado" | "rodando" | "pausado"

    def __init__(self):
        super().__init__()
        self._windows: list[LiveWindow] = []
        self._sources: dict[str, FrameSource] = {}
        self._dirty: set[str] = set()
        self.fps = FPS_PADRAO
        self.pause_fullscreen = True
        self.user_paused = False
        self.auto_paused = False
        self.error = ""
        self._parent: tuple[int, int, str] | None = None
        self._render = QTimer(self)
        self._render.timeout.connect(self._tick)
        self._watch = QTimer(self)
        self._watch.setInterval(1500)
        self._watch.timeout.connect(self._check)

    # — estado
    @property
    def running(self) -> bool:
        return bool(self._windows)

    @property
    def paused(self) -> bool:
        return self.user_paused or self.auto_paused

    def state(self) -> str:
        return "parado" if not self.running else ("pausado" if self.paused else "rodando")

    # — ciclo de vida
    def start(self, specs: list[LiveSpec], fps: int | None = None) -> bool:
        self.stop()
        self.error = ""
        if fps:
            self.fps = fps
        specs = [s for s in specs if s.path and os.path.isfile(s.path)]
        if not specs:
            self.error = "nenhum vídeo/GIF para animar"
            self.state_changed.emit(self.state())
            return False
        if IS_WIN:
            self._parent = desktop_parent()
            if self._parent is None:
                self.error = "não achei a janela da área de trabalho (Progman/WorkerW)"
                self.state_changed.emit(self.state())
                return False
        for s in specs:
            src = self._sources.get(s.path)
            if src is None:
                src = make_source(s.path, self.fps)
                src.changed.connect(lambda p=s.path: self._dirty.add(p))
                self._sources[s.path] = src
            w = LiveWindow(s, src)
            if self._parent:
                w.parent_hwnd, w.after_hwnd = self._parent[0], self._parent[1]
            if not IS_WIN:
                w.resize(s.w, s.h)
            w.create()                                      # cria o HWND sem mostrar (não pisca)
            if IS_WIN:
                w.reposition()
            w.show()
            if IS_WIN:
                w.reposition()                              # o Qt pode ter mexido na geometria
                QTimer.singleShot(250, w.reposition)
                QTimer.singleShot(1200, w.reposition)
            self._windows.append(w)
        for src in self._sources.values():
            src.set_fps(self.fps)
            src.start()
        self.auto_paused = False
        self._apply_pause()
        self._render.start(max(8, int(1000 / self.fps)))
        self._watch.start()
        self.state_changed.emit(self.state())
        return True

    def stop(self):
        self._render.stop()
        self._watch.stop()
        for w in self._windows:
            w.hide()
            w.deleteLater()
        self._windows = []
        for src in self._sources.values():
            src.stop()
            src.deleteLater()
        self._sources = {}
        self._dirty.clear()
        self.user_paused = self.auto_paused = False
        self.state_changed.emit("parado")

    # — pausa
    def _apply_pause(self):
        for src in self._sources.values():
            src.set_paused(self.paused)

    def set_user_paused(self, on: bool):
        if self.running and on != self.user_paused:
            self.user_paused = on
            self._apply_pause()
            self.state_changed.emit(self.state())

    def set_fps(self, fps: int):
        self.fps = fps
        for src in self._sources.values():
            src.set_fps(fps)
        if self._render.isActive():
            self._render.start(max(8, int(1000 / fps)))

    # — laço
    def _tick(self):
        if not self._dirty or self.paused:
            return
        sujos, self._dirty = self._dirty, set()
        for w in self._windows:
            if w.spec.path in sujos:
                w.update()

    def refresh(self):
        """Redesenha agora (o usuário mexeu em escala/posição no editor)."""
        for w in self._windows:
            w.update()

    def _check(self):
        if IS_WIN and self._parent and not window_alive(self._parent[0]):
            self._parent = desktop_parent()                 # o Explorer reiniciou
            if self._parent:
                for w in self._windows:
                    w.parent_hwnd, w.after_hwnd = self._parent[0], self._parent[1]
                    w.reposition()
        novo = self.pause_fullscreen and fullscreen_busy()
        if novo != self.auto_paused:
            self.auto_paused = novo
            self._apply_pause()
            self.state_changed.emit(self.state())

    def reattach(self):
        if IS_WIN:
            for w in self._windows:
                w.reposition()
