# -*- coding: utf-8 -*-
"""
Testes de LOGICA do Wallpaper Studio (main.py).

- Nao abre janela, nao simula mouse/teclado, nao aplica papel de parede, nao encerra processos.
- PySide6 NAO esta instalado no Python usado. Por isso main.py e importado com STUBS minimos de
  PySide6: QTransform/QRectF/QPointF/QImage/QColor/QBrush tem comportamento proprio (matematica de
  transformacao igual a do Qt); QPainter apenas GRAVA as operacoes (nao desenha pixels).
  => verifica geometria, logica e persistencia. NAO verifica pixels reais, leitura real de PNG/JPG
  nem widgets (ver linhas NAO-TESTADO no fim).
- APPDATA aponta para uma pasta temporaria: nada e gravado em %APPDATA%\\WallpaperStudio real.
Saida: uma linha por teste ("OK ..." ou "FALHA ...") e "RESULTADO: ..." no fim.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import types
from dataclasses import asdict
from pathlib import Path

PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
TMP = Path(tempfile.mkdtemp(prefix="wallstudio_teste_"))
os.environ["APPDATA"] = str(TMP / "appdata")          # isolamento: DATA_DIR vai para a pasta temporaria
sys.dont_write_bytecode = True
sys.path.insert(0, str(PROJ))

# ════════════════════════════════════════════════════════════════════════════
#  STUBS de PySide6 (so para importar main.py sem Qt instalado)
# ════════════════════════════════════════════════════════════════════════════
class _Meta(type):
    def __getattr__(cls, n):
        if n.startswith("__"):
            raise AttributeError(n)
        return _Dummy()


class _Dummy(metaclass=_Meta):
    """Faz-tudo: qualquer atributo/chamada devolve outro _Dummy (widgets, enums, Signal...)."""
    def __init__(self, *a, **k):
        pass

    def __call__(self, *a, **k):
        return _Dummy()

    def __getattr__(self, n):
        if n.startswith("__"):
            raise AttributeError(n)
        return _Dummy()

    def __iter__(self):
        return iter(())


class QPointF:
    def __init__(self, x=0.0, y=0.0):
        self._x, self._y = float(x), float(y)

    def x(self):
        return self._x

    def y(self):
        return self._y


class QRectF:
    def __init__(self, x=0.0, y=0.0, w=0.0, h=0.0):
        self._x, self._y, self._w, self._h = float(x), float(y), float(w), float(h)

    def x(self):
        return self._x

    def y(self):
        return self._y

    def width(self):
        return self._w

    def height(self):
        return self._h

    def center(self):
        return QPointF(self._x + self._w / 2, self._y + self._h / 2)

    def adjusted(self, dx1, dy1, dx2, dy2):
        return QRectF(self._x + dx1, self._y + dy1, self._w + dx2 - dx1, self._h + dy2 - dy1)

    def intersected(self, o):
        x0, y0 = max(self._x, o._x), max(self._y, o._y)
        x1, y1 = min(self._x + self._w, o._x + o._w), min(self._y + self._h, o._y + o._h)
        return QRectF(x0, y0, max(0.0, x1 - x0), max(0.0, y1 - y0))

    def isEmpty(self):
        return self._w <= 0 or self._h <= 0

    def __repr__(self):
        return f"R({self._x},{self._y},{self._w},{self._h})"


class Qt(metaclass=_Meta):
    class AspectRatioMode:
        KeepAspectRatio = "KAR"
        KeepAspectRatioByExpanding = "KARE"

    class TransformationMode:
        SmoothTransformation = "SMOOTH"

    class ClipOperation:
        IntersectClip = "INT"


class QTransform:
    """Mesma convencao do Qt: vetor linha, p' = p * M; 'a * b' aplica a antes de b."""
    def __init__(self, *a):
        if len(a) == 0:
            m = (1, 0, 0, 0, 1, 0, 0, 0, 1)
        elif len(a) == 6:                       # (m11, m12, m21, m22, dx, dy)
            m11, m12, m21, m22, dx, dy = a
            m = (m11, m12, 0, m21, m22, 0, dx, dy, 1)
        elif len(a) == 9:                       # (m11, m12, m13, m21, m22, m23, m31, m32, m33)
            m = a
        else:
            raise TypeError(f"QTransform com {len(a)} argumentos")
        self.m = tuple(float(v) for v in m)

    @classmethod
    def fromScale(cls, sx, sy):
        return cls(sx, 0, 0, 0, sy, 0, 0, 0, 1)

    @classmethod
    def fromTranslate(cls, dx, dy):
        return cls(1, 0, 0, 0, 1, 0, dx, dy, 1)

    def __mul__(self, o):
        A, B = self.m, o.m
        R = [sum(A[i * 3 + k] * B[k * 3 + j] for k in range(3)) for i in range(3) for j in range(3)]
        return QTransform(*R)

    def map(self, x, y):
        m = self.m
        w = m[2] * x + m[5] * y + m[8]
        return ((m[0] * x + m[3] * y + m[6]) / w, (m[1] * x + m[4] * y + m[7]) / w)


class QColor:
    """Stub: isValid() aceita #rgb, #rrggbb, #aarrggbb e alguns nomes comuns (como o Qt)."""
    _NOMES = {"black", "white", "red", "green", "blue", "yellow", "gray", "grey", "transparent"}

    def __init__(self, v=None, *a):
        self.v = v

    def isValid(self):
        v = self.v
        if not isinstance(v, str):
            return False
        if re.fullmatch(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})", v):
            return True
        return v.lower() in self._NOMES


class QBrush:
    def __init__(self, textura=None):
        self.textura = textura
        self.t = QTransform()

    def setTransform(self, t):
        self.t = t


class QImage:
    class Format:
        Format_RGB32 = "RGB32"
        Format_ARGB32_Premultiplied = "ARGBP"

    def __init__(self, w=0, h=0, fmt=None):
        self._w, self._h = int(w), int(h)
        self._null = self._w <= 0 or self._h <= 0
        self.fill_color = None

    def isNull(self):
        return self._null

    def width(self):
        return self._w

    def height(self):
        return self._h

    def fill(self, c):
        self.fill_color = c.v if isinstance(c, QColor) else c

    def scaled(self, w, h, mode=None, tmode=None):
        if self._null:
            return QImage()
        sx, sy = w / self._w, h / self._h
        if mode == Qt.AspectRatioMode.KeepAspectRatio:
            f = min(sx, sy)
        elif mode == Qt.AspectRatioMode.KeepAspectRatioByExpanding:
            f = max(sx, sy)
        else:
            return QImage(w, h)
        return QImage(max(1, round(self._w * f)), max(1, round(self._h * f)))

    def copy(self, x=0, y=0, w=0, h=0):
        return QImage() if self._null else QImage(w, h)

    def convertToFormat(self, *a):
        return self

    def transformed(self, t):
        return QImage(self._w, self._h)

    def save(self, path, fmt=None, q=None):
        Path(path).write_text(f"STUBPNG {self._w} {self._h}", encoding="ascii")
        return True


class QImageReader:
    """Le so o cabecalho falso 'STUBIMG w h'. Qualquer outro conteudo = imagem corrompida."""
    def __init__(self, path):
        self.path = path

    def setAutoTransform(self, b):
        pass

    def read(self):
        try:
            dados = Path(self.path).read_bytes()
        except OSError:
            return QImage()
        if not dados.startswith(b"STUBIMG "):
            return QImage()
        try:
            _, w, h = dados.split(b"\n", 1)[0].split()
            return QImage(int(w), int(h))
        except ValueError:
            return QImage()


class QPainter:
    """Nao desenha: so grava operacoes (rect, pincel/imagem, transformacao atual)."""
    class RenderHint:
        SmoothPixmapTransform = "SPT"
        Antialiasing = "AA"

    LOG = []

    def __init__(self, *a):
        self.ops = []
        self.t = QTransform()
        self._pilha = []
        self._clip = None
        QPainter.LOG.append(self)

    def save(self):
        self._pilha.append((self.t, self._clip))

    def restore(self):
        if self._pilha:
            self.t, self._clip = self._pilha.pop()

    def hasClipping(self):
        return self._clip is not None

    def setClipRect(self, r, *a):
        self._clip = r

    def setRenderHint(self, *a, **k):
        pass

    def setTransform(self, t, combine=False):
        self.t = (t * self.t) if combine else t

    def fillRect(self, r, pincel):
        self.ops.append(("fillRect", r, pincel, self.t))

    def drawImage(self, x, y, img):
        self.ops.append(("drawImage", x, y, img, self.t))

    def end(self):
        pass


def _fallback(nome):
    if nome.startswith("__"):
        raise AttributeError(nome)
    return _Dummy


def _mk(nome, **attrs):
    m = types.ModuleType(nome)
    m.__dict__.update(attrs)
    m.__getattr__ = _fallback
    sys.modules[nome] = m
    return m


_mk("PySide6")
_mk("PySide6.QtCore", QPointF=QPointF, QRectF=QRectF, QRect=QRectF, Qt=Qt)
_mk("PySide6.QtGui", QColor=QColor, QImage=QImage, QImageReader=QImageReader,
    QTransform=QTransform, QBrush=QBrush, QPainter=QPainter)
_mk("PySide6.QtWidgets")

import main as M  # noqa: E402  (importa com os stubs acima; nenhuma janela e criada)

# ════════════════════════════════════════════════════════════════════════════
#  Utilitarios
# ════════════════════════════════════════════════════════════════════════════
RESULTADOS = []


def chk(cond, desc, detalhe=""):
    ok = bool(cond)
    RESULTADOS.append(ok)
    print(("OK " if ok else "FALHA ") + desc + ("" if ok else f" :: {detalhe}"), flush=True)


def roda(nome, fn):
    print(f">>> {nome}", flush=True)
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        chk(False, f"{nome}: excecao nao tratada {type(e).__name__}: {e}")


def perto(a, b, tol=1e-4):
    return abs(a - b) <= tol


def pt_perto(p, q, tol=1e-4):
    return perto(p[0], q[0], tol) and perto(p[1], q[1], tol)


def pts_perto(lista, esperada, tol=1e-4):
    return len(lista) == len(esperada) and all(pt_perto(p, q, tol) for p, q in zip(lista, esperada))


def rect_t(r):
    return (r.x(), r.y(), r.width(), r.height())


def mon(dev, x, y, w, h, idx=0):
    return M.Monitor(idx, dev, dev, x, y, w, h)


D1, D2, D3, D4 = r"\\.\DISPLAY1", r"\\.\DISPLAY2", r"\\.\DISPLAY3", r"\\.\DISPLAY4"


class Qualquer:
    """Substitui widgets/QStatusBar/QTimer etc.: qualquer atributo ou chamada nao faz nada."""
    def __getattr__(self, n):
        if n.startswith("__"):
            raise AttributeError(n)
        return Qualquer()

    def __call__(self, *a, **k):
        return Qualquer()

    def __iter__(self):
        return iter(())


class JanelaFalsa(Qualquer):
    """Recebe os METODOS reais de MainWindow (sem __init__ e sem widgets)."""
    span_lock = False   # 1.3.0: atributos reais lidos por _to_dict (evita Qualquer no JSON)
    span_mode = False
    live_on = False          # 1.4.0: lidos por _to_dict (animado)
    live_fps = 30
    live_pause_full = True
    span_physical = False   # 1.5.0: tamanho real das telas (lido por _to_dict)


for _n, _f in list(vars(M.MainWindow).items()):
    if isinstance(_f, types.FunctionType) and not _n.startswith("__"):
        setattr(JanelaFalsa, _n, _f)


def nova_janela(mons=None, cfgs=None, **kw):
    w = JanelaFalsa()
    w.monitors = list(mons or [])
    w.cfgs = dict(cfgs or {})
    w.span_mode = False
    w.span_cfg = M.WallCfg()
    w.selected = 0
    w.recents = []
    w.history = []
    w.store = M.ImageStore()
    w._restoring = False
    w.phys = {}
    w.span_adj = {}      # 1.6.0: _sync_adj_warning le o ajuste por tela
    w._overlays = []
    w.__dict__.update(kw)
    return w


def img_arquivo(nome, w, h):
    p = TMP / nome
    p.write_bytes(f"STUBIMG {w} {h}\n".encode("ascii"))
    return str(p)


def pinta(cfg, img, ow, oh, W, H, k=1.0, x=0, y=0):
    p = M.QPainter()
    M.paint_wallpaper(p, cfg, img, ow, oh, M.QRectF(x, y, W, H), k)
    return p


def cantos_imagem(p, iw, ih):
    """Onde os 4 cantos da imagem (0,0)(iw,0)(iw,ih)(0,ih) caem na tela (coordenadas do dispositivo)."""
    ops = [op for op in p.ops if op[0] == "drawImage"]
    if not ops:
        return None
    t = ops[0][4]
    return [t.map(*c) for c in [(0, 0), (iw, 0), (iw, ih), (0, ih)]]


# ════════════════════════════════════════════════════════════════════════════
#  1) WallCfg
# ════════════════════════════════════════════════════════════════════════════
def t_wallcfg():
    c = M.WallCfg(image="a.png", scale=50)
    d = c.copy()
    d.scale = 10
    chk(c.scale == 50 and d.scale == 10, "WallCfg.copy e independente do original")
    chk(M.WallCfg().key() == M.WallCfg().key(), "key() igual para configs iguais")
    chk(M.WallCfg().key() != M.WallCfg(scale=99).key(), "key() muda quando um campo muda")
    chk(json.loads(c.key())["image"] == "a.png", "key() e JSON com os campos")
    r = M.WallCfg(image="x.png", mode="tile", scale=300, offset_x=5, offset_y=-5, rotation=30,
                  persp_h=20, persp_v=-10, flip_h=True, flip_v=True, bg="#ffffff")
    r.reset_adjust()
    chk((r.scale, r.offset_x, r.offset_y, r.rotation, r.persp_h, r.persp_v, r.flip_h, r.flip_v)
        == (100.0, 0, 0, 0, 0, 0, False, False), "reset_adjust zera os ajustes")
    chk(r.image == "x.png" and r.mode == "tile" and r.bg == "#ffffff",
        "reset_adjust nao mexe em imagem, modo e cor")
    chk(M.WallCfg.from_dict(None) == M.WallCfg(), "from_dict(None) = padrao")
    chk(M.WallCfg.from_dict({}) == M.WallCfg(), "from_dict({}) = padrao")
    f = M.WallCfg.from_dict({"chave_estranha": 1, "scale": 70})
    chk(f.scale == 70 and not hasattr(f, "chave_estranha"), "from_dict ignora chave desconhecida e le o resto")
    chk(M.WallCfg.from_dict({"scale": 50}).mode == "fill", "from_dict: campos ausentes ganham o padrao")
    rt = M.WallCfg.from_dict(json.loads(json.dumps(asdict(r))))
    chk(rt == r, "round-trip JSON preserva todos os campos")
    try:
        ok_tipo = isinstance(M.WallCfg.from_dict({"scale": "abc"}).scale, (int, float))
    except Exception as e:  # noqa: BLE001
        ok_tipo = False
    chk(ok_tipo, "from_dict com tipo errado (scale='abc') deveria ser corrigido/ignorado",
        "aceita string sem validar; quebra depois em paint_wallpaper (max(cfg.scale,1))")


# ════════════════════════════════════════════════════════════════════════════
#  2) virtual_bbox e _device_order
# ════════════════════════════════════════════════════════════════════════════
def t_bbox():
    chk(M.virtual_bbox([]) == (0, 0, 1920, 1080), "virtual_bbox([]) = 1920x1080 padrao")
    a = mon(D1, -1920, 0, 1920, 1080)
    b = mon(D2, 0, 0, 2560, 1440)
    chk(M.virtual_bbox([a, b]) == (-1920, 0, 4480, 1440), "lado a lado com X negativo",
        M.virtual_bbox([a, b]))
    c = mon(D3, -500, -1080, 1920, 1080)
    chk(M.virtual_bbox([a, b, c]) == (-1920, -1080, 4480, 2520), "3 telas com coordenadas negativas em X e Y",
        M.virtual_bbox([a, b, c]))
    d = mon(D4, 0, 1440, 1920, 1080)
    chk(M.virtual_bbox([b, d]) == (0, 0, 2560, 2520), "empilhadas (uma embaixo da outra)",
        M.virtual_bbox([b, d]))
    chk(M.virtual_bbox([a]) == (-1920, 0, 1920, 1080), "uma tela so")
    chk(M._device_order(D10 := r"\\.\DISPLAY10") == 10 and M._device_order(r"\\.\DISPLAY2") == 2,
        "_device_order le o numero (DISPLAY10 > DISPLAY2)")
    chk(sorted([D10, r"\\.\DISPLAY2"], key=M._device_order)[0] == r"\\.\DISPLAY2", "ordenacao por numero")
    chk(M._device_order("sem_numero") == 999, "_device_order sem digitos = 999")


# ════════════════════════════════════════════════════════════════════════════
#  3) square_to_quad e keystone_quad
# ════════════════════════════════════════════════════════════════════════════
def t_quad():
    cantos = [(0, 0), (1, 0), (1, 1), (0, 1)]
    T = M.square_to_quad(cantos)
    chk(pts_perto([T.map(*c) for c in cantos], cantos), "square_to_quad: identidade mantem os 4 cantos")
    trap = [(10, 20), (110, 30), (90, 120), (5, 100)]
    T = M.square_to_quad(trap)
    chk(pts_perto([T.map(*c) for c in cantos], trap), "homografia (trapezio): 4 cantos caem nos cantos do quad")
    para = [(0, 0), (100, 0), (150, 50), (50, 50)]
    T = M.square_to_quad(para)
    chk(pts_perto([T.map(*c) for c in cantos], para), "paralelogramo: 4 cantos mapeados")
    chk(pt_perto(T.map(0.5, 0.5), (75, 25)), "paralelogramo: centro vai para o centro", T.map(0.5, 0.5))
    try:
        T = M.square_to_quad([(5, 5)] * 4)
        chk(pt_perto(T.map(0.3, 0.3), (5, 5)), "quad degenerado (pontos iguais) nao quebra")
    except Exception as e:  # noqa: BLE001
        chk(False, "quad degenerado (pontos iguais) nao quebra", repr(e))
    try:
        M.square_to_quad([(0, 0), (1, 0), (2, 0), (3, 0)])
        chk(True, "quad degenerado (colinear) nao lanca excecao")
    except Exception as e:  # noqa: BLE001
        chk(False, "quad degenerado (colinear) nao lanca excecao", repr(e))

    R = M.QRectF(0, 0, 1000, 1000)
    chk(pts_perto(M.keystone_quad(R, 0, 0, 0), [(0, 0), (1000, 0), (1000, 1000), (0, 1000)]),
        "keystone ph=pv=0 e rot=0 devolve o retangulo")
    chk(pts_perto(M.keystone_quad(R, 0, 0, 90), [(1000, 0), (1000, 1000), (0, 1000), (0, 0)]),
        "keystone rotacao 90 graus (quadrado)", M.keystone_quad(R, 0, 0, 90))
    chk(pts_perto(M.keystone_quad(R, 0, 0, 180), [(1000, 1000), (0, 1000), (0, 0), (1000, 0)]),
        "keystone rotacao 180 graus (quadrado)", M.keystone_quad(R, 0, 0, 180))
    q = M.keystone_quad(R, 50, 0, 0)
    chk(pt_perto(q[0], (0, 0)) and pt_perto(q[3], (0, 1000)) and pt_perto(q[1], (1000, 150)) and pt_perto(q[2], (1000, 850)),
        "perspectiva H +50: lado direito encolhe, esquerdo fica", q)
    qm = M.keystone_quad(R, -50, 0, 0)
    chk(pt_perto(qm[1], (1000, 0)) and pt_perto(qm[0], (0, 150)) and pt_perto(qm[3], (0, 850)),
        "simetria: perspectiva H -50 encolhe o lado esquerdo", qm)
    qv = M.keystone_quad(R, 0, 50, 0)
    chk(pt_perto(qv[0], (150, 0)) and pt_perto(qv[1], (850, 0)),
        "perspectiva V +50: topo encolhe (lados de cima)", qv)
    qi = M.keystone_quad(R, 200, 0, 0)
    chk(qi[1][1] <= qi[2][1], "perspectiva fora de -100..100 (perfil editado a mao) gera quad invertido",
        f"TR.y={qi[1][1]} > BR.y={qi[2][1]}; falta clamp de persp_h/persp_v ao carregar")


# ════════════════════════════════════════════════════════════════════════════
#  4) paint_wallpaper (geometria, via painter gravador)
# ════════════════════════════════════════════════════════════════════════════
def t_paint():
    IMG = M.QImage(3840, 2160)
    cfg = M.WallCfg(mode="fill")
    p = pinta(cfg, IMG, 3840, 2160, 1920, 1080)
    chk(pts_perto(cantos_imagem(p, 3840, 2160), [(0, 0), (1920, 0), (1920, 1080), (0, 1080)]),
        "fill 16:9 em tela 16:9: imagem ocupa a tela")
    p = pinta(M.WallCfg(mode="fill"), M.QImage(2000, 1000), 2000, 1000, 1000, 1000)
    chk(pts_perto(cantos_imagem(p, 2000, 1000), [(-500, 0), (1500, 0), (1500, 1000), (-500, 1000)]),
        "fill: imagem larga corta as sobras nas laterais (centralizada)", cantos_imagem(p, 2000, 1000))
    p = pinta(M.WallCfg(mode="fit"), M.QImage(2000, 1000), 2000, 1000, 1000, 1000)
    chk(pts_perto(cantos_imagem(p, 2000, 1000), [(0, 250), (1000, 250), (1000, 750), (0, 750)]),
        "fit: imagem inteira cabe, sobra em cima/embaixo (centralizada)", cantos_imagem(p, 2000, 1000))
    p = pinta(M.WallCfg(mode="stretch"), M.QImage(2000, 1000), 2000, 1000, 1000, 1000)
    chk(pts_perto(cantos_imagem(p, 2000, 1000), [(0, 0), (1000, 0), (1000, 1000), (0, 1000)]),
        "stretch: estica para o tamanho exato da tela")
    p = pinta(M.WallCfg(mode="center"), M.QImage(200, 100), 200, 100, 1000, 1000)
    chk(pts_perto(cantos_imagem(p, 200, 100), [(400, 450), (600, 450), (600, 550), (400, 550)]),
        "center: tamanho original no centro")
    p = pinta(M.WallCfg(mode="center"), M.QImage(200, 100), 200, 100, 1000, 1000, k=0.5)
    chk(pts_perto(cantos_imagem(p, 200, 100), [(450, 475), (550, 475), (550, 525), (450, 525)]),
        "center com k=0.5 (previa): escala proporcional")
    p = pinta(M.WallCfg(mode="center", scale=50), M.QImage(200, 100), 200, 100, 1000, 1000)
    chk(pts_perto(cantos_imagem(p, 200, 100), [(450, 475), (550, 475), (550, 525), (450, 525)]),
        "scale 50%: imagem reduzida pela metade")
    p = pinta(M.WallCfg(mode="center", offset_x=10, offset_y=-5), M.QImage(200, 100), 200, 100, 1000, 1000)
    chk(pts_perto(cantos_imagem(p, 200, 100), [(500, 400), (700, 400), (700, 500), (500, 500)]),
        "offset X=+10% e Y=-5% desloca a imagem", cantos_imagem(p, 200, 100))
    p = pinta(M.WallCfg(mode="stretch", flip_h=True), M.QImage(2000, 1000), 2000, 1000, 1000, 1000)
    chk(pts_perto(cantos_imagem(p, 2000, 1000), [(1000, 0), (0, 0), (0, 1000), (1000, 1000)]),
        "espelhar horizontal inverte a imagem")
    p = pinta(M.WallCfg(mode="stretch", flip_v=True), M.QImage(2000, 1000), 2000, 1000, 1000, 1000)
    chk(pts_perto(cantos_imagem(p, 2000, 1000), [(0, 1000), (1000, 1000), (1000, 0), (0, 0)]),
        "espelhar vertical inverte a imagem")
    p = pinta(M.WallCfg(mode="stretch", rotation=90), M.QImage(1000, 1000), 1000, 1000, 1000, 1000)
    chk(pts_perto(cantos_imagem(p, 1000, 1000), [(1000, 0), (1000, 1000), (0, 1000), (0, 0)]),
        "rotacao 90 graus na tela")
    p = pinta(M.WallCfg(mode="center", scale=0), M.QImage(200, 100), 200, 100, 1000, 1000)
    chk(cantos_imagem(p, 200, 100) is not None, "scale=0 nao quebra (minimo 1%)")
    p = pinta(M.WallCfg(mode="fill", bg="#123456"), None, 0, 0, 1000, 1000)
    fills = [op for op in p.ops if op[0] == "fillRect"]
    chk(not [op for op in p.ops if op[0] == "drawImage"] and len(fills) == 1
        and fills[0][2].v == "#123456" and rect_t(fills[0][1]) == (0, 0, 1000, 1000),
        "imagem None: so pinta a cor de fundo na tela inteira")
    p = pinta(M.WallCfg(mode="fill"), M.QImage(), 100, 100, 1000, 1000)
    chk(not [op for op in p.ops if op[0] == "drawImage"], "imagem nula (QImage vazio) nao desenha")
    p = pinta(M.WallCfg(mode="fill"), M.QImage(100, 100), 0, 0, 1000, 1000)
    chk(not [op for op in p.ops if op[0] == "drawImage"], "orig_w/orig_h = 0 nao desenha")
    try:
        pinta(M.WallCfg(mode="fill"), M.QImage(100, 100), 100, 100, 0, 0)
        chk(True, "tela de tamanho 0x0 nao quebra (divisao por zero)")
    except Exception as e:  # noqa: BLE001
        chk(False, "tela de tamanho 0x0 nao quebra (divisao por zero)", repr(e))
    p = M.QPainter()
    M.paint_wallpaper(p, M.WallCfg(mode="tile"), M.QImage(100, 100), 100, 100, M.QRectF(0, 0, 1000, 1000), 1.0)
    fills = [op for op in p.ops if op[0] == "fillRect"]
    chk(len(fills) == 2, "tile: fundo + repeticao em brush", len(fills))
    if len(fills) == 2:
        chk(pt_perto(fills[1][2].t.map(0, 0), (450, 450)),
            "tile no tamanho original: primeira repeticao centralizada", fills[1][2].t.map(0, 0))


# ════════════════════════════════════════════════════════════════════════════
#  5) build_composite (tamanho e posicao de cada tela)
# ════════════════════════════════════════════════════════════════════════════
def t_composite():
    st = M.ImageStore()
    ia = img_arquivo("ia.png", 100, 100)
    ib = img_arquivo("ib.png", 50, 50)
    a = mon(D1, -1920, 0, 1920, 1080, 1)
    b = mon(D2, 0, 0, 2560, 1440, 2)

    def roda_comp(mons, cfgs, span=False, span_cfg=None):
        M.QPainter.LOG.clear()
        out = M.build_composite(mons, cfgs, span, span_cfg or M.WallCfg(), st)
        return out, M.QPainter.LOG[-1]

    cfgs = {D1: M.WallCfg(image=ia, mode="stretch", bg="#ff0000"),
            D2: M.WallCfg(image=ib, mode="stretch", bg="#00ff00")}
    out, p = roda_comp([a, b], cfgs)
    chk(out.width() == 4480 and out.height() == 1440, "composite lado a lado = area total (4480x1440)",
        f"{out.width()}x{out.height()}")
    chk(out.fill_color == "#000000", "composite comeca preto (cor de areas sem tela)")
    fills = [op for op in p.ops if op[0] == "fillRect"]
    chk(len(fills) == 2 and rect_t(fills[0][1]) == (0, 0, 1920, 1080) and fills[0][2].v == "#ff0000",
        "tela 1 (x=-1920) cai em x=0 do composite, com a cor da tela 1", [rect_t(f[1]) for f in fills])
    chk(len(fills) == 2 and rect_t(fills[1][1]) == (1920, 0, 2560, 1440) and fills[1][2].v == "#00ff00",
        "tela 2 cai em x=1920 do composite, com a cor da tela 2")
    dr = [op for op in p.ops if op[0] == "drawImage"]
    chk(len(dr) == 2 and pts_perto(cantos_imagem(p, 100, 100), [(0, 0), (1920, 0), (1920, 1080), (0, 1080)])
        if False else len(dr) == 2, "cada tela recebe uma imagem", len(dr))
    if len(dr) == 2:
        t_a = dr[0][4]
        chk(pt_perto(t_a.map(100, 100), (1920, 1080)), "imagem da tela 1 termina no canto da tela 1")
        t_b = dr[1][4]
        chk(pt_perto(t_b.map(50, 50), (4480, 1440)), "imagem da tela 2 termina no canto inferior direito do composite",
            t_b.map(50, 50))

    a2 = mon(D1, 0, 0, 1920, 1080, 1)
    b2 = mon(D2, 0, 1080, 1920, 1080, 2)
    out, p = roda_comp([a2, b2], cfgs)
    chk(out.width() == 1920 and out.height() == 2160, "composite empilhado = 1920x2160", f"{out.width()}x{out.height()}")
    fills = [op for op in p.ops if op[0] == "fillRect"]
    chk(len(fills) == 2 and rect_t(fills[1][1]) == (0, 1080, 1920, 1080), "tela de baixo cai em y=1080",
        [rect_t(f[1]) for f in fills])

    cfg_vazia = {D1: M.WallCfg(image=""), D2: M.WallCfg(image=str(TMP / "nao_existe.png"))}
    out, p = roda_comp([a, b], cfg_vazia)
    chk(not [op for op in p.ops if op[0] == "drawImage"] and out.width() == 4480,
        "telas sem imagem (vazia ou arquivo inexistente): so cor de fundo, tamanho correto")

    span_cfg = M.WallCfg(image=ia, mode="stretch")
    out, p = roda_comp([a, b], cfgs, span=True, span_cfg=span_cfg)
    dr = [op for op in p.ops if op[0] == "drawImage"]
    chk(len(dr) == 2 and pts_perto(cantos_imagem(p, 100, 100), [(0, 0), (4480, 0), (4480, 1440), (0, 1440)]),
        "modo Estendido: 1 imagem por tela (recortada), cada uma cobre a area total", cantos_imagem(p, 100, 100))


# ════════════════════════════════════════════════════════════════════════════
#  6) ImageStore
# ════════════════════════════════════════════════════════════════════════════
def t_imagens():
    st = M.ImageStore()
    chk(st.preview("") == (None, (0, 0)), "preview('') = vazio")
    chk(st.preview(str(TMP / "nao_existe.png")) == (None, (0, 0)), "preview de caminho inexistente = vazio")
    ruim = TMP / "corrompida.png"
    ruim.write_bytes(b"isto nao e imagem")
    img, sz = st.preview(str(ruim))
    chk(img is None and sz == (0, 0), "arquivo corrompido: preview None, sem excecao")
    chk(st.full(str(ruim)) is None, "arquivo corrompido: full() = None")
    chk(st.thumb(str(ruim)) is None, "arquivo corrompido: thumb() = None")
    ruim.write_bytes(b"STUBIMG 300 200\n")
    st.forget(str(ruim))
    img, sz = st.preview(str(ruim))
    chk(img is not None and sz == (300, 200), "forget() libera cache e a imagem volta a ser lida", sz)
    grande = TMP / "grande.png"
    grande.write_bytes(b"STUBIMG 4000 3000\n")
    img, sz = st.preview(str(grande))
    chk(sz == (4000, 3000), "preview guarda o tamanho ORIGINAL", sz)
    chk(img.width() == 1800 and img.height() == 1350,
        "imagem > PREVIEW_MAX (1800) e reduzida mantendo proporcao", f"{img.width()}x{img.height()}")
    chk(st.full(str(grande)).width() == 4000, "full() devolve o tamanho original")
    chk(st.full(str(TMP / "nao_existe.png")) is None, "full() de arquivo inexistente = None")
    th = st.thumb(str(grande))
    chk(th is not None, "thumb() gera miniatura")
    chk(st.thumb(str(TMP / "nao_existe.png")) is None, "thumb() de inexistente = None")
    st.forget(str(grande))
    chk(str(grande) not in st._prev and not any(k.startswith(str(grande) + "|") for k in st._thumbs),
        "forget() remove preview e miniaturas do arquivo")


# ════════════════════════════════════════════════════════════════════════════
#  7) MainWindow (logica sem widgets): config, historico, perfis, recentes, apply
# ════════════════════════════════════════════════════════════════════════════
def t_config_e_historico():
    a = mon(D1, 0, 0, 1920, 1080, 1)
    b = mon(D2, 1920, 0, 2560, 1440, 2)
    cfg_path = TMP / "cfg_teste" / "config.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)   # pasta do config de teste
    M.CONFIG_FILE = cfg_path
    chk(str(M.DATA_DIR).startswith(str(TMP)), "DATA_DIR isolado (pasta temporaria, nao o APPDATA real)", M.DATA_DIR)

    # config.json corrompido/estranho: nao pode derrubar o app na abertura
    def carrega_bruto(texto):
        M.CONFIG_FILE = TMP / "ruim" / "config.json"
        M.CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        M.CONFIG_FILE.write_text(texto, encoding="utf-8")
        w = nova_janela(mons=[a])
        try:
            M.MainWindow._load_config(w)
            return None, w
        except Exception as e:  # noqa: BLE001
            return e, w

    e, _ = carrega_bruto("{nao e json")
    chk(e is None, "config.json com JSON invalido e ignorado", repr(e))
    e, _ = carrega_bruto("[]")
    chk(e is None, "config.json com raiz lista ([]) nao derruba o app", repr(e))
    e, _ = carrega_bruto('"texto"')
    chk(e is None, "config.json com raiz texto nao derruba o app", repr(e))
    e, _ = carrega_bruto('{"monitors": {"' + D1.replace("\\", "\\\\") + '": "x"}}')
    chk(e is None, "config.json com cfg de tela do tipo texto nao derruba o app", repr(e))
    e, _ = carrega_bruto('{"span": 5}')
    chk(e is None, "config.json com 'span': 5 nao derruba o app", repr(e))
    e, w = carrega_bruto('{"recents": "abc"}')
    chk(w.recents == [], "recents que nao e lista e ignorado", w.recents)
    e, w = carrega_bruto('{"monitors": {"' + D1.replace("\\", "\\\\") + '": {"scale": 61}}, "recents": ["r.png"]}')
    chk(e is None and w.cfgs[D1].scale == 61 and w.recents == ["r.png"],
        "config valido e lido (cfg da tela + recentes)")

    # gravar e reler
    M.CONFIG_FILE = cfg_path
    w = nova_janela(mons=[a, b], cfgs={D1: M.WallCfg(), D2: M.WallCfg()})
    w.cfgs[D1].scale = 77
    w.recents = ["x.png"]
    M.MainWindow._commit(w)
    d = json.loads(cfg_path.read_text(encoding="utf-8"))
    chk(d["version"] == 1 and d["monitors"][D1]["scale"] == 77 and d["recents"] == ["x.png"],
        "_commit grava config.json com versao, telas e recentes")
    w2 = nova_janela(mons=[a, b], cfgs={})
    M.MainWindow._load_config(w2)
    chk(w2.cfgs[D1].scale == 77 and D2 in w2.cfgs, "config gravado e relido de volta (round-trip)")

    # historico: sem duplicar, limite de 100
    w = nova_janela(mons=[a, b], cfgs={D1: M.WallCfg(), D2: M.WallCfg()})
    w.history = [w._snapshot()]
    M.MainWindow._commit(w)
    chk(len(w.history) == 1, "_commit sem mudanca nao duplica o historico")
    for i in range(150):
        w.cfgs[D1].scale = 10 + i
        M.MainWindow._commit(w)
    chk(len(w.history) == 100, "historico limitado a 100 passos", len(w.history))

    # desfazer
    w = nova_janela(mons=[a, b], cfgs={D1: M.WallCfg(), D2: M.WallCfg()})
    w.history = [w._snapshot()]
    w.cfgs[D1].scale = 50
    M.MainWindow._commit(w)
    w.cfgs[D1].scale = 25
    M.MainWindow._commit(w)
    M.MainWindow.undo(w)
    chk(w.cfgs[D1].scale == 50, "desfazer volta ao passo anterior", w.cfgs[D1].scale)
    M.MainWindow.undo(w)
    chk(w.cfgs[D1].scale == 100, "segundo desfazer volta ao inicial", w.cfgs[D1].scale)
    M.MainWindow.undo(w)
    chk(w.cfgs[D1].scale == 100 and len(w.history) == 1, "desfazer sem historico nao quebra")

    w = nova_janela(mons=[a, b], cfgs={D1: M.WallCfg(), D2: M.WallCfg()})
    w.history = [w._snapshot()]
    w.cfgs[D1].scale = 50
    M.MainWindow._commit(w)
    w.cfgs[D1].scale = 25
    M.MainWindow._commit(w)
    M.MainWindow.undo(w)
    disco = json.loads(M.CONFIG_FILE.read_text(encoding="utf-8"))["monitors"][D1]["scale"]
    chk(disco == 50, "desfazer tambem grava no disco (senao, queda antes do fechamento reverte ao passo desfeito)",
        f"config.json ainda tem scale={disco}; undo() nao chama _commit/_save_timer depois de restaurar")


def t_telas_e_copias():
    a = mon(D1, 0, 0, 1920, 1080, 1)
    b = mon(D2, 1920, 0, 2560, 1440, 2)
    w = nova_janela(mons=[a, b], cfgs={D1: M.WallCfg(scale=40), D2: M.WallCfg(scale=90)})
    M.MainWindow.copy_to_all(w)
    chk(w.cfgs[D1].scale == 40 and w.cfgs[D2].scale == 40, "copiar para todas: todas recebem a tela selecionada")
    chk(w.cfgs[D1] is not w.cfgs[D2], "copiar para todas cria objetos independentes")
    w.cfgs[D1].image = img_arquivo("c1.png", 10, 10)
    w.selected = 0
    M.MainWindow.set_span(w, True)
    chk(w.span_mode and w.span_cfg.image == w.cfgs[D1].image, "set_span(True) copia a imagem da tela selecionada")
    M.MainWindow.set_span(w, False)
    chk(not w.span_mode, "set_span(False) volta ao modo individual")
    w.selected = 1
    w.cfgs[D2].scale = 150
    M.MainWindow.reset_adjust(w)
    chk(w.cfgs[D2].scale == 100, "reset_adjust age na tela selecionada")

    # redetect: tela nova/ausente, selecao fora do alcance, lista vazia
    original = M.detect_monitors
    try:
        M.detect_monitors = lambda: [mon(D1, 0, 0, 1920, 1080, 1), mon(D2, 1920, 0, 2560, 1440, 2)]
        w = nova_janela(mons=[], cfgs={r"\\.\DISPLAY9": M.WallCfg()}, selected=5)
        M.MainWindow.redetect(w)
        chk(set(w.cfgs) >= {D1, D2} and w.selected == 1, "redetect cria cfg para cada tela e ajusta selecao",
            (list(w.cfgs), w.selected))
        M.detect_monitors = lambda: []
        M.MainWindow.redetect(w)
        chk(w.selected == 0 and w.active_cfg() is w.span_cfg, "redetect sem telas: nao quebra, usa cfg estendida")
        M.MainWindow.keyPressEvent if False else None
    finally:
        M.detect_monitors = original

    # active_cfg com telas
    w = nova_janela(mons=[a, b], cfgs={D1: M.WallCfg(scale=11), D2: M.WallCfg(scale=22)}, selected=1)
    chk(w.active_cfg().scale == 22, "active_cfg devolve a tela selecionada")
    w.span_mode = True
    chk(w.active_cfg() is w.span_cfg, "active_cfg no modo estendido devolve span_cfg")


def t_recentes_e_imagens():
    a = mon(D1, 0, 0, 1920, 1080, 1)
    w = nova_janela(mons=[a], cfgs={D1: M.WallCfg()})
    arquivos = [img_arquivo(f"rec{i}.png", 10, 10) for i in range(20)]
    for f in arquivos:
        M.MainWindow.set_image(w, f)
    chk(len(w.recents) == 16 and w.recents[0] == arquivos[-1], "recentes: maximo 16, mais recente primeiro",
        len(w.recents))
    M.MainWindow.set_image(w, arquivos[-1])
    chk(len(set(w.recents)) == len(w.recents), "recentes sem duplicados")
    antes = w.cfgs[D1].image
    M.MainWindow.set_image(w, str(TMP / "nao_existe.png"))
    chk(w.cfgs[D1].image == antes and str(TMP / "nao_existe.png") not in w.recents,
        "imagem invalida nao e aplicada nem entra nos recentes")
    M.MainWindow.set_image(w, "")
    chk(w.cfgs[D1].image == "", "set_image('') limpa a imagem da tela")


def t_perfis():
    class DialogoFalso:
        retorno = None

        @staticmethod
        def getOpenFileName(*a, **k):
            return (DialogoFalso.retorno, "")

        @staticmethod
        def getSaveFileName(*a, **k):
            return (DialogoFalso.retorno, "")

    a = mon(D1, 0, 0, 1920, 1080, 1)
    original = M.QFileDialog
    M.QFileDialog = DialogoFalso
    try:
        w = nova_janela(mons=[a], cfgs={D1: M.WallCfg(scale=33)})
        w.recents = ["r.png"]
        DialogoFalso.retorno = str(TMP / "perfil_salvo.json")
        M.MainWindow.save_profile(w)
        dados = json.loads((TMP / "perfil_salvo.json").read_text(encoding="utf-8"))
        chk(dados["monitors"][D1]["scale"] == 33 and "recents" not in dados, "salvar perfil: sem recentes e com a tela")

        (TMP / "perfil_ok.json").write_text(json.dumps({"span_mode": False, "monitors": {D1: {"scale": 61}}}),
                                            encoding="utf-8")
        DialogoFalso.retorno = str(TMP / "perfil_ok.json")
        w = nova_janela(mons=[a], cfgs={})
        M.MainWindow.load_profile(w)
        chk(w.cfgs[D1].scale == 61, "carregar perfil valido aplica a config")

        (TMP / "perfil_ruim.json").write_text("{x", encoding="utf-8")
        DialogoFalso.retorno = str(TMP / "perfil_ruim.json")
        w = nova_janela(mons=[a], cfgs={D1: M.WallCfg(scale=44)})
        try:
            M.MainWindow.load_profile(w)
            ok = w.cfgs[D1].scale == 44
            chk(ok, "perfil com JSON invalido: avisa e nao altera nada")
        except Exception as e:  # noqa: BLE001
            chk(False, "perfil com JSON invalido: avisa e nao altera nada", repr(e))

        (TMP / "perfil_lista.json").write_text("[]", encoding="utf-8")
        DialogoFalso.retorno = str(TMP / "perfil_lista.json")
        w = nova_janela(mons=[a], cfgs={D1: M.WallCfg(scale=44)})
        try:
            M.MainWindow.load_profile(w)
            chk(True, "perfil com raiz lista ([]): nao derruba o app")
        except Exception as e:  # noqa: BLE001
            chk(False, "perfil com raiz lista ([]): nao derruba o app (load_profile so trata OSError/ValueError)",
                f"{type(e).__name__}: {e}")
    finally:
        M.QFileDialog = original


def t_apply_sem_windows():
    """apply() em modo 'nao Windows': deve gravar UM wallpaper_<tempo>.png na pasta temporaria e NAO
    chamar o registro/SystemParametersInfo."""
    a = mon(D1, -1920, 0, 1920, 1080, 1)
    b = mon(D2, 0, 0, 2560, 1440, 2)
    chamadas = []
    original_is_win, original_setw = M.IS_WIN, M.set_windows_wallpaper_span
    try:
        M.IS_WIN = False
        M.set_windows_wallpaper_span = lambda p: chamadas.append(p) or True
        M.DATA_DIR.mkdir(parents=True, exist_ok=True)
        velho = M.DATA_DIR / "wallpaper_1.png"
        velho.write_text("velho", encoding="ascii")
        M.CONFIG_FILE = TMP / "apply_cfg" / "config.json"
        M.CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        w = nova_janela(mons=[a, b], cfgs={D1: M.WallCfg(image=img_arquivo("ap1.png", 100, 100), mode="stretch"),
                                           D2: M.WallCfg(image=img_arquivo("ap2.png", 50, 50), mode="center")})
        M.MainWindow.apply(w)
        arquivos = list(M.DATA_DIR.glob("wallpaper_*.png"))
        chk(len(arquivos) == 1 and arquivos[0].name != "wallpaper_1.png" and not velho.exists(),
            "apply (nao-Windows): grava 1 wallpaper_<tempo>.png e remove o antigo", [f.name for f in arquivos])
        if arquivos:
            chk(arquivos[0].read_text(encoding="ascii") == "STUBPNG 4480 1440",
                "apply: arquivo final tem o tamanho da area total", arquivos[0].read_text(encoding="ascii"))
        chk(chamadas == [], "apply fora do Windows NAO chama SystemParametersInfo/registro")
    finally:
        M.IS_WIN, M.set_windows_wallpaper_span = original_is_win, original_setw

# ════════════════════════════════════════════════════════════════════════════
#  8) Correcoes da rodada 2: validacao de config, apply seguro, layout com bbox zero
# ════════════════════════════════════════════════════════════════════════════
def t_validacao_wallcfg():
    fd = M.WallCfg.from_dict
    chk(fd({"scale": "abc"}).scale == 100.0, "scale='abc' (texto) -> padrao 100")
    chk(fd({"scale": True}).scale == 100.0, "scale=True (bool nao e numero) -> padrao")
    chk(fd({"scale": float("nan")}).scale == 100.0, "scale=NaN -> padrao")
    chk(fd({"scale": 1e400}).scale == 100.0, "scale=infinito -> padrao")
    chk(fd({"scale": 1}).scale == 10.0 and fd({"scale": 9999}).scale == 500.0,
        "scale fora de 10..500 e limitado", (fd({"scale": 1}).scale, fd({"scale": 9999}).scale))
    chk(fd({"offset_x": 999}).offset_x == 200.0 and fd({"offset_y": -999}).offset_y == -200.0,
        "offsets limitados a +-200")
    chk(fd({"rotation": -999}).rotation == -180.0 and fd({"rotation": 90}).rotation == 90.0,
        "rotacao limitada a +-180 (valor valido passa)")
    chk(fd({"persp_h": 200}).persp_h == 100.0 and fd({"persp_v": -200}).persp_v == -100.0,
        "persp limitada a +-100 ao carregar")
    chk(fd({"mode": "xyz"}).mode == "fill", "mode desconhecido -> padrao fill")
    chk(fd({"mode": "tile"}).mode == "tile", "mode valido e mantido")
    chk(fd({"bg": "naoeumacor"}).bg == "#000000", "bg invalido -> padrao")
    chk(fd({"bg": 123}).bg == "#000000", "bg de tipo errado -> padrao")
    chk(fd({"bg": "#ff0000"}).bg == "#ff0000", "bg valido e mantido")
    chk(fd({"flip_h": "sim"}).flip_h is False and fd({"flip_v": True}).flip_v is True,
        "flip so aceita bool")
    chk(fd({"image": 5}).image == "" and fd({"image": "a.png"}).image == "a.png",
        "image so aceita texto")
    chk(fd("texto") == M.WallCfg() and fd([1, 2]) == M.WallCfg(), "from_dict de nao-dict -> padrao")


def t_keystone_sem_inversao():
    R = M.QRectF(0, 0, 1000, 1000)
    for ph, pv in [(200, 0), (-200, 0), (0, 200), (0, -200), (999, -999)]:
        q = M.keystone_quad(R, ph, pv, 0)
        ok_ordem = (q[0][0] <= q[1][0] and q[3][0] <= q[2][0] and q[0][1] <= q[3][1] and q[1][1] <= q[2][1])
        chk(ok_ordem, f"keystone ph={ph} pv={pv} nao inverte o quad", q)
    chk(M.keystone_quad(R, 200, 0, 0) == M.keystone_quad(R, 100, 0, 0),
        "keystone ph=200 e igual a ph=100 (clamp dentro do keystone)")


def t_config_tipos_errados():
    a = mon(D1, 0, 0, 1920, 1080, 1)
    b = mon(D2, 1920, 0, 2560, 1440, 2)
    M.CONFIG_FILE = TMP / "tipos" / "config.json"
    M.CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)

    def le(obj):
        M.CONFIG_FILE.write_text(json.dumps(obj), encoding="utf-8")
        w = nova_janela(mons=[a, b], cfgs={})
        M.MainWindow._load_config(w)
        return w

    w = le({"monitors": "abc"})
    chk(set(w.cfgs) == {D1, D2} and w.cfgs[D1].scale == 100.0,
        "monitors de tipo texto: ignorado, cria padrao para cada tela", list(w.cfgs))
    w = le({"monitors": [1, 2]})
    chk(set(w.cfgs) == {D1, D2}, "monitors de tipo lista: ignorado", list(w.cfgs))
    w = le({"monitors": {D1: {"scale": "abc"}, D2: 7}})
    chk(w.cfgs[D1].scale == 100.0 and w.cfgs[D2].scale == 100.0,
        "cfg de tela com scale='abc' e cfg tipo numero: viram padrao")
    w = le({"span_mode": "sim"})
    chk(w.span_mode is False, "span_mode so vale se for True (texto 'sim' -> False)", w.span_mode)
    w = le({"span_mode": True})
    chk(w.span_mode is True, "span_mode True e lido")
    w = le({"span": "abc"})
    chk(w.span_cfg == M.WallCfg(), "span de tipo texto -> cfg padrao")
    w = le({"recents": [1, "ok.png", None]})
    chk(w.recents == ["ok.png"], "recents: so entradas texto sao mantidas", w.recents)
    w = le({"monitors": {D1: {"scale": 61}}, "span_mode": True, "recents": ["r.png"]})
    chk(w.cfgs[D1].scale == 61 and w.span_mode and w.recents == ["r.png"], "config valida continua lendo tudo")


def t_apply_seguro():
    a = mon(D1, 0, 0, 1920, 1080, 1)
    chamadas = []
    originais = (M.IS_WIN, M.set_windows_wallpaper_span, M.DATA_DIR, M.CONFIG_FILE, M.build_composite,
                 M.QMessageBox)

    class MsgFalsa:
        erros = []

        @staticmethod
        def critical(*a, **k):
            MsgFalsa.erros.append(a)

        @staticmethod
        def warning(*a, **k):
            pass

        @staticmethod
        def information(*a, **k):
            pass

    class ImgSalvaFalha:
        width = height = 10

        def save(self, *a, **k):
            return False

    def prepara(nome):
        pasta = TMP / nome
        pasta.mkdir(parents=True, exist_ok=True)
        velho = pasta / "wallpaper_1.png"
        velho.write_text("velho", encoding="ascii")
        M.DATA_DIR = pasta
        M.CONFIG_FILE = pasta / "config.json"
        w = nova_janela(mons=[a], cfgs={D1: M.WallCfg(image=img_arquivo(nome + ".png", 100, 100))})
        return w, pasta, velho

    try:
        M.IS_WIN = True
        M.QMessageBox = MsgFalsa
        # 1) registro recusa: o antigo PRECISA continuar (senao o papel de parede some)
        M.set_windows_wallpaper_span = lambda p: chamadas.append(p) or False
        w, pasta, velho = prepara("ap_recusa")
        M.MainWindow.apply(w)
        novos = [f for f in pasta.glob("wallpaper_*.png") if f.name != "wallpaper_1.png"]
        chk(velho.exists() and len(chamadas) == 1 and len(novos) == 1,
            "apply com registro recusado: NAO apaga os antigos (novo gravado)",
            [f.name for f in pasta.iterdir()])

        # 2) set_windows lanca excecao: tambem nao apaga antigos
        def explode(p):
            raise OSError("registro indisponivel")
        M.set_windows_wallpaper_span = explode
        w, pasta, velho = prepara("ap_excecao")
        M.MainWindow.apply(w)
        chk(velho.exists(), "apply com excecao no registro: antigo permanece")

        # 3) tudo ok: apaga antigos e mantem so o novo
        M.set_windows_wallpaper_span = lambda p: True
        w, pasta, velho = prepara("ap_ok")
        M.MainWindow.apply(w)
        arq = sorted(f.name for f in pasta.glob("wallpaper_*.png"))
        chk(not velho.exists() and len(arq) == 1, "apply ok: apaga antigos e deixa 1 arquivo", arq)

        # 4) img.save falha: erro mostrado, nada apagado, registro nao chamado
        M.build_composite = lambda *a, **k: ImgSalvaFalha()
        chamadas.clear()
        M.set_windows_wallpaper_span = lambda p: chamadas.append(p) or True
        w, pasta, velho = prepara("ap_save")
        M.MainWindow.apply(w)
        chk(velho.exists() and chamadas == [] and len(MsgFalsa.erros) >= 1,
            "apply com img.save=False: avisa, mantem antigo, NAO chama o registro",
            (velho.exists(), chamadas, len(MsgFalsa.erros)))
    finally:
        (M.IS_WIN, M.set_windows_wallpaper_span, M.DATA_DIR, M.CONFIG_FILE, M.build_composite,
         M.QMessageBox) = originais


def t_layout_bbox_zero():
    class Canvas:
        def __init__(self, mons, w=1000, h=600):
            self.win = types.SimpleNamespace(monitors=mons)
            self._w, self._h = w, h

        def width(self):
            return self._w

        def height(self):
            return self._h

    rects, area, sc = M.LayoutCanvas.layout_rects(Canvas([]))
    chk(rects == [] and sc == 1.0, "layout sem telas: lista vazia, nao quebra")
    zero = [M.Monitor(1, D1, D1, 0, 0, 0, 0)]
    rects, area, sc = M.LayoutCanvas.layout_rects(Canvas(zero))
    chk(rects == [] and sc == 1.0, "layout com bbox zero (w=h=0): devolve vazio, sem divisao por zero",
        (rects, sc))
    zero_h = [M.Monitor(1, D1, D1, 0, 0, 1920, 0)]
    rects, _, sc = M.LayoutCanvas.layout_rects(Canvas(zero_h))
    chk(rects == [] and sc == 1.0, "layout com altura zero: devolve vazio")
    rects, _, sc = M.LayoutCanvas.layout_rects(Canvas([mon(D1, 0, 0, 1920, 1080, 1)]))
    chk(len(rects) == 1 and sc > 0, "layout normal: 1 retangulo e escala positiva", sc)
    rects, _, sc = M.LayoutCanvas.layout_rects(Canvas([mon(D1, 0, 0, 1920, 1080, 1)], w=30, h=30))
    chk(len(rects) == 1 and sc >= 0.01, "janela minuscula: escala minima 0.01, sem erro", sc)


# ════════════════════════════════════════════════════════════════════════════
def main():
    testes = [
        ("1 WallCfg", t_wallcfg),
        ("2 virtual_bbox/_device_order", t_bbox),
        ("3 square_to_quad/keystone_quad", t_quad),
        ("4 paint_wallpaper (geometria)", t_paint),
        ("5 build_composite", t_composite),
        ("6 ImageStore", t_imagens),
        ("7a config/historico/undo", t_config_e_historico),
        ("7b telas/copia/redetect", t_telas_e_copias),
        ("7c recentes/imagens", t_recentes_e_imagens),
        ("7d perfis", t_perfis),
        ("7e apply (sem Windows)", t_apply_sem_windows),
        ("8a validacao WallCfg", t_validacao_wallcfg),
        ("8b keystone sem inversao", t_keystone_sem_inversao),
        ("8c config com tipos errados", t_config_tipos_errados),
        ("8d apply seguro (antigos)", t_apply_seguro),
        ("8e layout bbox zero", t_layout_bbox_zero),
    ]
    for nome, fn in testes:
        roda(nome, fn)
    total = len(RESULTADOS)
    ok = sum(RESULTADOS)
    print("NAO-TESTADO: pixels reais (QPainter/QImage do Qt nao rodam aqui: so geometria)", flush=True)
    print("NAO-TESTADO: leitura real de PNG/JPG/WEBP/GIF (plugins Qt), ImageStore com imagem de verdade", flush=True)
    print("NAO-TESTADO: MainWindow/widgets, LayoutCanvas (layout_rects, mouse, teclado Tab), PropertiesPanel, Identify", flush=True)
    print("NAO-TESTADO: detect_monitors (Win32/Qt real), set_windows_wallpaper_span (registro/SPI real)", flush=True)
    print(f"RESULTADO: {ok} ok, {total - ok} falha(s) de {total}", flush=True)
    shutil.rmtree(TMP, ignore_errors=True)
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
