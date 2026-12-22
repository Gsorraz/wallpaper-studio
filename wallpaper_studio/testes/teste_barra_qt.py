# Testes da BARRA DE FERRAMENTAS (main.py 1.3.0) com PySide6 REAL, offscreen.
# NAO abre janela na tela (show() nao e chamado), NAO cria tray, NAO toca mouse,
# NAO abre QFileDialog (load_profile/save_profile sao trocados por stubs), NAO aplica papel de parede.
# APPDATA temporario, 2 telas falsas.
import re
import os
import sys
import time
import json
import hashlib
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ws_appdata_barra_")
PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
sys.path.insert(0, str(PROJ))
T0 = time.time()

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

import main as M  # noqa: E402

app = QApplication.instance() or QApplication(["teste_barra"])

# Qt offscreen nao enumera as fontes do Windows: carrega as Segoe para medir como no PC real
from PySide6.QtGui import QFontDatabase as _QFD
for _f in ("segoeui.ttf", "segoeuib.ttf", "SegoeIcons.ttf", "segmdl2.ttf", "seguisym.ttf", "seguiemj.ttf"):
    _fp = "C:/Windows/Fonts/" + _f
    if os.path.exists(_fp):
        _QFD.addApplicationFont(_fp)

ok_list, falhas, nao_testado = [], [], []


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

_CHAMADAS = []
# Stubs de perfil ANTES de criar janelas: o menu conecta o metodo no momento da construcao.
M.MainWindow.load_profile = lambda self: _CHAMADAS.append("load")
M.MainWindow.save_profile = lambda self: _CHAMADAS.append("save")

_JANELAS = []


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


def nova_janela(span=True, lock=False):
    if M.CONFIG_FILE.exists():
        M.CONFIG_FILE.unlink()
    w = M.MainWindow()
    _JANELAS.append(w)
    if not w.monitors:
        w.redetect()
    w.set_span(span)
    w.set_lock(lock)
    app.processEvents()
    return w


def botoes_barra(w):
    """Botoes (QPushButton) que estao dentro da barra #toolbar."""
    bar = w.findChild(QWidget, "toolbar")
    return bar, [b for b in bar.findChildren(QPushButton) if b.isVisibleTo(bar)]


def t_tamanho_minimo():
    for modo, span in (("individual", False), ("estendido", True)):
        w = nova_janela(span=span, lock=False)
        if span:
            chk(w.btn_lock.isVisibleTo(w), "estendido: botao trava visivel (pre-condicao do teste de largura)")
        mh = w.minimumSizeHint().width()
        chk(mh <= 1100, f"minimumSizeHint.width() {modo} <= 1100", f"={mh}")


def t_redimensionar():
    w = nova_janela(span=True, lock=True)
    w.show()  # offscreen: sem show o layout nao e calculado e as medidas ficam falsas (640x480)
    app.processEvents()
    mh = w.minimumSizeHint().width()
    for pedido in ((1380, 820), (1000, 700)):
        w.resize(*pedido)
        app.processEvents()
        esperado = max(pedido[0], mh)
        chk(w.width() == esperado,
            f"resize{pedido}: largura = max(pedido, minimo) = {esperado}", f"obtido={w.width()} min={mh}")
    for pedido in ((1380, 820), (1900, 1000)):
        w.resize(*pedido)
        app.processEvents()
        chk(w.width() == pedido[0], f"resize{pedido}: NAO cresce sozinha (largura {w.width()})")


def t_nada_cortado_1380():
    w = nova_janela(span=True, lock=True)
    w.show()  # offscreen: necessario para o layout ser calculado
    w.resize(1380, 820)
    app.processEvents()
    bar, btns = botoes_barra(w)
    chk(len(btns) >= 8, f"barra tem botoes visiveis ({len(btns)})")
    fora = []
    for b in btns:
        r = QRect(b.mapTo(bar, QPoint(0, 0)), b.size())
        if r.left() < 0 or r.right() > bar.width() or r.bottom() > bar.height():
            fora.append(f"{b.objectName() or b.text() or b.toolTip()[:15]}")
    chk(not fora, "em 1380: todos os botoes da barra dentro da barra", str(fora))
    # Diagnostico: largura vs minimo de cada botao (nao e veredito, so informa)
    for b in btns:
        print(f"   info botao {b.objectName() or b.text() or '(sem texto)'!r}: "
              f"w={b.width()} min={b.minimumSizeHint().width()} sizeHint={b.sizeHint().width()}")
    cortados = [b.objectName() or b.toolTip()[:20] for b in btns if b.width() < b.minimumSizeHint().width()]
    chk(not cortados, "em 1380: nenhum botao com largura menor que o minimo do proprio botao",
        str(cortados))


def t_perfil_menu():
    w = nova_janela(span=False)
    b = next((x for x in w.findChildren(QPushButton) if x.text().strip() == "Perfil"), None)
    chk(b is not None, "botao 'Perfil' existe")
    if b is None:
        return
    m = b.menu()
    chk(m is not None, "botao Perfil tem menu")
    textos = [a.text() for a in m.actions()] if m else []
    chk(textos == ["Abrir perfil…", "Salvar perfil…"], "menu Perfil tem 2 acoes certas", str(textos))
    _CHAMADAS.clear()
    for a in (m.actions() if m else []):
        a.trigger()
    chk(_CHAMADAS == ["load", "save"], "acionar 'Abrir' chama load_profile e 'Salvar' chama save_profile",
        str(_CHAMADAS))
    chk(not any(x.text() in ("Abrir perfil", "Salvar perfil", "Abrir perfil…", "Salvar perfil…")
                for x in w.findChildren(QPushButton)),
        "nenhum botao 'Abrir perfil'/'Salvar perfil' separado sobrou")


def t_icones_e_dicas():
    w = nova_janela(span=False)
    fonte_ok = bool(M._ICON_FONT) if hasattr(M, "_ICON_FONT") else None
    for nome in ("Detectar", "Desfazer"):
        b = next((x for x in w.findChildren(QPushButton)
                  if x.toolTip().startswith(("Lê de novo", "Ctrl+Z")) and
                  ((nome == "Detectar") == x.toolTip().startswith("Lê"))), None)
        chk(b is not None, f"botao {nome} encontrado pela dica")
        if b is None:
            continue
        chk(b.toolTip() != "", f"{nome}: dica (tooltip) nao vazia")
        chk(b.text() == "", f"{nome}: sem texto (so icone)", repr(b.text()))
        chk(b.property("iconOnly") is True, f"{nome}: propriedade iconOnly=true")
        chk(b.minimumWidth() >= b.sizeHint().width(), f"{nome}: minimumWidth >= sizeHint ({b.minimumWidth()} vs {b.sizeHint().width()})")
        if fonte_ok is False:
            nao_testado.append(f"NAO-TESTADO: icone de {nome} (fonte Segoe MDL2/Fluent NAO existe neste ambiente)")
        else:
            chk(not b.icon().isNull(), f"{nome}: icone nao nulo (fonte de icones existe)")
    ident = next((x for x in w.findChildren(QPushButton) if x.toolTip().startswith("Mostra o n")), None)
    chk(ident is not None and ident.text().strip() == "Identificar", "Identificar mantem texto")


def t_lock_so_estendido():
    w = nova_janela(span=False)
    chk(not w.btn_lock.isVisibleTo(w), "individual: btn_lock oculto")
    w.set_span(True)
    app.processEvents()
    chk(w.btn_lock.isVisibleTo(w), "estendido: btn_lock visivel")
    w.set_span(False)
    app.processEvents()
    chk(not w.btn_lock.isVisibleTo(w), "volta a individual: btn_lock oculto de novo")


def t_titulo():
    w = nova_janela()
    chk(M.APP_VERSAO in w.windowTitle(), f"titulo contem APP_VERSAO ({w.windowTitle()!r})")
    chk(re.fullmatch(r"\d+\.\d+\.\d+", M.APP_VERSAO) is not None, f"APP_VERSAO no formato x.y.z ({M.APP_VERSAO!r})")


def grava_log():
    versao = hashlib.sha1((PROJ / "main.py").read_bytes()).hexdigest()[:8].upper()
    n_ok, n_f = len(ok_list), len(falhas)
    nao = nao_testado + [
        "NAO-TESTADO: janela real na tela / DPI / fonte Segoe real do Windows (sem show na tela)",
        "NAO-TESTADO: cliques reais no menu Perfil e abertura de QFileDialog real (stubs)",
    ]
    reg = {
        "data": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "programa": "main.py",
        "suite": "teste_barra_qt.py",
        "versao_sha1": versao,
        "motivo": os.environ.get("MOTIVO_TESTE", "barra enxuta 1.3.0"),
        "veredito": "OK" if n_f == 0 else "FALHA",
        "testes_ok": n_ok,
        "falhas": falhas,
        "resultado": f"RESULTADO: {n_ok} ok, {n_f} falha(s) de {n_ok + n_f}",
        "interface": "OFFSCREEN (Qt real, sem show na tela)",
        "nao_testado": nao,
        "tempo_s": round(time.time() - T0, 1),
    }
    log = PASTA_TESTES / "logs" / "execucoes.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    return reg


if __name__ == "__main__":
    for nome, fn in (("1 tamanho minimo", t_tamanho_minimo), ("2 redimensionar", t_redimensionar),
                     ("3 nada cortado 1380", t_nada_cortado_1380), ("4 menu Perfil", t_perfil_menu),
                     ("5 icones e dicas", t_icones_e_dicas), ("6 trava so estendido", t_lock_so_estendido),
                     ("7 titulo", t_titulo)):
        roda(nome, fn)
    for n in nao_testado:
        print(n)
    reg = grava_log()
    print(reg["resultado"])
    print("VEREDITO:", reg["veredito"])
    sys.exit(0 if not falhas else 1)
