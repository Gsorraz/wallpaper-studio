"""Teste de ABAS / RODA / ADJ (Qt REAL, offscreen) para main.py 1.2.0.

Confere:
 1) roda do mouse SEM foco nos NoWheelSlider/NoWheelSpin/NoWheelCombo nao muda valor e evento fica ignorado;
    COM foco muda valor (evento entregue direto com QApplication.sendEvent, sem mouse real).
 2) set_tab(i) muda stack.currentIndex e so o botao da aba ativa fica checked; clique sintetico no botao
    (b.click(), sem mouse real) tambem troca a aba.
 3) janela 1000x500: aba Ajuste tem barra vertical (maximum > 0); com a aba rolada ao fim, cabecalho
    (labels fora do stack) e botoes de aba continuam dentro da geometria do painel.
 4) adj_box so visivel no modo estendido (span).
 5) titulo da janela contem "1.2.0".
Seguranca: QT_QPA_PLATFORM=offscreen, APPDATA temporario, sem tray real, sem mouse, sem apply/registro.
"""
import os
import sys
import time
import json
import hashlib
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ws_appdata_abas_")

PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
sys.path.insert(0, str(PROJ))

from PySide6.QtCore import QPoint, QPointF, Qt, QCoreApplication  # noqa: E402
from PySide6.QtGui import QColor, QImage, QWheelEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QWidget  # noqa: E402

import main as M  # noqa: E402

app = QApplication.instance() or QApplication(["teste_abas"])

# Qt offscreen nao enumera as fontes do Windows: carrega as Segoe para medir como no PC real
from PySide6.QtGui import QFontDatabase as _QFD
for _f in ("segoeui.ttf", "segoeuib.ttf", "SegoeIcons.ttf", "segmdl2.ttf", "seguisym.ttf", "seguiemj.ttf"):
    _fp = "C:/Windows/Fonts/" + _f
    if os.path.exists(_fp):
        _QFD.addApplicationFont(_fp)

ok_list, falhas, nao_testado = [], [], []
TMP = Path(tempfile.mkdtemp(prefix="ws_abas_"))
T0 = time.time()
_JANELAS = []


def chk(cond, desc, detalhe=""):
    if cond:
        ok_list.append(desc)
        print("  OK", desc, flush=True)
    else:
        falhas.append(desc + (f" [{detalhe}]" if detalhe != "" else ""))
        print("  FALHA", desc, detalhe, flush=True)


class _SemTray:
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
    return [M.Monitor(1, "D1", "A", 0, 0, 200, 100, 60, True, 100),
            M.Monitor(2, "D2", "B", 200, 0, 200, 100, 60, False, 100)]


M.detect_monitors = fake_monitors

PNG = TMP / "sintetica.png"
_img = QImage(800, 450, QImage.Format.Format_RGB32)
_img.fill(QColor(40, 90, 160))
_img.save(str(PNG), "PNG")


def roda(dy=120):
    """QWheelEvent sintetico (sem mouse real) com angleDelta vertical."""
    return QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, dy),
                       Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                       Qt.ScrollPhase.NoScrollPhase, False)


def nova_janela():
    if M.CONFIG_FILE.exists():
        M.CONFIG_FILE.unlink()
    w = M.MainWindow()
    _JANELAS.append(w)
    return w


def testar_roda():
    print(">>> 1) roda do mouse: sem foco ignora, com foco muda", flush=True)
    casos = [
        ("NoWheelSlider", lambda: M.NoWheelSlider(Qt.Orientation.Horizontal), lambda s: (s.setRange(0, 100), s.setValue(50)), lambda s: s.value()),
        ("NoWheelSpin", lambda: M.NoWheelSpin(), lambda s: (s.setRange(0, 100), s.setValue(50)), lambda s: s.value()),
        ("NoWheelCombo", lambda: M.NoWheelCombo(), lambda s: (s.addItems(["a", "b", "c", "d"]), s.setCurrentIndex(1)), lambda s: s.currentIndex()),
    ]
    for nome, fab, prep, valor in casos:
        # sem foco: nao pode mudar e evento deve ficar ignorado
        s = fab()
        prep(s)
        antes = valor(s)
        ev = roda(-120)
        QApplication.sendEvent(s, ev)
        chk(valor(s) == antes and ev.isAccepted() is False,
            f"{nome} sem foco: roda NAO muda valor e evento ignorado",
            f"antes={antes} depois={valor(s)} aceito={ev.isAccepted()}")
        s.deleteLater()

        # com foco (janela mostrada offscreen): deve mudar
        top = QWidget()
        _JANELAS.append(top)
        s = fab()
        s.setParent(top)
        prep(s)
        top.resize(300, 200)
        top.show()
        top.activateWindow()
        s.setFocus()
        app.processEvents()
        tem_foco = s.hasFocus()
        antes = valor(s)
        ev = roda(-120)
        QApplication.sendEvent(s, ev)
        chk(tem_foco, f"{nome}: foco obtido offscreen (pre-condicao)", f"hasFocus={tem_foco}")
        chk(valor(s) != antes,
            f"{nome} com foco: roda muda valor", f"antes={antes} depois={valor(s)}")
        top.hide()
        top.deleteLater()


def testar_abas(w):
    print(">>> 2) set_tab / clique nas abas", flush=True)
    p = w.panel
    for i in range(3):
        p.set_tab(i)
        app.processEvents()
        marcados = [n for n, b in enumerate(p.tab_btns) if b.isChecked()]
        chk(p.stack.currentIndex() == i and marcados == [i],
            f"set_tab({i}): stack={p.stack.currentIndex()} marcados={marcados}")
    # clique sintetico em cada botao troca a aba (sem mouse real)
    for i in (2, 0, 1):
        p.tab_btns[i].click()
        app.processEvents()
        chk(p.stack.currentIndex() == i, f"clique no botao da aba {i} troca stack",
            f"stack={p.stack.currentIndex()}")
    p.set_tab(0)


def testar_janela_baixa():
    print(">>> 3) janela 1000x500: Ajuste rola e cabecalho/abas continuam visiveis", flush=True)
    w = nova_janela()
    w.set_span(False)
    w.set_image(str(PNG))
    w.resize(1000, 500)
    w.show()
    for _ in range(4):
        app.processEvents()
    p = w.panel
    p.set_tab(1)
    for _ in range(4):
        app.processEvents()
    sc = p.stack.findChildren(__import__("PySide6.QtWidgets", fromlist=["QScrollArea"]).QScrollArea, "pageScroll")[1]
    vb = sc.verticalScrollBar()
    chk(vb.maximum() > 0, "janela 1000x500 / Ajuste: barra vertical com rolagem (max>0)", f"max={vb.maximum()}")
    vb.setValue(vb.maximum())
    app.processEvents()
    chk(vb.value() == vb.maximum() and vb.maximum() > 0, "Ajuste rolado ao fim", f"valor={vb.value()}")
    ret = p.rect()
    fora = []
    for b in p.tab_btns:
        r = b.geometry()
        # geometria relativa ao painel: pai imediato do botao pode ser o cabecalho
        topo = b.mapTo(p, QPoint(0, 0))
        from PySide6.QtCore import QRect
        rr = QRect(topo, b.size())
        if not ret.contains(rr):
            fora.append(b.text())
    chk(not fora, "com Ajuste rolado ao fim, botoes de aba dentro do painel", ", ".join(fora))
    cab = []
    for lb in p.findChildren(QLabel):
        if not lb.text().strip() or lb.isHidden():
            continue
        dentro_stack = False
        anc = lb.parentWidget()
        while anc is not None and anc is not p:
            if anc is p.stack:
                dentro_stack = True
                break
            anc = anc.parentWidget()
        if dentro_stack:
            continue
        topo = lb.mapTo(p, QPoint(0, 0))
        from PySide6.QtCore import QRect
        if not ret.contains(QRect(topo, lb.size())):
            cab.append(lb.text()[:30])
    chk(not cab, "com Ajuste rolado ao fim, cabecalho (titulo/subtitulo) dentro do painel", ", ".join(cab))
    w.close()


def testar_adj_box(w):
    print(">>> 4) adj_box so no modo estendido", flush=True)
    w.set_span(False)
    w.set_image(str(PNG))
    app.processEvents()
    chk(w.panel.adj_box.isHidden(), "modo individual: adj_box oculto", f"hidden={w.panel.adj_box.isHidden()}")
    w.set_span(True)
    app.processEvents()
    chk(not w.panel.adj_box.isHidden(), "modo estendido: adj_box visivel", f"hidden={w.panel.adj_box.isHidden()}")
    w.set_span(False)


def testar_titulo(w):
    print(">>> 5) titulo com 1.2.0", flush=True)
    t = w.windowTitle()
    chk(M.APP_VERSAO in t, "titulo contem APP_VERSAO", f"titulo={t!r} APP_VERSAO={M.APP_VERSAO!r}")


def main():
    w = nova_janela()
    w.resize(1380, 820)
    w.show()
    for _ in range(4):
        app.processEvents()
    testar_roda()
    testar_abas(w)
    testar_adj_box(w)
    testar_titulo(w)
    _JANELAS.append(w)
    testar_janela_baixa()

    nao_testado.extend([
        "NAO-TESTADO: mouse/roda reais do Windows (eventos sinteticos entregues direto)",
        "NAO-TESTADO: aparencia (cores STYLE, fonte/DPI) e janela real na tela",
        "NAO-TESTADO: QSystemTrayIcon real",
    ])
    total = len(ok_list) + len(falhas)
    res = f"RESULTADO: {len(ok_list)} ok, {len(falhas)} falha(s) de {total}"
    print(res, flush=True)
    veredito = "FALHA" if falhas or total == 0 else "OK"
    versao = hashlib.sha1((PROJ / "main.py").read_bytes()).hexdigest()[:8].upper()
    reg = {
        "data": time.strftime("%Y-%m-%d %H:%M:%S"),
        "programa": "main.py",
        "suite": "teste_abas_qt.py",
        "versao_sha1": versao,
        "motivo": os.environ.get("MOTIVO_TESTE", "abas 1.2.0 (roda, set_tab, adj_box, titulo)"),
        "veredito": veredito,
        "testes_ok": len(ok_list),
        "falhas": falhas,
        "resultado": res,
        "interface": "OFFSCREEN (Qt real, eventos sinteticos, show() offscreen)",
        "nao_testado": nao_testado,
        "tempo_s": round(time.time() - T0, 1),
    }
    logs = PASTA_TESTES / "logs"
    logs.mkdir(exist_ok=True)
    with open(logs / "execucoes.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    return 0 if veredito == "OK" else 1


def _fechar():
    from PySide6.QtCore import QEvent
    for w in _JANELAS:
        try:
            if isinstance(w, M.MainWindow):
                w._save_timer.stop()
                w._redetect_timer.stop()
            w.close()
            w.deleteLater()
        except Exception as e:  # noqa: BLE001
            print("aviso ao fechar:", e)
    _JANELAS.clear()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


if __name__ == "__main__":
    _rc = main()
    _fechar()
    sys.stdout.flush()
    sys.exit(_rc)
