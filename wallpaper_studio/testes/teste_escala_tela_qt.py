# Testes da ESCALA POR TELA com a trava ligada (main.py 1.3.1), PySide6 REAL, offscreen.
# Corrige a UX da 1.3.1: "Bloqueado pela trava" (lockNote), s_scale desabilitado com trava ON,
# e a_scale (escala da tela escolhida, SpanAdj.scale) funcionando com trava ON e OFF.
# NAO mostra janela na tela (show() so offscreen), NAO cria tray, NAO toca mouse,
# NAO aplica papel de parede, APPDATA temporario, 2 telas falsas.
import re
import os
import sys
import time
import json
import tempfile
import traceback
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ws_appdata_escala_")
PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
sys.path.insert(0, str(PROJ))
T0 = time.time()

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

import main as M  # noqa: E402

app = QApplication.instance() or QApplication(["teste_escala"])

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
    # Duas telas lado a lado, 200x100 cada (virtual 400x100).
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
    w.select(0)
    return w


def cfg_json(w):
    return json.dumps(asdict(w.span_cfg), sort_keys=True)


def _ajuste_aba(w):
    """Aba Ajuste ativa e janela mostrada offscreen (para medir visibilidade)."""
    w.panel.set_tab(1)
    w.show()
    app.processEvents()


# (1) mover a escala da tela escolhida muda SO o SpanAdj daquela tela
def t_slider_muda_so_a_tela():
    w = nova_janela(True, False)
    antes = cfg_json(w)
    w.panel.a_scale.slider.setValue(150)
    app.processEvents()
    chk(w.active_adj() is not None and w.active_adj().scale == 150,
        "(1) slider a_scale=150 -> active_adj().scale == 150",
        f"scale={getattr(w.active_adj(), 'scale', None)}")
    chk(w.span_adj["D1"].scale == 150, "(1) span_adj['D1'].scale == 150 (tela escolhida)")
    chk(cfg_json(w) == antes, "(1) span_cfg inalterado ao mexer a_scale")
    chk("D2" not in w.span_adj, "(1) outras telas (D2) sem span_adj", str(list(w.span_adj)))


# (2) spinbox e limites (clamp 10..500)
def t_spin_limites():
    w = nova_janela(True, False)
    for v, esp in ((60, 60), (10, 10), (500, 500), (5, 10), (900, 500)):
        w.panel.a_scale.spin.setValue(v)
        app.processEvents()
        got = w.active_adj().scale
        chk(got == esp, f"(2) spin a_scale={v} -> scale {esp}", f"scale={got}")


# (3) a_scale habilitado/visivel com trava OFF e ON (aba Ajuste ativa)
def t_a_scale_visivel():
    for lock in (False, True):
        w = nova_janela(True, lock)
        _ajuste_aba(w)
        rot = f"trava {'ON' if lock else 'OFF'}"
        chk(w.panel.a_scale.isEnabled(), f"(3) {rot}: a_scale habilitado")
        chk(w.panel.a_scale.isVisibleTo(w.panel), f"(3) {rot}: a_scale visivel")
        chk(w.panel.adj_box.isVisibleTo(w.panel), f"(3) {rot}: bloco de ajuste visivel")
        w.hide()


# (4) lockNote e s_scale conforme a trava
def t_lock_note_e_s_scale():
    w = nova_janela(True, True)
    _ajuste_aba(w)
    p = w.panel
    chk(p.lock_note.isVisibleTo(p), "(4) trava ON: lock_note visivel")
    chk("Trava ligada" in p.lock_note.text(), "(4) trava ON: texto do lock_note",
        p.lock_note.text())
    chk(not p.s_scale.isEnabled(), "(4) trava ON: s_scale desabilitado")
    chk(p.adj_box.isEnabled(), "(4) trava ON: adj_box habilitado")
    chk(p.a_scale.isEnabled(), "(4) trava ON: a_scale habilitado")
    w.hide()

    w = nova_janela(True, False)
    _ajuste_aba(w)
    p = w.panel
    chk(not p.lock_note.isVisibleTo(p), "(4) trava OFF: lock_note oculto")
    chk(p.s_scale.isEnabled(), "(4) trava OFF: s_scale habilitado")
    w.hide()


# (5) modo individual: lock_note oculto e s_scale habilitado mesmo com trava ligada
def t_individual_com_trava():
    w = nova_janela(True, True)
    chk(w.span_lock is True, "(5) pre: span_lock True no estendido", str(w.span_lock))
    w.set_span(False)
    app.processEvents()
    _ajuste_aba(w)
    chk(w.span_lock is True, "(5) individual: span_lock continua True", str(w.span_lock))
    chk(not w.panel.lock_note.isVisibleTo(w.panel), "(5) individual + trava: lock_note oculto")
    chk(w.panel.s_scale.isEnabled(), "(5) individual + trava: s_scale habilitado")
    w.hide()


# (6) trocar a tela escolhida mostra a escala daquela tela
def t_troca_tela_mostra_escala():
    w = nova_janela(True, True)
    w.select(0)
    w.panel.a_scale.slider.setValue(150)
    app.processEvents()
    w.select(1)
    app.processEvents()
    chk(w.panel.a_scale.value() == 100, "(6) tela 2 selecionada: a_scale mostra 100 (padrao)",
        str(w.panel.a_scale.value()))
    w.panel.a_scale.slider.setValue(70)
    app.processEvents()
    chk(w.span_adj["D2"].scale == 70, "(6) span_adj['D2'].scale == 70", str(w.span_adj["D2"].scale))
    w.select(0)
    app.processEvents()
    chk(w.panel.a_scale.value() == 150, "(6) volta a tela 1: a_scale mostra 150",
        str(w.panel.a_scale.value()))
    w.select(1)
    app.processEvents()
    chk(w.panel.a_scale.value() == 70, "(6) volta a tela 2: a_scale mostra 70",
        str(w.panel.a_scale.value()))


def _png_sintetico(caminho):
    """Imagem 400x100 colorida (gradiente em x e y) para medir pixels de cada tela."""
    img = QImage(400, 100, QImage.Format.Format_RGB32)
    p = QPainter(img)
    for x in range(0, 400, 4):
        p.fillRect(x, 0, 4, 100, QColor(x % 256, (255 - x) % 256, 128))
    p.end()
    img.save(caminho, "PNG")
    return caminho


def _diff_regiao(a: QImage, b: QImage, x0, x1):
    n = 0
    for y in range(0, a.height(), 5):
        for x in range(x0, x1, 5):
            if a.pixel(x, y) != b.pixel(x, y):
                n += 1
    return n


# (7) build_composite: escala da tela 2 altera so a tela 2
def t_composite_pixels():
    w = nova_janela(True, True)
    caminho = _png_sintetico(os.path.join(tempfile.mkdtemp(prefix="ws_img_"), "sint.png"))
    w.span_cfg.image = caminho
    st = M.ImageStore()
    base = M.build_composite(w.monitors, w.cfgs, True, w.span_cfg, st, {})
    com = M.build_composite(w.monitors, w.cfgs, True, w.span_cfg, st,
                            {"D2": M.SpanAdj(scale=50.0)})
    chk(base.width() == 400 and base.height() == 100, "(7) composto 400x100",
        f"{base.width()}x{base.height()}")
    d1 = _diff_regiao(base, com, 0, 200)
    d2 = _diff_regiao(base, com, 200, 400)
    chk(d1 == 0, "(7) escala da tela 2 NAO altera pixels da tela 1", f"pixels diferentes={d1}")
    chk(d2 > 0, "(7) escala da tela 2 ALTERA pixels da tela 2", f"pixels diferentes={d2}")


# (8) estilo: s_scale desabilitado e regras :disabled / #lockNote no STYLE
def t_estilo():
    w = nova_janela(True, True)
    chk(not w.panel.s_scale.isEnabled(), "(8) s_scale.isEnabled() False com trava ON")
    chk(":disabled" in M.STYLE, "(8) STYLE contem ':disabled'")
    chk("#lockNote" in M.STYLE, "(8) STYLE contem '#lockNote'")
    chk(re.fullmatch(r"\d+\.\d+\.\d+", M.APP_VERSAO) is not None, f"(8) APP_VERSAO no formato x.y.z ({M.APP_VERSAO!r})")


def grava_log():
    import hashlib
    versao = hashlib.sha1((PROJ / "main.py").read_bytes()).hexdigest()[:8].upper()
    n_ok, n_f = len(ok_list), len(falhas)
    nao = [
        "NAO-TESTADO: aparencia real do bloco bloqueado (cores/cadeado na tela, DPI, fonte do Windows)",
        "NAO-TESTADO: mouse/roda/teclado reais; arrasto de escala com gesto (so setValue/slider)",
        "NAO-TESTADO: papel de parede real e tela real (proibido; so composite em QImage)",
    ]
    reg = {
        "data": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "programa": "main.py",
        "suite": "teste_escala_tela_qt.py",
        "versao_sha1": versao,
        "motivo": os.environ.get("MOTIVO_TESTE", "escala por tela com trava 1.3.1"),
        "veredito": "OK" if n_f == 0 else "FALHA",
        "testes_ok": n_ok,
        "falhas": falhas,
        "resultado": f"RESULTADO: {n_ok} ok, {n_f} falha(s) de {n_ok + n_f}",
        "interface": "OFFSCREEN (Qt real, show() offscreen, sinais sinteticos)",
        "nao_testado": nao,
        "tempo_s": round(time.time() - T0, 1),
    }
    log = PASTA_TESTES / "logs" / "execucoes.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    return reg


if __name__ == "__main__":
    for nome, fn in (("1 slider escala tela", t_slider_muda_so_a_tela),
                     ("2 spin e limites", t_spin_limites),
                     ("3 a_scale visivel", t_a_scale_visivel),
                     ("4 lockNote e s_scale", t_lock_note_e_s_scale),
                     ("5 individual com trava", t_individual_com_trava),
                     ("6 troca de tela", t_troca_tela_mostra_escala),
                     ("7 composite pixels", t_composite_pixels),
                     ("8 estilo", t_estilo)):
        roda(nome, fn)
    for n in nao_testado:
        print(n)
    reg = grava_log()
    print(reg["resultado"])
    print("VEREDITO:", reg["veredito"])
    sys.exit(0 if not falhas else 1)
