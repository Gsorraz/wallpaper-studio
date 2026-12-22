"""Teste de LAYOUT (Qt REAL, offscreen): o painel direito nao pode estourar a area visivel.

Versao 1.2.0: o painel tem cabecalho fixo + 3 abas (QStackedWidget); cada aba e um QScrollArea
objectName 'pageScroll'. O painel entra direto no QSplitter (sem QScrollArea externo).

Cria MainWindow com 2 telas falsas (mesmo setup de teste_span_qt.py), imagem PNG sintetica 3831x2160,
tamanhos 1380x820, 1000x700 e 1900x900, modo individual e estendido, e as 3 abas.
Confere: painel <= slot do splitter, limites 360..520, 3 paginas pageScroll, em cada aba:
corpo <= viewport, sem faixa horizontal, nenhum botao visivel passando da borda; titulo com APP_VERSAO.
Seguranca: QT_QPA_PLATFORM=offscreen (sem janela do Windows), APPDATA temporario, sem tray real,
sem mouse, sem apply/registro. Grava registro em testes\\logs\\execucoes.jsonl.
"""
import os
import sys
import time
import json
import hashlib
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ws_appdata_layout_")

PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
sys.path.insert(0, str(PROJ))

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QScrollArea  # noqa: E402

import main as M  # noqa: E402

app = QApplication.instance() or QApplication(["teste_layout"])

# Qt offscreen nao enumera as fontes do Windows: carrega as Segoe para medir como no PC real
from PySide6.QtGui import QFontDatabase as _QFD
for _f in ("segoeui.ttf", "segoeuib.ttf", "SegoeIcons.ttf", "segmdl2.ttf", "seguisym.ttf", "seguiemj.ttf"):
    _fp = "C:/Windows/Fonts/" + _f
    if os.path.exists(_fp):
        _QFD.addApplicationFont(_fp)

ok_list, falhas, nao_testado = [], [], []
TMP = Path(tempfile.mkdtemp(prefix="ws_layout_"))
T0 = time.time()
_JANELAS = []
ABAS = ["Imagem", "Ajuste", "Atalhos"]


def chk(cond, desc, detalhe=""):
    if cond:
        ok_list.append(desc)
        print("  OK", desc, flush=True)
    else:
        falhas.append(desc + (f" [{detalhe}]" if detalhe != "" else ""))
        print("  FALHA", desc, detalhe, flush=True)


class _SemTray:
    """Substitui QSystemTrayIcon: nunca cria tray real."""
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
    # Duas telas lado a lado (mesmo setup de teste_span_qt.py).
    return [M.Monitor(1, "D1", "A", 0, 0, 200, 100, 60, True, 100),
            M.Monitor(2, "D2", "B", 200, 0, 200, 100, 60, False, 100)]


M.detect_monitors = fake_monitors

PNG = TMP / "sintetica_3831x2160.png"
_img = QImage(3831, 2160, QImage.Format.Format_RGB32)
_img.fill(QColor(40, 90, 160))
chk(_img.save(str(PNG), "PNG"), "PNG sintetico 3831x2160 gravado em pasta temporaria")


def nova_janela():
    if M.CONFIG_FILE.exists():
        M.CONFIG_FILE.unlink()
    w = M.MainWindow()
    _JANELAS.append(w)
    return w


def medir_aba(w, i):
    """Mede a pagina i (QScrollArea 'pageScroll') do painel de abas."""
    painel = w.panel
    painel.set_tab(i)
    for _ in range(4):
        app.processEvents()
    # findChildren NAO devolve na ordem de criacao: pega a pagina pelo indice do QStackedWidget
    paginas = painel.stack.findChildren(QScrollArea, "pageScroll")
    sc = painel.stack.widget(i)
    if sc is None:
        return {"vp": 0, "body": 0, "faixa_h": -1, "estouro": ["pagina ausente"], "paginas": len(paginas)}
    vp = sc.viewport()
    body = sc.widget()
    estouro = []
    for b in body.findChildren(QAbstractButton):
        if not b.isVisible():
            continue
        p = vp.mapFromGlobal(b.mapToGlobal(QPoint(b.width(), 0)))
        if p.x() > vp.width():
            estouro.append((b.text() or type(b).__name__).strip())
    return {
        "vp": vp.width(),
        "body": body.width(),
        "faixa_h": sc.horizontalScrollBar().maximum(),
        "estouro": estouro,
        "paginas": len(paginas),
    }


def medir(w):
    painel = w.panel
    split = painel.parentWidget()
    slot = split.sizes()[1] if hasattr(split, "sizes") else painel.width()
    return {
        "painel": painel.width(),
        "slot": slot,
        "minw": painel.minimumWidth(),
        "max": painel.maximumWidth(),
    }


def cenario(largura, altura, span):
    nome = f"{largura}x{altura} {'estendido' if span else 'individual'}"
    w = nova_janela()
    w.set_span(span)
    w.set_image(str(PNG))
    w.resize(largura, altura)
    w.show()
    for _ in range(4):
        app.processEvents()
    m = medir(w)
    chk(M.APP_VERSAO in w.windowTitle(), f"{nome}: titulo contem APP_VERSAO", w.windowTitle())
    chk(m["painel"] <= m["slot"], f"{nome}: painel {m['painel']}px <= slot do splitter {m['slot']}px",
        f"painel={m['painel']} slot={m['slot']}")
    chk(m["minw"] == 360 and m["max"] == 520,
        f"{nome}: limites do painel 360..520 (min={m['minw']} max={m['max']})")
    for i, nome_aba in enumerate(ABAS):
        a = medir_aba(w, i)
        chk(a["paginas"] == 3, f"{nome} / {nome_aba}: 3 paginas pageScroll (achou {a['paginas']})")
        chk(a["body"] <= a["vp"], f"{nome} / {nome_aba}: corpo {a['body']}px <= viewport {a['vp']}px",
            f"body={a['body']} vp={a['vp']}")
        chk(a["faixa_h"] == 0, f"{nome} / {nome_aba}: sem barra horizontal (faixa={a['faixa_h']})",
            f"faixa={a['faixa_h']}")
        chk(not a["estouro"], f"{nome} / {nome_aba}: nenhum botao visivel passa da borda",
            ", ".join(a["estouro"]))
    w.panel.set_tab(0)


def main():
    print(">>> layout: 1380x820 / 1000x700 / 1900x900, individual e estendido, 3 abas", flush=True)
    for (lw, lh) in [(1380, 820), (1000, 700), (1900, 900)]:
        for span in (False, True):
            cenario(lw, lh, span)

    nao_testado.extend([
        "NAO-TESTADO: aparencia real com fonte/DPI do Windows (offscreen usa metricas do Qt, podem diferir)",
        "NAO-TESTADO: janela real na tela (sem show() visivel no desktop; jogo em tela cheia)",
        "NAO-TESTADO: QSystemTrayIcon real, mouse e teclado reais",
        "NAO-TESTADO: apply()/set_windows_wallpaper_span (registro/SPI) - proibido",
    ])
    total = len(ok_list) + len(falhas)
    res = f"RESULTADO: {len(ok_list)} ok, {len(falhas)} falha(s) de {total}"
    print(res, flush=True)
    veredito = "FALHA" if falhas or total == 0 else "OK"
    versao = hashlib.sha1((PROJ / "main.py").read_bytes()).hexdigest()[:8].upper()
    reg = {
        "data": time.strftime("%Y-%m-%d %H:%M:%S"),
        "programa": "main.py",
        "suite": "teste_layout_qt.py",
        "versao_sha1": versao,
        "motivo": os.environ.get("MOTIVO_TESTE", "layout 1.2.0 (abas + pageScroll)"),
        "veredito": veredito,
        "testes_ok": len(ok_list),
        "falhas": falhas,
        "resultado": res,
        "interface": "OFFSCREEN (Qt real, show() offscreen, layout medido por aba)",
        "nao_testado": nao_testado,
        "tempo_s": round(time.time() - T0, 1),
    }
    logs = PASTA_TESTES / "logs"
    logs.mkdir(exist_ok=True)
    with open(logs / "execucoes.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    return 0 if veredito == "OK" else 1


def _fechar_janelas():
    """Fecha e destroi cada MainWindow antes de sair (evita access violation no teardown)."""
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
    sys.exit(_rc)
