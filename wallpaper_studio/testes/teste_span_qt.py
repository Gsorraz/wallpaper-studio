# Testes do ajuste por tela no modo estendido (span_adj) com PySide6 REAL, offscreen.
# NAO mostra janela (sem show()), NAO cria tray (QSystemTrayIcon trocado por falso), NAO toca mouse
# ou teclado de verdade (eventos sao objetos criados e entregues direto aos metodos), NAO aplica
# papel de parede, NAO le/escreve o APPDATA real (pasta temporaria), NAO le monitores reais
# (detect_monitors trocado por 2 telas fixas).
import os
import sys
import time
import json
import hashlib
import tempfile
import traceback
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ws_appdata_span_")
PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
sys.path.insert(0, str(PROJ))
T0 = time.time()

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent, QWheelEvent, QPainter
from PySide6.QtWidgets import QApplication

import main as M  # noqa: E402

app = QApplication.instance() or QApplication(["teste_span"])

# Qt offscreen nao enumera as fontes do Windows: carrega as Segoe para medir como no PC real
from PySide6.QtGui import QFontDatabase as _QFD
for _f in ("segoeui.ttf", "segoeuib.ttf", "SegoeIcons.ttf", "segmdl2.ttf", "seguisym.ttf", "seguiemj.ttf"):
    _fp = "C:/Windows/Fonts/" + _f
    if os.path.exists(_fp):
        _QFD.addApplicationFont(_fp)

ok_list, falhas, nao_testado = [], [], []
TMP = Path(tempfile.mkdtemp(prefix="ws_span_"))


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
    # Duas telas lado a lado, 200x100 cada (duas telas 200x100 em escala 1).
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


def rgb(img, x, y):
    c = QColor.fromRgba(img.pixel(x, y))
    return (c.red(), c.green(), c.blue())


def perto(a, b, tol=6):
    return max(abs(a[i] - b[i]) for i in range(3)) <= tol


def png_metade(nome):
    """400x100: esquerda (x<200) vermelha, direita (x>=200) azul."""
    im = QImage(400, 100, QImage.Format.Format_RGB32)
    for x in range(400):
        c = QColor("#ff0000") if x < 200 else QColor("#0000ff")
        for y in range(100):
            im.setPixelColor(x, y, c)
    caminho = TMP / nome
    im.save(str(caminho), "PNG")
    return str(caminho)


CAM = png_metade("metade.png")


_JANELAS = []


def nova_janela():
    """Janela NOVA sem show(), com config temporaria zerada e as 2 telas fixas."""
    if M.CONFIG_FILE.exists():
        M.CONFIG_FILE.unlink()
    w = M.MainWindow()
    _JANELAS.append(w)
    w.span_cfg = M.WallCfg(image=CAM, mode="stretch")
    w.canvas.resize(1000, 600)
    return w


# ─── 1. round-trip / saneamento de span_adj ─────────────────────────────────
def t_dict_span_adj():
    chk(str(M.DATA_DIR).startswith(tempfile.gettempdir()) or "ws_appdata_span_" in str(M.DATA_DIR),
        "DATA_DIR isolado (pasta temporaria)", M.DATA_DIR)
    w = nova_janela()
    chk(w._to_dict()["span_adj"] == {}, "span_adj vazio nao grava nada")
    w.span_adj["D1"] = M.SpanAdj()
    chk("D1" not in w._to_dict()["span_adj"], "SpanAdj padrao (0,0,100) nao e gravado")
    w.span_adj["D1"] = M.SpanAdj(offset_x=12.5, offset_y=-3.0, scale=150)   # 150 int de proposito
    d = w._to_dict()
    chk(d["span_adj"] == {"D1": {"offset_x": 12.5, "offset_y": -3.0, "scale": 150.0}},
        "span_adj gravado com numeros", d["span_adj"])
    chk(type(d["span_adj"]["D1"]["scale"]) is float, "numero gravado como float (snapshot estavel)")
    w2 = nova_janela()
    w2._from_dict(json.loads(json.dumps(d, sort_keys=True)))
    chk(w2.span_adj["D1"].key() == (12.5, -3.0, 150.0), "round-trip restaura span_adj",
        w2.span_adj)
    chk(w2._snapshot() == w._snapshot(), "snapshot igual depois do round-trip")
    w3 = nova_janela()
    w3._from_dict({})
    chk(w3.span_adj == {}, "config sem span_adj = sem ajuste por tela")


def t_saneamento_span_adj():
    w = nova_janela()
    w._from_dict({"span_adj": {"D1": {"offset_x": "abc", "offset_y": True, "scale": None}}})
    chk(w.span_adj["D1"].is_default(), "span_adj com tipo errado (texto/bool/null) -> padrao")
    w._from_dict(json.loads('{"span_adj": {"D1": {"scale": NaN, "offset_x": Infinity}}}'))
    chk(w.span_adj["D1"].is_default(), "span_adj com NaN/Infinity -> padrao")
    w._from_dict({"span_adj": {"D1": {"offset_x": 9999, "offset_y": -999, "scale": 9999}}})
    chk(w.span_adj["D1"].key() == (200.0, -200.0, 500.0), "span_adj fora da faixa e limitado",
        w.span_adj["D1"].key())
    w._from_dict({"span_adj": {"D1": {"scale": 5}}})
    chk(w.span_adj["D1"].key() == (0.0, 0.0, 10.0), "escala abaixo de 10 vai para 10",
        w.span_adj["D1"].key())
    w._from_dict({"span_adj": [1, 2]})
    chk(w.span_adj == {}, "span_adj que nao e dict e ignorado")
    w._from_dict({"span_adj": {"D1": 5, "D2": None, "D3": "x"}})
    chk(all(a.is_default() for a in w.span_adj.values()) and len(w.span_adj) == 3,
        "valores que nao sao dict viram padrao, sem excecao", w.span_adj)
    w._from_dict({"span_adj": {"D1": {"scale": 120, "offset_x": 0}}})
    chk(w.span_adj["D1"].key() == (0.0, 0.0, 120.0), "int valido vira float",
        w.span_adj["D1"].key())


def t_undo_snapshot():
    w = nova_janela()
    w.span_adj = {"D1": M.SpanAdj(10.0, 0.0, 120.0)}
    w._commit()
    snap_a = w._snapshot()
    n = len(w.history)
    w._commit()
    chk(len(w.history) == n, "commit sem mudanca nao duplica historico (span_adj)")
    w.span_adj["D1"].scale = 80.0
    w._commit()
    w.undo()
    chk(w.span_adj["D1"].key() == (10.0, 0.0, 120.0), "desfazer restaura span_adj da tela",
        w.span_adj)
    chk(w._snapshot() == snap_a, "snapshot depois do desfazer igual ao de antes")
    cfg_arq = json.loads(M.CONFIG_FILE.read_text(encoding="utf-8"))
    chk(cfg_arq["span_adj"] == {"D1": {"offset_x": 10.0, "offset_y": 0.0, "scale": 120.0}},
        "desfazer tambem regrava o config.json com span_adj", cfg_arq.get("span_adj"))


# ─── 2. build_composite com ajuste diferente por tela (pixels) ──────────────
def t_composite_por_tela():
    mons = fake_monitors()
    store = M.ImageStore()
    cfg = M.WallCfg(image=CAM, mode="stretch")
    base = M.build_composite(mons, {}, True, cfg, store, None)
    chk(base.width() == 400 and base.height() == 100, "composite 400x100 sem ajuste")
    chk(perto(rgb(base, 250, 50), (0, 0, 255)), "sem ajuste: x=250 e azul", rgb(base, 250, 50))

    c2 = M.build_composite(mons, {}, True, cfg, store, {"D2": M.SpanAdj(50.0, 0.0, 100.0)})
    # offset +50% da tela 2 (= +100px): x=250 mostra o pedaco vermelho (img x=150)
    chk(perto(rgb(c2, 250, 50), (255, 0, 0)), "ajuste so na tela 2: x=250 agora e vermelho",
        rgb(c2, 250, 50))
    chk(perto(rgb(c2, 350, 50), (0, 0, 255)), "ajuste so na tela 2: x=350 continua azul",
        rgb(c2, 350, 50))
    iguais_d1 = all(perto(rgb(base, x, y), rgb(c2, x, y)) for x in range(0, 200, 5)
                    for y in range(0, 100, 5))
    chk(iguais_d1, "tela 1 (sem ajuste) pixel a pixel igual ao composite sem ajuste")
    mudou_d2 = sum(not perto(rgb(base, x, y), rgb(c2, x, y)) for x in range(200, 400, 5)
                   for y in range(0, 100, 5))
    chk(mudou_d2 > 0, "tela 2 com offset muda pixels", mudou_d2)

    c3 = M.build_composite(mons, {}, True, cfg, store, {"D1": M.SpanAdj(0.0, 0.0, 50.0)})
    iguais_d2 = all(perto(rgb(base, x, y), rgb(c3, x, y)) for x in range(200, 400, 5)
                    for y in range(0, 100, 5))
    chk(iguais_d2, "escala 50% so na tela 1: tela 2 igual ao composite sem ajuste")
    mudou_d1 = sum(not perto(rgb(base, x, y), rgb(c3, x, y)) for x in range(0, 200, 5)
                   for y in range(0, 100, 5))
    chk(mudou_d1 > 0, "escala 50% na tela 1 muda pixels da tela 1", mudou_d1)


# ─── 3. _render_part (previa) == recorte do build_composite (escala 1) ─────
def t_render_part():
    w = nova_janela()
    w.span_mode = True
    w.span_adj = {"D2": M.SpanAdj(30.0, -10.0, 140.0)}
    minx, miny, bw, bh = M.virtual_bbox(w.monitors)
    bbox = QRectF(0, 0, bw, bh)

    def confere(rotulo):
        comp = M.build_composite(w.monitors, w.cfgs, True, w.span_cfg, w.store, w.span_adj)
        for m in w.monitors:
            r = QRectF(m.x - minx, m.y - miny, m.w, m.h)
            adj = w.span_adj.get(m.device) or M.SpanAdj()
            pm = w.canvas._render_part(m.device, w.span_cfg, adj, bbox, r, 1.0)
            img = pm.toImage()
            chk(img.width() == m.w and img.height() == m.h,
                f"previa {m.device} {rotulo}: tamanho = tela", (img.width(), img.height()))
            maxd = 0
            for x in range(0, m.w, 3):
                for y in range(0, m.h, 3):
                    a = rgb(img, x, y)
                    b = rgb(comp, int(r.x()) + x, int(r.y()) + y)
                    maxd = max(maxd, max(abs(a[i] - b[i]) for i in range(3)))
            chk(maxd <= 6, f"previa {m.device} {rotulo} == recorte do build_composite",
                f"diferenca maxima por canal={maxd}")

    confere("com ajuste na tela 2")
    w.span_adj["D2"].scale = 60.0          # muda o ajuste: cache nao pode devolver a imagem antiga
    confere("apos mudar ajuste (cache)")


# ─── 4. largura do painel: SliderRow nao pode puxar o painel ───────────────
def t_largura_painel():
    sr = M.SliderRow("Posição horizontal", -200, 200, 0, " %", 1, 0.5)
    sr_long = M.SliderRow("Texto muito muito longo para o rotulo da linha " * 4, 10, 500, 100, " %")
    w1, w2 = sr.minimumSizeHint().width(), sr_long.minimumSizeHint().width()
    print(f"medida: SliderRow.minimumSizeHint().width() = {w1} (rotulo longo: {w2})", flush=True)
    chk(w1 <= 200, "SliderRow.minimumSizeHint().width() <= 200", w1)
    chk(w2 <= 200, "SliderRow com rotulo longo tambem <= 200 (rotulo Ignored)", w2)
    painel = M.PropertiesPanel(M.ImageStore())
    wp = painel.minimumSizeHint().width()
    print(f"medida: PropertiesPanel.minimumSizeHint().width() = {wp}", flush=True)
    chk(wp <= 520, "PropertiesPanel.minimumSizeHint().width() <= 520 (faixa do painel)", wp)


# ─── 5. interacao com Alt no modo estendido (sem show, eventos entregues direto) ─
def t_alt_interacao():
    w = nova_janela()
    canvas = w.canvas
    w.set_span(True)
    rects, _, _ = canvas.layout_rects()
    c0, c1 = rects[0].center(), rects[1].center()
    w.select(0)
    sc = lambda: w.span_cfg.scale  # noqa: E731

    # Alt + roda: so a tela 1
    ev = QWheelEvent(c0, c0, QPoint(0, 0), QPoint(0, 120), Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.AltModifier, Qt.ScrollPhase.NoScrollPhase, False)
    canvas.wheelEvent(ev)
    chk("D1" in w.span_adj and w.span_adj["D1"].scale > 100,
        "Alt+roda na tela 1 muda escala so da tela 1", w.span_adj)
    chk(sc() == 100.0 and w.cfgs["D1"].scale == 100.0,
        "Alt+roda NAO muda a imagem toda nem a config da tela", (sc(), w.cfgs["D1"].scale))
    chk("D2" not in w.span_adj, "Alt+roda nao cria ajuste na tela 2")

    # Alt + seta: so a tela 1
    canvas.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right,
                                   Qt.KeyboardModifier.AltModifier))
    chk(w.span_adj["D1"].offset_x == 0.5, "Alt+seta direita: offset_x da tela 1 = 0.5",
        w.span_adj["D1"].offset_x)
    chk(w.span_cfg.offset_x == 0.0, "Alt+seta NAO mexe no offset da imagem toda")

    # Alt + arrastar na tela 2 (press -> move com Alt -> release)
    w.select(0)
    canvas.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, c1, c1,
                                       Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                       Qt.KeyboardModifier.NoModifier))
    chk(w.selected == 1, "clique na tela 2 seleciona a tela 2", w.selected)
    dx = rects[1].width() / 10.0            # 10% da largura da tela 2
    p2 = QPointF(c1.x() + dx, c1.y())
    canvas.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, p2, p2, Qt.MouseButton.NoButton,
                                      Qt.MouseButton.LeftButton, Qt.KeyboardModifier.AltModifier))
    canvas.mouseReleaseEvent(QMouseEvent(QEvent.Type.MouseButtonRelease, p2, p2,
                                         Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                                         Qt.KeyboardModifier.NoModifier))
    chk(abs(w.span_adj["D2"].offset_x - 10.0) < 0.2,
        "Alt+arrastar na tela 2 move so a tela 2 (~10%)", w.span_adj["D2"].offset_x)
    chk(w.span_adj["D1"].offset_x == 0.5, "Alt+arrastar na tela 2 nao mexe na tela 1",
        w.span_adj["D1"].offset_x)
    chk(w.span_cfg.offset_x == 0.0, "Alt+arrastar nao mexe no offset da imagem toda")

    # Arrastar SEM Alt: move a imagem toda e nao a tela
    antes = w.span_adj["D2"].key()
    canvas.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, c1, c1,
                                       Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                       Qt.KeyboardModifier.NoModifier))
    canvas.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, p2, p2, Qt.MouseButton.NoButton,
                                      Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    canvas.mouseReleaseEvent(QMouseEvent(QEvent.Type.MouseButtonRelease, p2, p2,
                                         Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                                         Qt.KeyboardModifier.NoModifier))
    chk(w.span_adj["D2"].key() == antes, "arrastar sem Alt nao muda o ajuste da tela 2")
    chk(w.span_cfg.offset_x > 0, "arrastar sem Alt move a imagem toda", w.span_cfg.offset_x)

    # Alt + R e Alt + '+': so a tela escolhida
    w.select(1)
    canvas.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Plus,
                                   Qt.KeyboardModifier.AltModifier))
    chk(w.span_adj["D2"].scale == 101.0, "Alt+'+' na tela 2 = +1 (passo fino)",
        w.span_adj["D2"].scale)
    canvas.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_R,
                                   Qt.KeyboardModifier.AltModifier))
    chk(w.span_adj["D2"].is_default(), "Alt+R zera so a tela 2", w.span_adj["D2"].key())
    chk(w.span_adj["D1"].offset_x == 0.5, "Alt+R na tela 2 nao zera a tela 1")

    # Tab troca de tela tambem no estendido
    w.select(0)
    canvas.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Tab,
                                   Qt.KeyboardModifier.NoModifier))
    chk(w.selected == 1, "Tab troca de tela no modo estendido", w.selected)

    # Pintura (paintEvent) no modo estendido e no individual: nao pode lancar excecao
    w.select(0)
    img = QImage(1000, 600, QImage.Format.Format_RGB32)
    try:
        canvas.render(img)
        chk(True, "paintEvent estendido roda sem excecao (render offscreen, sem show)")
    except Exception as e:
        chk(False, "paintEvent estendido roda sem excecao", repr(e))
    w.set_span(False)
    canvas.render(img)
    chk(True, "paintEvent individual roda sem excecao")

    # Alt no modo individual NAO usa span_adj (vai para a config da tela)
    w.set_span(False)
    n_adj = dict(w.span_adj)
    canvas.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right,
                                   Qt.KeyboardModifier.AltModifier))
    chk(w.span_adj == n_adj, "Alt+seta no modo individual nao mexe no span_adj")
    chk(w.cfgs["D1"].offset_x == 0.5 or w.cfgs[w.monitors[w.selected].device].offset_x == 0.5,
        "Alt+seta no modo individual muda a config da tela (sem Alt=igual)")
    w.set_span(True)

    # Persistencia depois das edicoes com Alt
    w._commit()
    d = json.loads(M.CONFIG_FILE.read_text(encoding="utf-8"))
    chk("D1" in d["span_adj"] and "D2" not in d["span_adj"],
        "config gravado so com a tela que tem ajuste", d.get("span_adj"))


def main():
    roda("span_adj dict (round-trip)", t_dict_span_adj)
    roda("span_adj saneamento", t_saneamento_span_adj)
    roda("span_adj undo/snapshot", t_undo_snapshot)
    roda("build_composite por tela", t_composite_por_tela)
    roda("previa _render_part", t_render_part)
    roda("largura do painel", t_largura_painel)
    roda("interacao Alt (canvas)", t_alt_interacao)
    nao_testado.extend([
        "NAO-TESTADO: aparencia real (borda grossa so na tela escolhida, cores, DPI) - sem show()",
        "NAO-TESTADO: mouse/teclado reais do Windows (eventos entregues direto aos metodos)",
        "NAO-TESTADO: QSystemTrayIcon real (substituido por falso de proposito)",
        "NAO-TESTADO: apply() / set_windows_wallpaper_span (registro/SPI) - proibido",
        "NAO-TESTADO: detect_monitors real (2 telas fixas no teste)",
        "NAO-TESTADO: barra de rolagem do painel (ScrollBarAlwaysOff) - nao inspecionada",
    ])
    total = len(ok_list) + len(falhas)
    res = f"RESULTADO: {len(ok_list)} ok, {len(falhas)} falha(s) de {total}"
    for n in nao_testado:
        print(n, flush=True)
    print(res, flush=True)
    versao = hashlib.sha1((PROJ / "main.py").read_bytes()).hexdigest()[:8].upper()
    veredito = "FALHA" if falhas or total == 0 else "OK"
    reg = {
        "data": time.strftime("%Y-%m-%d %H:%M:%S"),
        "programa": "main.py",
        "suite": "teste_span_qt.py",
        "versao_sha1": versao,
        "motivo": os.environ.get("MOTIVO_TESTE", "span_adj por tela + Alt no canvas"),
        "veredito": veredito,
        "testes_ok": len(ok_list),
        "falhas": falhas,
        "resultado": res,
        "interface": "OFFSCREEN (Qt real, sem janela, sem tray, sem mouse de verdade)",
        "nao_testado": nao_testado,
        "tempo_s": round(time.time() - T0, 1),
    }
    logs = PASTA_TESTES / "logs"
    logs.mkdir(exist_ok=True)
    with open(logs / "execucoes.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    return 0 if veredito == "OK" else 1


def _fechar_janelas():
    """Fecha e destroi cada MainWindow criada (nunca mostrada) antes de sair; sem isso o
    encerramento do processo dava access violation (exit 139)."""
    from PySide6.QtCore import QCoreApplication, QEvent
    for w in _JANELAS:
        try:
            w._save_timer.stop()
            w._redetect_timer.stop()
            w.close()
            w.deleteLater()
        except Exception as e:  # noqa: BLE001
            print("aviso ao fechar janela:", e)
    _JANELAS.clear()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


if __name__ == "__main__":
    _rc = main()
    _fechar_janelas()
    sys.stdout.flush()
    try:        # encerra sem o descarregamento das DLLs do Qt (access violation no fim do interpretador)
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k32.TerminateProcess(k32.GetCurrentProcess(), int(_rc or 0))
    finally:
        os._exit(int(_rc or 0))
