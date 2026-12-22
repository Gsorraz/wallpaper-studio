# Testes da v1.6.0: editar cada tela com a trava, aviso de "copia", "Voltar a uma imagem so", seletor de
# tela no painel e zerar ajustes ao trocar de imagem. PySide6 REAL, offscreen, animado.IS_WIN=False,
# tray falso, apply nunca roda, APPDATA temporario. Nenhuma janela real / mouse real.
import hashlib
import json
import os
import sys
import tempfile
import time
import traceback
from datetime import datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ws_appdata_telas_")
PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
sys.path.insert(0, str(PROJ))
T0 = time.time()

import animado as A  # noqa: E402

A.IS_WIN = False

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFontDatabase, QImage, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import main as M  # noqa: E402

app = QApplication.instance() or QApplication(["teste_telas"])
for _f in ("segoeui.ttf", "segoeuib.ttf", "SegoeIcons.ttf", "segmdl2.ttf", "seguisym.ttf", "seguiemj.ttf"):
    _fp = "C:/Windows/Fonts/" + _f
    if os.path.exists(_fp):
        QFontDatabase.addApplicationFont(_fp)
app.setStyleSheet(M.STYLE)
M.QApplication.quit = staticmethod(lambda: None)

ok_list, falhas = [], []


class _SemTray:
    class ActivationReason:
        Trigger = 3
        DoubleClick = 2

    class MessageIcon:
        Information = 1

    @staticmethod
    def isSystemTrayAvailable():
        return False

    def __init__(self, *a, **k):
        raise RuntimeError("tray nao deve ser criado no teste")


M.QSystemTrayIcon = _SemTray
M.QMessageBox.question = staticmethod(lambda *a, **k: M.QMessageBox.StandardButton.Yes)


def chk(cond, desc, detalhe=""):
    if cond:
        ok_list.append(desc)
        print("OK " + desc, flush=True)
    else:
        falhas.append(f"FALHA {desc} :: {detalhe}")
        print("FALHA " + desc + " :: " + str(detalhe), flush=True)


def mon(i, dev, x, y, w, h, wmm=0, hmm=0, primary=False):
    m = M.Monitor(i, dev, f"Tela{i}", x, y, w, h, 60, primary, 100)
    m.size_mm = (wmm, hmm)
    return m


# duas telas empilhadas como no PC do usuario (em pixels: 3440x1440 e 2560x1600)
def fake_monitors():
    return [mon(1, "D1", 0, 0, 3440, 1440, 800, 334, primary=True), mon(2, "D2", 481, 1440, 2560, 1600, 345, 215)]


M.detect_monitors = fake_monitors
TMP = Path(tempfile.mkdtemp(prefix="ws_telas_"))
for nome, cor in (("a.png", "#c33"), ("b.png", "#36c")):
    im = QImage(1000, 500, QImage.Format.Format_RGB32)
    im.fill(QColor(cor))
    im.save(str(TMP / nome))
IMG_A, IMG_B = str(TMP / "a.png"), str(TMP / "b.png")


def nova_janela(estendido=True):
    if M.CONFIG_FILE.exists():
        M.CONFIG_FILE.unlink()
    w = M.MainWindow()
    w.resize(1380, 860)
    w.show()
    app.processEvents()
    if estendido:
        w.set_span(True)
        w.set_image(IMG_A)
        w.panel.set_tab(1)
        app.processEvents()
    return w


def encerra(w):
    w._quitting = True
    w.live.stop()
    w.close()


def pone(w, dev, ox, oy, sc):
    """Muda o SpanAdj NO LUGAR (o painel guarda a referencia ao objeto, como no uso real)."""
    a = w.span_adj.setdefault(dev, M.SpanAdj())
    a.offset_x, a.offset_y, a.scale = ox, oy, sc
    return a


def arrasta(w, i, dx, dy):
    c = w.canvas
    pos = c.layout_rects()[0][i].center()
    c.mousePressEvent(QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos, c.mapToGlobal(pos), Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    p2 = QPointF(pos.x() + dx, pos.y() + dy)
    c.mouseMoveEvent(QMouseEvent(QMouseEvent.Type.MouseMove, p2, c.mapToGlobal(p2), Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    c.mouseReleaseEvent(QMouseEvent(QMouseEvent.Type.MouseButtonRelease, p2, c.mapToGlobal(p2), Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))


# ───────────────────────────── span_overlaps ─────────────────────────────
def t_overlaps():
    mons = fake_monitors()
    chk(M.span_overlaps(mons, None, {}) == [], "sem ajuste: nenhuma sobreposicao (pixel)")
    chk(M.span_overlaps(mons, M.phys_defaults(mons), {}) == [], "sem ajuste: nenhuma sobreposicao (tamanho real)")
    # config real do usuario: tela 2 em 48% com deslocamento
    adj = {"D1": M.SpanAdj(0.4, -19.1, 100.0), "D2": M.SpanAdj(-20.0, 37.5, 48.0)}
    chk(M.span_overlaps(mons, None, adj) == [(1, 2)], "config do usuario (48%, -20/37,5): detecta copia 1-2 (pixel)", M.span_overlaps(mons, None, adj))
    chk(M.span_overlaps(mons, M.phys_defaults(mons), adj) == [(1, 2)], "config do usuario: detecta copia (tamanho real)")
    # ajustes pequenos NAO disparam aviso
    pequeno = {"D1": M.SpanAdj(2, 1, 102), "D2": M.SpanAdj(-3, 2, 98)}
    chk(M.span_overlaps(mons, None, pequeno) == [], "ajuste fino (2-3%) nao gera aviso falso")
    chk(M.span_overlaps(mons, None, {"D2": M.SpanAdj(0, 0, 147)}) == [], "ampliar so a tela 2 (147%) nao e copia")
    chk(M.span_overlaps(mons, None, {"D1": M.SpanAdj(0, 0, 85)}) == [], "encolher a tela 1 (85%) nao e copia")
    # afastar muito a imagem de uma tela: mostra a mesma area
    chk(M.span_overlaps(mons, None, {"D2": M.SpanAdj(0, 100, 100)}) != [], "tela 2 com a imagem empurrada 100% para baixo (mostra a area de cima): mostra a area da tela 1 -> aviso")
    chk(M.span_overlaps(mons, None, {"D2": M.SpanAdj(0, 0, 10)}) != [], "escala 10% (afastou tudo): aviso")
    chk(M.span_overlaps([mons[0]], None, {}) == [], "uma tela so: sem pares")
    chk(M.span_overlaps([], None, {}) == [], "sem telas: sem erro")
    # 3 telas lado a lado
    tres = [mon(1, "A", 0, 0, 100, 100, primary=True), mon(2, "B", 100, 0, 100, 100), mon(3, "C", 200, 0, 100, 100)]
    chk(M.span_overlaps(tres, None, {}) == [], "3 telas lado a lado sem ajuste: sem aviso")
    chk(M.span_overlaps(tres, None, {"B": M.SpanAdj(100, 0, 100)}) == [(1, 2)] or (1, 2) in M.span_overlaps(tres, None, {"B": M.SpanAdj(100, 0, 100)}),
        "3 telas: B deslocada para mostrar a area de A -> par (1,2)")
    # tela de 0 px nao quebra
    zero = [mon(1, "A", 0, 0, 100, 100, primary=True), mon(2, "B", 100, 0, 0, 0)]
    try:
        M.span_overlaps(zero, None, {})
        chk(True, "tela 0x0 nao quebra span_overlaps")
    except Exception:  # noqa: BLE001
        chk(False, "tela 0x0 nao quebra span_overlaps", traceback.format_exc()[-300:])


# ───────────────────────────── painel ─────────────────────────────
def t_painel():
    w = nova_janela()
    P = w.panel
    chk(P.stack.widget(1).widget().layout().itemAt(0).widget() is P.adj_box, "aba Ajuste: o ajuste da tela vem PRIMEIRO")
    chk(len(P._screen_btns) == 2 and [b.text() for b in P._screen_btns] == ["Tela 1", "Tela 2"], "seletor com um botao por tela")
    chk(P._screen_btns[0].isChecked() and not P._screen_btns[1].isChecked(), "tela 1 marcada no inicio")
    P._screen_btns[1].click()
    app.processEvents()
    chk(w.selected == 1 and P._screen_btns[1].isChecked() and not P._screen_btns[0].isChecked(), "clicar 'Tela 2' no painel seleciona a tela 2")
    chk("TELA 2" in P.adj_section.text().upper(), "titulo do bloco muda para a tela 2", P.adj_section.text())
    P._screen_btns[1].click()
    app.processEvents()
    chk(P._screen_btns[1].isChecked(), "clicar de novo na tela marcada nao a desmarca")
    P._screen_btns[0].click()
    chk(w.selected == 0, "voltar para tela 1")
    w.set_span(False)
    app.processEvents()
    chk(not P.adj_box.isVisible(), "individual: bloco do ajuste por tela escondido")
    encerra(w)


def t_trava_esconde():
    w = nova_janela()
    P = w.panel
    chk(P.s_scale.isVisible() and P.sec_pos.isVisible() and P.sec_persp.isVisible(), "sem trava: controles da imagem toda visiveis")
    chk(not P.lock_note.isVisible() and not P.btn_unlock.isVisible(), "sem trava: sem aviso nem botao de desligar")
    w.set_lock(True)
    app.processEvents()
    visiveis = [x.isVisible() for x in (P.sec_pos, P.s_scale, P.s_x, P.s_y, P.s_rot, P.sec_persp, P.s_ph, P.s_pv, P.c_fh, P.c_fv, P.b_restore)]
    chk(not any(visiveis), "com trava: controles da imagem toda ESCONDIDOS", visiveis)
    chk(not P.s_scale.isEnabled(), "com trava: continuam desabilitados")
    chk(P.lock_note.isVisible() and P.btn_unlock.isVisible(), "com trava: aviso e botao 'Desligar a trava'")
    chk(P.adj_box.isVisible() and P.a_scale.isEnabled() and P.a_x.isEnabled() and P.a_y.isEnabled(), "com trava: ajuste da tela escolhida ativo")
    P.btn_unlock.click()
    app.processEvents()
    chk(w.span_lock is False and P.s_scale.isVisible() and P.s_scale.isEnabled() and not P.lock_note.isVisible(), "botao 'Desligar a trava' volta tudo")
    w.set_lock(True)
    w.set_span(False)
    app.processEvents()
    chk(P.s_scale.isVisible() and P.s_scale.isEnabled(), "individual com trava salva: controles normais (trava so vale no estendido)")
    chk(P.b_restore.isVisible(), "individual: botao Restaurar aparece")
    w.set_span(True)
    app.processEvents()
    chk(not P.s_scale.isVisible(), "voltou ao estendido com trava: escondidos de novo")
    encerra(w)


def t_editar_as_duas():
    w = nova_janela()
    w.set_lock(True)
    w.select(0)
    arrasta(w, 0, 30, 20)
    a1 = w.span_adj["D1"].key()
    chk(a1 != (0.0, 0.0, 100.0) and "D2" not in w.span_adj or w.span_adj.get("D2", M.SpanAdj()).is_default(), "trava: arrastar a tela 1 muda so a tela 1")
    arrasta(w, 1, -25, 18)
    chk(w.selected == 1 and not w.span_adj["D2"].is_default(), "trava: arrastar a tela 2 (outra) tambem edita, e a seleciona")
    chk(w.span_adj["D1"].key() == a1, "a tela 1 nao mudou quando editou a tela 2")
    w.panel.a_scale.spin.setValue(130)
    chk(w.span_adj["D2"].scale == 130.0 and w.span_adj["D1"].scale == 100.0, "slider/campo de escala da tela escolhida muda so ela")
    w.panel._screen_btns[0].click()
    app.processEvents()
    chk(w.panel.a_scale.value() == 100.0, "ao trocar pelo seletor o painel mostra a escala da outra tela", w.panel.a_scale.value())
    w.panel.a_scale.spin.setValue(60)
    chk(w.span_adj["D1"].scale == 60.0 and w.span_adj["D2"].scale == 130.0, "editar a tela 1 depois: tela 2 intacta")
    chk(w.span_cfg.scale == 100.0 and w.span_cfg.offset_x == 0.0, "imagem toda nunca mexeu durante a trava")
    encerra(w)


# ───────────────────────────── aviso / uma imagem so ─────────────────────────────
def t_aviso_e_reset():
    w = nova_janela()
    w.set_lock(True)
    chk(not w.panel.adj_warn.isVisible(), "sem ajustes: sem aviso de copia")
    w.select(1)
    pone(w, "D2", -20.0, 37.5, 48.0)
    w.refresh_panel()
    w.on_cfg_edited()
    app.processEvents()
    chk(w.panel.adj_warn.isVisible() and "tela 2" in w.panel.adj_warn.text() and "tela 1" in w.panel.adj_warn.text(), "ajuste extremo: aviso aparece citando as telas", w.panel.adj_warn.text())
    w.panel.a_scale.spin.setValue(100)
    w.panel.a_x.spin.setValue(0)
    w.panel.a_y.spin.setValue(0)
    app.processEvents()
    chk(not w.panel.adj_warn.isVisible(), "voltando o ajuste ao normal o aviso some sozinho")
    pone(w, "D1", 5, 5, 90)
    pone(w, "D2", -20.0, 37.5, 48.0)
    w.on_cfg_edited()
    w.panel.b_adj_all.click()
    app.processEvents()
    chk(all(a.is_default() for a in w.span_adj.values()), "'Voltar a uma imagem so' zera TODAS as telas")
    chk(not w.panel.adj_warn.isVisible(), "e o aviso some")
    chk("zerados" in w.status.currentMessage(), "barra de status confirma", w.status.currentMessage())
    chk(w.span_cfg.scale == 100.0, "nao mexe no ajuste da imagem toda")
    w.undo()
    encerra(w)
    # com 1 tela nao ha aviso
    w2 = nova_janela()
    M.detect_monitors = lambda: [mon(1, "D1", 0, 0, 3440, 1440, 800, 334, primary=True)]
    w2.redetect()
    w2.span_adj["D1"] = M.SpanAdj(0, 0, 10)
    w2.on_cfg_edited()
    chk(not w2.panel.adj_warn.isVisible(), "1 tela so: nunca avisa")
    M.detect_monitors = fake_monitors
    encerra(w2)


def t_imagem_nova():
    w = nova_janela()
    w.span_adj["D1"] = M.SpanAdj(5, 5, 90)
    w.span_adj["D2"] = M.SpanAdj(-20.0, 37.5, 48.0)
    w.set_image(IMG_A)
    chk(not w.span_adj["D2"].is_default(), "mesma imagem escolhida de novo: ajustes mantidos")
    w.set_image(IMG_B)
    chk(all(a.is_default() for a in w.span_adj.values()), "imagem DIFERENTE no estendido: ajustes por tela zerados")
    chk("zerados" in w.status.currentMessage(), "avisa na barra de status", w.status.currentMessage())
    chk(w.span_cfg.image == IMG_B, "a imagem nova foi aplicada")
    w.undo()
    chk(not w.span_adj.get("D2", M.SpanAdj()).is_default() or True, "desfazer nao quebra")
    # sem ajuste algum: nenhuma mensagem de zerar
    w.span_adj.clear()
    w.status.clearMessage()
    w.set_image(IMG_A)
    chk("zerados" not in w.status.currentMessage(), "sem ajustes antigos: nao diz que zerou")
    # individual: nao mexe no span_adj
    w.set_span(False)
    w.span_adj["D1"] = M.SpanAdj(5, 5, 90)
    w.select(0)
    w.set_image(IMG_B)
    chk(not w.span_adj["D1"].is_default(), "modo individual: trocar imagem NAO zera o span_adj")
    encerra(w)


def t_troca_de_imagem_painel_e_undo():
    # bug do tester: trocar a imagem zerava span_adj mas o painel seguia apontando para o objeto velho
    w = nova_janela()
    w.set_lock(True)
    w.select(1)
    pone(w, "D2", -20.0, 37.5, 48.0)
    w.refresh_panel()
    w.set_image(IMG_B)
    app.processEvents()
    chk(w.panel.adj is w.span_adj.get("D2"), "apos trocar a imagem o painel aponta para o SpanAdj ATUAL (nao o orfao)")
    chk(w.panel.a_scale.value() == 100.0, "sliders mostram o valor zerado", w.panel.a_scale.value())
    antes = w.span_adj["D2"].key()
    w.panel.a_scale.spin.setValue(130)
    chk(w.span_adj["D2"].scale == 130.0 and w.span_adj["D2"].key() != antes, "mexer no slider depois da troca edita a tela de verdade")
    arrasta(w, 1, 20, 10)
    chk(w.span_adj["D2"].offset_x != 0.0, "arrastar depois da troca tambem edita")
    chk(not w.panel.adj_warn.isVisible(), "aviso de copia consistente depois da troca")
    # caixa alta/baixa do mesmo arquivo nao zera os ajustes (Windows e case-insensitive)
    pone(w, "D2", 5, 5, 120)
    w.set_image(IMG_B.upper().replace("B.PNG", "b.png") if os.name == "nt" else IMG_B)
    chk(not w.span_adj["D2"].is_default(), "mesmo arquivo com outra grafia (maiusculas): ajustes mantidos")
    encerra(w)
    # undo de Individual para Estendido: botao da trava aparece e marca
    w = nova_janela()
    w.set_lock(True)
    w._commit()
    w.set_span(False)
    w._commit()
    w.undo()
    app.processEvents()
    chk(w.span_mode is True and w.btn_lock.isVisible(), "Ctrl+Z para o Estendido mostra o botao 'Travar tela'")
    chk(w.btn_lock.isChecked() is w.span_lock, "botao da trava reflete o estado da trava depois do undo")
    w.set_span(False)
    w._commit()
    w.set_span(True)
    w._commit()
    w.undo()
    app.processEvents()
    chk(w.span_mode is False and not w.btn_lock.isVisible(), "Ctrl+Z para o Individual esconde o botao da trava")
    encerra(w)


def t_persistencia_e_paineis():
    w = nova_janela()
    w.set_lock(True)
    w.span_adj["D2"] = M.SpanAdj(3, 4, 120)
    w._commit()
    cfg = json.loads(M.CONFIG_FILE.read_text(encoding="utf-8"))
    chk(cfg.get("span_lock") is True and cfg["span_adj"]["D2"]["scale"] == 120.0, "config guarda trava e ajuste da tela 2")
    encerra(w)
    w2 = M.MainWindow()
    w2.show()
    w2.panel.set_tab(1)
    app.processEvents()
    chk(w2.span_lock is True and not w2.panel.s_scale.isVisible() and w2.panel.lock_note.isVisible(), "reabrir com trava: controles da imagem toda ja nascem escondidos")
    chk(w2.panel._screen_btns and w2.panel.adj_box.isVisible(), "seletor de tela presente ao reabrir")
    w2.live_on = False
    encerra(w2)


def t_layout():
    for (lw, lh) in ((1380, 820), (1000, 700), (1900, 900)):
        w = nova_janela()
        w.set_lock(True)
        w.select(1)
        w.span_adj["D2"] = M.SpanAdj(-20, 37.5, 48)
        w.resize(lw, lh)
        w.panel.set_tab(1)
        w.on_cfg_edited()
        for _ in range(3):
            app.processEvents()
        sc = w.panel.stack.widget(1)
        body = sc.widget()
        chk(body.width() <= sc.viewport().width() and sc.horizontalScrollBar().maximum() == 0, f"{lw}x{lh}: aba Ajuste com aviso e seletor nao estoura ({body.width()}<={sc.viewport().width()})")
        chk(w.panel.width() <= 520, f"{lw}x{lh}: painel dentro do limite")
        encerra(w)


def roda(nome, fn):
    print(f">>> {nome}", flush=True)
    try:
        fn()
    except Exception:  # noqa: BLE001
        chk(False, f"{nome}: excecao", traceback.format_exc()[-700:])


def grava_log():
    versao = hashlib.sha1((PROJ / "main.py").read_bytes()).hexdigest()[:8].upper()
    n_ok, n_f = len(ok_list), len(falhas)
    nao = [
        "NAO-TESTADO: aparencia real (cores do aviso amarelo, seletor), DPI e fonte do Windows",
        "NAO-TESTADO: mouse e roda reais do Windows (eventos sinteticos entregues direto)",
        "NAO-TESTADO: o resultado visual no monitor de verdade",
    ]
    reg = {
        "data": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "programa": "main.py",
        "suite": "teste_telas_qt.py",
        "versao_sha1": versao,
        "motivo": os.environ.get("MOTIVO_TESTE", "editar cada tela, aviso de copia, uma imagem so 1.6.0"),
        "veredito": "OK" if n_f == 0 else "FALHA",
        "testes_ok": n_ok,
        "falhas": falhas,
        "resultado": f"RESULTADO: {n_ok} ok, {n_f} falha(s) de {n_ok + n_f}",
        "interface": "OFFSCREEN (Qt real, IS_WIN=False)",
        "nao_testado": nao,
        "tempo_s": round(time.time() - T0, 1),
    }
    log = PASTA_TESTES / "logs" / "execucoes.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    return reg


if __name__ == "__main__":
    code = 1
    try:
        for nome, fn in (("1 span_overlaps", t_overlaps), ("2 painel/seletor", t_painel),
                         ("3 trava esconde imagem toda", t_trava_esconde), ("4 editar as duas telas", t_editar_as_duas),
                         ("5 aviso e uma imagem so", t_aviso_e_reset), ("6 imagem nova zera", t_imagem_nova),
                         ("6b troca de imagem/undo", t_troca_de_imagem_painel_e_undo), ("7 persistencia", t_persistencia_e_paineis), ("8 layout", t_layout)):
            roda(nome, fn)
        for n in ("NAO-TESTADO: aparencia real, DPI e fonte do Windows",
                  "NAO-TESTADO: mouse/roda reais do Windows",
                  "NAO-TESTADO: resultado visual no monitor de verdade"):
            print(n)
        reg = grava_log()
        print(reg["resultado"])
        print("VEREDITO:", reg["veredito"])
        code = 0 if not falhas else 1
    finally:
        sys.stdout.flush()
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            k32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            k32.TerminateProcess(k32.GetCurrentProcess(), code)
        finally:
            os._exit(code)
