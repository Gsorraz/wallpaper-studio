# Testes da TRAVA INDIVIDUAL (main.py 1.3.0) no modo estendido, com PySide6 REAL, offscreen.
# Mesmo setup de teste_span_qt.py: NAO mostra janela na tela (show() so offscreen), NAO cria tray
# (QSystemTrayIcon trocado por falso), NAO toca mouse/teclado de verdade (eventos sao objetos
# entregues direto aos metodos), NAO aplica papel de parede, APPDATA temporario, 2 telas falsas.
import re
import os
import sys
import time
import json
import hashlib
import tempfile
import traceback
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ws_appdata_trava_")
PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
sys.path.insert(0, str(PROJ))
T0 = time.time()

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QAction, QImage, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QWidget

import main as M  # noqa: E402

app = QApplication.instance() or QApplication(["teste_trava"])

# Qt offscreen nao enumera as fontes do Windows: carrega as Segoe para medir como no PC real
from PySide6.QtGui import QFontDatabase as _QFD
for _f in ("segoeui.ttf", "segoeuib.ttf", "SegoeIcons.ttf", "segmdl2.ttf", "seguisym.ttf", "seguiemj.ttf"):
    _fp = "C:/Windows/Fonts/" + _f
    if os.path.exists(_fp):
        _QFD.addApplicationFont(_fp)

ok_list, falhas, nao_testado = [], [], []


class _SemTray:
    """Substitui QSystemTrayIcon: nunca cria tray."""
    class ActivationReason:
        Trigger = 3
        DoubleClick = 2

    @staticmethod
    def isSystemTrayAvailable():
        return False

    def __init__(self, *a, **k):
        raise RuntimeError("tray nao deve ser criado no teste")


M.QSystemTrayIcon = _SemTray


def fake_monitors():
    # Duas telas lado a lado, 200x100 cada.
    return [M.Monitor(1, "D1", "A", 0, 0, 200, 100, 60, True, 100),
            M.Monitor(2, "D2", "B", 200, 0, 200, 100, 60, False, 100)]


M.detect_monitors = fake_monitors


def chk(cond, desc, detalhe=""):
    if cond:
        ok_list.append(desc)
        print("OK " + desc, flush=True)
    else:
        falhas.append(f"FALHA {desc} :: {detalhe}")
        print("FALHA " + desc + " :: " + str(detalhe), flush=True)


def roda(nome, fn):
    print(f">>> {nome}", flush=True)
    try:
        fn()
    except Exception:
        falhas.append(f"FALHA {nome} :: excecao")
        print(f"FALHA {nome} :: excecao\n" + traceback.format_exc(), flush=True)


NOMOD = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
CTRL = Qt.KeyboardModifier.ControlModifier
ALT = Qt.KeyboardModifier.AltModifier

_JANELAS = []


def nova_janela(span=True, lock=False):
    """MainWindow NOVA (sem show), config temporaria zerada, 2 telas falsas."""
    if M.CONFIG_FILE.exists():
        M.CONFIG_FILE.unlink()
    w = M.MainWindow()
    _JANELAS.append(w)
    if not w.monitors:
        w.redetect()
    w.canvas.resize(1000, 600)
    w.set_span(span)
    w.set_lock(lock)
    return w


def cfg_json(w):
    return json.dumps(asdict(w.span_cfg), sort_keys=True)


def cfgs_json(w):
    return json.dumps({k: asdict(v) for k, v in w.cfgs.items()}, sort_keys=True)


def adj_default(w, dev):
    a = w.span_adj.get(dev)
    return a is None or a.is_default()


def centro(w, i):
    return QPointF(w.canvas.layout_rects()[0][i].center())


def mev(kind, p, mods=NOMOD):
    tipo = {"press": QEvent.Type.MouseButtonPress,
            "move": QEvent.Type.MouseMove,
            "release": QEvent.Type.MouseButtonRelease}[kind]
    btn = Qt.MouseButton.NoButton if kind == "move" else Qt.MouseButton.LeftButton
    btns = Qt.MouseButton.NoButton if kind == "release" else Qt.MouseButton.LeftButton
    return QMouseEvent(tipo, p, p, btn, btns, mods)


def arrastar(canvas, p0, dx, dy, mods=NOMOD):
    p1 = QPointF(p0.x() + dx, p0.y() + dy)
    canvas.mousePressEvent(mev("press", p0, mods))
    canvas.mouseMoveEvent(mev("move", p1, mods))
    canvas.mouseReleaseEvent(mev("release", p1, mods))


def girar(canvas, p, dy, mods=NOMOD):
    canvas.wheelEvent(QWheelEvent(p, p, QPoint(0, 0), QPoint(0, dy), Qt.MouseButton.NoButton,
                                  mods, Qt.ScrollPhase.NoScrollPhase, False))


def tecla(canvas, k, mods=NOMOD):
    canvas.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, k, mods))


# ---------------------------------------------------------------- trava DESLIGADA (comportamento antigo)
def t_trava_off():
    w = nova_janela(True, False)
    c, p = w.canvas, centro(w, 0)
    antes = cfg_json(w)
    arrastar(c, p, 40, 25)
    chk(cfg_json(w) != antes and w.span_cfg.offset_x != 0,
        "trava OFF, arrastar sem Alt: muda span_cfg.offset (comportamento antigo)")
    chk(adj_default(w, "D1") and adj_default(w, "D2"),
        "trava OFF, arrastar sem Alt: NAO mexe no span_adj")

    w = nova_janela(True, False)
    c, p = w.canvas, centro(w, 0)
    antes = cfg_json(w)
    arrastar(c, p, 40, 25, ALT)
    chk(not adj_default(w, "D1"), "trava OFF, Alt+arrastar: mexe so no span_adj da tela 1")
    chk(cfg_json(w) == antes, "trava OFF, Alt+arrastar: span_cfg intacto")
    chk(adj_default(w, "D2"), "trava OFF, Alt+arrastar: tela 2 intacta")


# ---------------------------------------------------------------- trava LIGADA: todos os gestos
def gestos():
    return [
        ("arrastar", lambda c, p: arrastar(c, p, 40, 25)),
        ("Shift+arrastar", lambda c, p: arrastar(c, p, 40, 25, SHIFT)),
        ("Ctrl+arrastar", lambda c, p: arrastar(c, p, 40, 25, CTRL)),
        ("roda", lambda c, p: girar(c, p, 120)),
        ("Ctrl+roda", lambda c, p: girar(c, p, 120, CTRL)),
        ("seta direita", lambda c, p: tecla(c, Qt.Key.Key_Right)),
        ("Shift+seta esquerda", lambda c, p: tecla(c, Qt.Key.Key_Left, SHIFT)),
        ("seta cima", lambda c, p: tecla(c, Qt.Key.Key_Up)),
        ("+", lambda c, p: tecla(c, Qt.Key.Key_Plus)),
        ("-", lambda c, p: tecla(c, Qt.Key.Key_Minus)),
    ]


def t_trava_on():
    for nome, acao in gestos():
        w = nova_janela(True, True)
        c, p = w.canvas, centro(w, 0)
        antes_cfg, antes_cfgs = cfg_json(w), cfgs_json(w)
        acao(c, p)
        chk(cfg_json(w) == antes_cfg, f"trava ON, {nome}: span_cfg (imagem toda) inalterado")
        chk(cfgs_json(w) == antes_cfgs, f"trava ON, {nome}: config individual das telas inalterada")
        a = w.span_adj.get("D1")
        chk(a is not None and not a.is_default(), f"trava ON, {nome}: muda span_adj da tela escolhida")
        chk(adj_default(w, "D2"), f"trava ON, {nome}: tela nao escolhida (2) inalterada")

    # R reseta so o ajuste da tela escolhida
    w = nova_janela(True, True)
    a = w.active_adj()
    a.offset_x, a.scale = 10.0, 150.0
    antes_cfg = cfg_json(w)
    tecla(w.canvas, Qt.Key.Key_R)
    chk(adj_default(w, "D1"), "trava ON, R: zera o ajuste da tela escolhida")
    chk(cfg_json(w) == antes_cfg, "trava ON, R: span_cfg inalterado")


def t_troca_de_tela():
    w = nova_janela(True, True)
    c = w.canvas
    w.select(1)
    arrastar(c, centro(w, 1), 30, 10)
    chk(w.selected == 1 and not adj_default(w, "D2") and adj_default(w, "D1"),
        "trava ON, select(1) + arrastar: so a tela 2 muda")
    d2 = json.dumps(asdict(w.span_adj["D2"]), sort_keys=True)
    tecla(c, Qt.Key.Key_Tab)
    chk(w.selected == 0, "trava ON, Tab troca para a tela 1")
    tecla(c, Qt.Key.Key_Right)
    chk(not adj_default(w, "D1") and json.dumps(asdict(w.span_adj["D2"]), sort_keys=True) == d2,
        "trava ON, Tab + seta: edita a tela 1 e a tela 2 fica igual")


def t_botao_visivel():
    w = nova_janela(False, False)
    chk(w.btn_lock.isHidden(), "botao trava oculto no modo individual")
    w.set_span(True)
    chk(not w.btn_lock.isHidden(), "botao trava visivel no estendido")
    w.set_span(False)
    chk(w.btn_lock.isHidden(), "botao trava oculto de novo ao voltar ao individual")


def t_set_span_false():
    w = nova_janela(True, True)
    w.set_span(False)
    c, p = w.canvas, centro(w, 0)
    arrastar(c, p, 40, 25)
    chk(w.cfgs["D1"].offset_x != 0,
        "set_span(False) com trava ON: arrastar mexe na config individual da tela")
    chk(adj_default(w, "D1") and adj_default(w, "D2"),
        "set_span(False) com trava ON: span_adj intacto")


def atalhos_L(w):
    return [a for a in w.findChildren(QAction) if a.shortcut().toString() == "L"]


def t_atalho_L():
    w = nova_janela(False, False)
    sc = atalhos_L(w)
    chk(len(sc) == 1, f"atalho L registrado ({len(sc)} encontrado)")
    if not sc:
        return
    sc[0].trigger()
    chk(not w.span_lock, "atalho L no individual: nao liga a trava")
    w.set_span(True)
    sc[0].trigger()
    chk(w.span_lock is True, "atalho L no estendido: liga a trava")
    sc[0].trigger()
    chk(w.span_lock is False, "atalho L no estendido: desliga a trava")


def t_sliders():
    w = nova_janela(True, True)
    p = w.panel
    todos = [p.s_scale, p.s_x, p.s_y, p.s_rot, p.s_ph, p.s_pv, p.c_fh, p.c_fv]
    chk(not any(x.isEnabled() for x in todos), "trava ON no estendido: sliders da imagem toda desabilitados")
    p.set_target("t", "s", w.span_cfg, True, w.active_adj())
    chk(not any(x.isEnabled() for x in todos), "trava ON: continua desabilitado apos set_target")
    w.set_lock(False)
    chk(all(x.isEnabled() for x in todos), "trava OFF: sliders reabilitados")


def t_persistencia():
    w = nova_janela(True, True)
    w._commit()
    d = json.loads(M.CONFIG_FILE.read_text(encoding="utf-8"))
    chk(d.get("span_lock") is True, "config.json grava span_lock true")
    w2 = M.MainWindow()
    _JANELAS.append(w2)
    chk(w2.span_lock is True, "recarregar MainWindow: span_lock True")
    chk(w2.btn_lock.isChecked(), "recarregar MainWindow: botao trava marcado")
    for valor, nome in (("sim", "'sim'"), (1, "1")):
        d["span_lock"] = valor
        M.CONFIG_FILE.write_text(json.dumps(d), encoding="utf-8")
        w3 = M.MainWindow()
        _JANELAS.append(w3)
        chk(w3.span_lock is False, f"JSON span_lock={nome} vira False")


def t_desfazer_e_perfil():
    # desfazer nao liga/desliga a trava (snapshot nao tem span_lock)
    w = nova_janela(True, True)
    w._commit()                      # estado S1 (trava ON)
    w.set_lock(False)
    w.span_cfg.scale = 150.0
    w._commit()                      # estado S2 (trava OFF)
    chk("span_lock" not in json.loads(w._snapshot()), "snapshot do desfazer NAO tem span_lock")
    w.undo()
    chk(w.span_cfg.scale == 100.0, "desfazer volta a escala (S1)")
    chk(w.span_lock is False, "desfazer NAO religa a trava (continua OFF)")

    w = nova_janela(True, True)
    w._commit()
    w.span_cfg.scale = 150.0
    w._commit()
    w.undo()
    chk(w.span_lock is True, "desfazer NAO desliga a trava (continua ON)")

    # perfil: nao leva a trava e carregar nao muda a trava
    w = nova_janela(True, True)
    chk("span_lock" not in w._to_dict(False), "perfil (with_recents=False) NAO leva span_lock")
    w._from_dict({"span_mode": True, "span_lock": False}, with_recents=False)
    chk(w.span_lock is True, "carregar perfil com span_lock False NAO desliga a trava")


def t_paint():
    w = nova_janela(True, True)
    img = QImage(1000, 600, QImage.Format.Format_ARGB32)
    try:
        w.canvas.render(img)
        chk(True, "paintEvent com trava ON renderiza sem excecao")
    except Exception as e:  # noqa: BLE001
        chk(False, "paintEvent com trava ON renderiza sem excecao", repr(e))


def t_layout():
    for W, H in ((1000, 700), (1380, 820)):
        w = nova_janela(True, True)
        w.resize(W, H)
        w.show()
        app.processEvents()
        b = w.btn_lock
        chk(b.isVisibleTo(w), f"{W}x{H}: botao trava visivel na barra")
        par = b.parentWidget()
        spacing = par.layout().spacing() if par.layout() else 6
        vis = [c for c in par.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
               if c.isVisibleTo(par)]
        soma = sum(c.sizeHint().width() for c in vis) + spacing * max(0, len(vis) - 1)
        chk(soma <= w.width(), f"{W}x{H}: soma dos widgets da barra ({soma}) <= largura da janela ({w.width()})",
            f"soma={soma} janela={w.width()}")
        estoura = [c.objectName() or c.__class__.__name__ for c in vis
                   if c.mapTo(w, QPoint(0, 0)).x() + c.width() > w.width()]
        chk(not estoura, f"{W}x{H}: nenhum widget da barra passa da borda", str(estoura))
        apertados = [getattr(c, "text", lambda: "")() or c.objectName() for c in vis
                     if isinstance(c, type(b)) and c.width() < c.minimumSizeHint().width()]
        chk(not apertados, f"{W}x{H}: nenhum botao da barra cortado (largura < minimo)", str(apertados))
        w.hide()


def t_titulo():
    w = nova_janela()
    chk(re.fullmatch(r"\d+\.\d+\.\d+", M.APP_VERSAO) is not None, f"APP_VERSAO no formato x.y.z ({M.APP_VERSAO!r})")
    chk(M.APP_VERSAO in w.windowTitle(), f"titulo contem APP_VERSAO ({w.windowTitle()!r})")


def grava_log():
    versao = hashlib.sha1((PROJ / "main.py").read_bytes()).hexdigest()[:8].upper()
    n_ok, n_f = len(ok_list), len(falhas)
    nao = [
        "NAO-TESTADO: cadeado desenhado e cores da trava (aparencia real, sem tela)",
        "NAO-TESTADO: janela real na tela / DPI / fonte do Windows (show so offscreen)",
        "NAO-TESTADO: mouse, roda e teclado reais do Windows (eventos sinteticos entregues direto)",
        "NAO-TESTADO: QSystemTrayIcon real e apply()/set_windows_wallpaper_span (proibido)",
        "NAO-TESTADO: detect_monitors real (2 telas fixas no teste)",
    ]
    reg = {
        "data": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "programa": "main.py",
        "suite": "teste_trava_qt.py",
        "versao_sha1": versao,
        "motivo": os.environ.get("MOTIVO_TESTE", "trava individual 1.3.0"),
        "veredito": "OK" if n_f == 0 else "FALHA",
        "testes_ok": n_ok,
        "falhas": falhas,
        "resultado": f"RESULTADO: {n_ok} ok, {n_f} falha(s) de {n_ok + n_f}",
        "interface": "OFFSCREEN (Qt real, show() offscreen, eventos sinteticos)",
        "nao_testado": nao,
        "tempo_s": round(time.time() - T0, 1),
    }
    log = PASTA_TESTES / "logs" / "execucoes.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    return reg


if __name__ == "__main__":
    for nome, fn in (("1 trava OFF", t_trava_off), ("2 trava ON gestos", t_trava_on),
                     ("3 troca de tela", t_troca_de_tela), ("4 botao visivel", t_botao_visivel),
                     ("5 set_span(False)", t_set_span_false), ("6 atalho L", t_atalho_L),
                     ("7 sliders", t_sliders), ("8 persistencia", t_persistencia),
                     ("9 desfazer/perfil", t_desfazer_e_perfil), ("10 paint", t_paint),
                     ("11 layout", t_layout), ("12 titulo", t_titulo)):
        roda(nome, fn)
    for n in nao_testado:
        print(n)
    reg = grava_log()
    print(reg["resultado"])
    print("VEREDITO:", reg["veredito"])
    sys.exit(0 if not falhas else 1)
