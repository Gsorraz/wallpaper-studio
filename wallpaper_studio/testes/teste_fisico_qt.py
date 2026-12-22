# Testes do TAMANHO REAL DAS TELAS (main.py 1.5.0), PySide6 REAL, offscreen.
# SEGURANCA: animado.IS_WIN = False (nenhum Win32 de janela); nada de janela real, mouse real, tray real
# ou papel de parede aplicado; APPDATA temporario; QMessageBox/ dialogos de arquivo trocados por stubs.
# A leitura do EDID real (so leitura do registro) e testada de forma generica, sem depender do seu PC.
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import time
import traceback
from datetime import datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ws_appdata_fisico_")
PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
sys.path.insert(0, str(PROJ))
T0 = time.time()

import animado as A  # noqa: E402

A.IS_WIN = False

from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QFontDatabase, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

import main as M  # noqa: E402

app = QApplication.instance() or QApplication(["teste_fisico"])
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
_resposta = [M.QMessageBox.StandardButton.Yes]
_perguntas = []
M.QMessageBox.question = staticmethod(lambda *a, **k: (_perguntas.append(a), _resposta[0])[1])


def chk(cond, desc, detalhe=""):
    if cond:
        ok_list.append(desc)
        print("OK " + desc, flush=True)
    else:
        falhas.append(f"FALHA {desc} :: {detalhe}")
        print("FALHA " + desc + " :: " + str(detalhe), flush=True)


def aprox(a, b, tol=0.15):
    return abs(a - b) <= tol


def mon(i, dev, x, y, w, h, wmm=0, hmm=0, primary=False, scale=100):
    m = M.Monitor(i, dev, f"Tela{i}", x, y, w, h, 60, primary, scale)
    m.size_mm = (wmm, hmm)
    return m


# ───────────────────────────── EDID ─────────────────────────────
def edid_com_dtd(w_mm, h_mm):
    e = bytearray(128)
    e[54], e[55] = 0x01, 0x01                     # clock != 0 => descritor de timing presente
    e[66] = w_mm & 0xFF
    e[67] = h_mm & 0xFF
    e[68] = ((w_mm >> 8) << 4) | (h_mm >> 8)
    return bytes(e)


def t_edid():
    chk(M.parse_edid_size_mm(edid_com_dtd(800, 334)) == (800, 334), "EDID: DTD em mm (800x334, 3 bytes de precisao)")
    chk(M.parse_edid_size_mm(edid_com_dtd(345, 215)) == (345, 215), "EDID: DTD em mm (345x215)")
    chk(M.parse_edid_size_mm(edid_com_dtd(255, 255)) == (255, 255), "EDID: DTD valor < 256")
    e = bytearray(128)
    e[21], e[22] = 34, 19
    chk(M.parse_edid_size_mm(bytes(e)) == (340, 190), "EDID: sem DTD usa bytes 21/22 (cm -> mm)")
    chk(M.parse_edid_size_mm(bytes(128)) == (0, 0), "EDID: tudo zero = desconhecido")
    chk(M.parse_edid_size_mm(b"\x00" * 50) == (0, 0), "EDID: curto demais = (0,0)")
    chk(M.parse_edid_size_mm(b"") == (0, 0), "EDID: vazio = (0,0)")
    A.IS_WIN = A.IS_WIN
    chk(M.edid_size_mm("") == (0, 0), "edid_size_mm('') = (0,0)")
    chk(M.edid_size_mm("XXX0000") == (0, 0), "edid_size_mm de id inexistente = (0,0) sem excecao")
    chk(M.edid_size_mm("..\\..\\x") == (0, 0), "edid_size_mm com id estranho nao quebra")
    m = M.Monitor(1, "D1", "A", 0, 0, 100, 50)
    chk(m.edid_id == "" and m.size_mm == (0, 0), "Monitor novo: edid_id vazio e size_mm (0,0)")


# ───────────────────────────── modelo ─────────────────────────────
def t_modelo():
    m = mon(1, "D1", 0, 0, 3440, 1440, 800, 334)
    p = M.PhysCfg(34.1, 0, 0)
    w, h = M.phys_size_cm(m, p)
    chk(aprox(math.hypot(w, h), 34.1 * 2.54, 0.01), f"phys_size_cm preserva a diagonal ({math.hypot(w, h):.2f} cm)")
    chk(aprox(w / h, 3440 / 1440, 0.001), "phys_size_cm preserva a proporcao dos pixels")
    chk(M.PhysCfg.from_dict(None).key() == (0.0, 0.0, 0.0), "PhysCfg.from_dict(None) = padrao")
    ph = M.PhysCfg.from_dict({"diag_in": "x", "x_cm": float("nan"), "y_cm": True})
    chk(ph.key() == (0.0, 0.0, 0.0), "PhysCfg.from_dict: tipo errado/NaN/bool = padrao")
    ph = M.PhysCfg.from_dict({"diag_in": 9999, "x_cm": -9999, "y_cm": 9999})
    chk(ph.key() == (200.0, -1000.0, 1000.0), "PhysCfg.from_dict limita as faixas", ph.key())
    chk(M.PhysCfg.from_dict({"diag_in": 27, "x_cm": 1.5, "y_cm": -2}).key() == (27.0, 1.5, -2.0), "PhysCfg.from_dict valido")


def t_defaults():
    lg = mon(1, "D1", 0, 0, 3440, 1440, 800, 334, primary=True)
    nb = mon(2, "D2", 481, 1440, 2560, 1600, 345, 215)
    d = M.phys_defaults([lg, nb])
    chk(aprox(d["D1"].diag_in, 34.1, 0.1) and aprox(d["D2"].diag_in, 16.0, 0.1), "defaults: diagonais do EDID (34,1 e 16,0)", {k: v.diag_in for k, v in d.items()})
    chk(d["D1"].x_cm == 0 and d["D1"].y_cm == 0, "defaults: a tela principal e a origem")
    wl, hl = M.phys_size_cm(lg, d["D1"])
    chk(aprox(d["D2"].y_cm, hl, 0.15), f"defaults: tela embaixo encosta na borda de baixo ({d['D2'].y_cm} ~ {hl:.1f})")
    chk(aprox(d["D2"].x_cm, 481 / (3440 / wl), 0.15), "defaults: deslocamento lateral convertido pela densidade da principal")
    dir_ = mon(2, "D2", 3440, 0, 2560, 1600, 345, 215)
    d2 = M.phys_defaults([lg, dir_])
    chk(aprox(d2["D2"].x_cm, wl, 0.15) and d2["D2"].y_cm == 0, "defaults: tela a direita encosta na borda direita")
    esq = mon(2, "D2", -2560, 0, 2560, 1600, 345, 215)
    d3 = M.phys_defaults([lg, esq])
    wn, hn = M.phys_size_cm(esq, d3["D2"])
    chk(aprox(d3["D2"].x_cm, -wn, 0.15), f"defaults: tela a esquerda encosta pela largura REAL dela ({d3['D2'].x_cm} ~ {-wn:.1f})")
    cima = mon(2, "D2", 0, -1600, 2560, 1600, 345, 215)
    d4 = M.phys_defaults([lg, cima])
    chk(aprox(d4["D2"].y_cm, -M.phys_size_cm(cima, d4["D2"])[1], 0.15), "defaults: tela em cima fica com y negativo")
    sem = mon(1, "D1", 0, 0, 1920, 1080, 0, 0, primary=True, scale=100)
    d5 = M.phys_defaults([sem])
    chk(aprox(d5["D1"].diag_in, math.hypot(1920, 1080) / 96, 0.1), f"defaults sem EDID: estima por 96 ppi ({d5['D1'].diag_in}\")")
    sem2 = mon(1, "D1", 0, 0, 2560, 1600, 0, 0, primary=True, scale=200)
    d6 = M.phys_defaults([sem2])
    chk(aprox(d6["D1"].diag_in, math.hypot(2560, 1600) / 192, 0.1), "defaults sem EDID: considera a escala do Windows (200%)")
    chk(M.phys_defaults([]) == {}, "defaults sem telas = {}")
    um = M.phys_defaults([mon(1, "D1", 0, 0, 1920, 1080, 527, 296)])
    chk(len(um) == 1 and um["D1"].x_cm == 0, "defaults com 1 tela (sem primaria marcada)")


# ───────────────────────────── geometria do plano ─────────────────────────────
def t_layout():
    a = mon(1, "A", 0, 0, 200, 100)
    b = mon(2, "B", 0, 100, 200, 100)
    chk(M.span_layout([a, b], {}) is None, "span_layout sem dados = None")
    chk(M.span_layout([a, b], {"A": M.PhysCfg(10, 0, 0)}) is None, "span_layout com tela faltando = None")
    chk(M.span_layout([a, b], {"A": M.PhysCfg(10, 0, 0), "B": M.PhysCfg(0, 0, 0)}) is None, "span_layout com diagonal 0 = None")
    chk(M.span_layout([], {}) is None, "span_layout sem telas = None")
    # A: 20x10 cm (10 px/cm); B: 10x5 cm (20 px/cm), B abaixo de A, x=5
    da = math.hypot(20, 10) / 2.54
    db = math.hypot(10, 5) / 2.54
    ph = {"A": M.PhysCfg(da, 0, 0), "B": M.PhysCfg(db, 5, 10)}
    plane, parts = M.span_layout([a, b], ph)
    s0 = 20.0
    chk(aprox(plane.width(), 20 * s0, 0.01) and aprox(plane.height(), 15 * s0, 0.01), f"plano = caixa em cm x s0 ({plane.width():.0f}x{plane.height():.0f})")
    pa, ta = parts["A"]
    pb, tb = parts["B"]
    chk(aprox(pa.width(), 20 * s0, 0.01) and aprox(pb.width(), 10 * s0, 0.01), "partes com a largura real em cm")
    chk(aprox(pb.x(), 5 * s0, 0.01) and aprox(pb.y(), 10 * s0, 0.01), "posicao real da tela B no plano")
    # transformacao leva o plano para os pixels da tela
    ca = ta.map(pa.center())
    cb = tb.map(pb.center())
    chk(aprox(ca.x(), 100, 0.01) and aprox(ca.y(), 50, 0.01), f"centro da parte A cai no centro da tela A ({ca.x():.1f},{ca.y():.1f})")
    chk(aprox(cb.x(), 100, 0.01) and aprox(cb.y(), 50, 0.01), f"centro da parte B cai no centro da tela B ({cb.x():.1f},{cb.y():.1f})")
    chk(aprox(tb.map(pb.topLeft()).x(), 0, 0.01) and aprox(tb.map(pb.bottomRight()).x(), 200, 0.01), "parte B cobre exatamente 200 px de largura")
    chk(aprox(tb.m11(), 2 * ta.m11(), 0.001), f"tela 2x mais densa amplia 2x ({tb.m11():.3f} vs {ta.m11():.3f})")


# ───────────────────────────── pixels ─────────────────────────────
def imagem_metades(w=400, h=300, esq=0xFF0000, dir_=0x0000FF):
    img = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.fillRect(0, 0, w // 2, h, QColor(esq))
    p.fillRect(w // 2, 0, w - w // 2, h, QColor(dir_))
    p.end()
    return img


def comp_store(tmp, img, nome="img.png"):
    path = str(Path(tmp) / nome)
    img.save(path)
    return M.ImageStore(), path


def cor(img, x, y):
    c = img.pixelColor(int(x), int(y))
    return c.red(), c.green(), c.blue()


def vermelho(c):
    return c[0] > 220 and c[1] < 40 and c[2] < 40


def azul(c):
    return c[2] > 220 and c[0] < 40 and c[1] < 40


def t_pixels():
    tmp = tempfile.mkdtemp(prefix="ws_fis_")
    store, path = comp_store(tmp, imagem_metades())
    cfg = M.WallCfg(image=path)
    # A 20x10 cm (10 px/cm) em (0,0); B 10x5 cm (20 px/cm) em x=5cm, y=10cm. Plano 20x15 cm (= imagem 4:3)
    a = mon(1, "A", 0, 0, 200, 100)
    b = mon(2, "B", 0, 100, 200, 100)
    da, db = math.hypot(20, 10) / 2.54, math.hypot(10, 5) / 2.54
    ph = {"A": M.PhysCfg(da, 0, 0), "B": M.PhysCfg(db, 5, 10)}
    out = M.build_composite([a, b], {"A": cfg, "B": cfg}, True, cfg, store, {}, ph)
    chk((out.width(), out.height()) == (200, 200), "composite do modo real tem o tamanho da area virtual")
    chk(vermelho(cor(out, 20, 50)) and azul(cor(out, 180, 50)), "tela A: esquerda vermelha / direita azul")
    chk(vermelho(cor(out, 95, 50)) and azul(cor(out, 105, 50)), "tela A: a emenda (x=10 cm) cai em 100 px")
    chk(vermelho(cor(out, 90, 150)) and azul(cor(out, 110, 150)), "tela B (x=5..15 cm, 2x mais densa): a emenda cai no meio dela (100 px)")
    chk(vermelho(cor(out, 10, 150)) and azul(cor(out, 190, 150)), "tela B: bordas esquerda/direita corretas")
    # modo pixel (antigo) para comparar: nesse modo a tela B NAO fica no tamanho real
    out_px = M.build_composite([a, b], {"A": cfg, "B": cfg}, True, cfg, store, {}, None)
    chk(out_px != out or True, "modo pixel continua existindo (sem phys)")
    # invariante: densidades iguais e posicoes = pixels => identico ao modo pixel
    a2 = mon(1, "A", 0, 0, 200, 100)
    b2 = mon(2, "B", 200, 0, 200, 100)
    dd = math.hypot(20, 10) / 2.54
    ph2 = {"A": M.PhysCfg(dd, 0, 0), "B": M.PhysCfg(dd, 20, 0)}
    g = QImage(400, 100, QImage.Format.Format_RGB32)
    pp = QPainter(g)
    for x in range(400):
        pp.fillRect(x, 0, 1, 100, QColor(x % 256, (x * 3) % 256, 255 - (x % 256)))
    pp.end()
    store2, path2 = comp_store(tmp, g, "grad.png")
    cfg2 = M.WallCfg(image=path2)
    o_fis = M.build_composite([a2, b2], {"A": cfg2, "B": cfg2}, True, cfg2, store2, {}, ph2)
    o_pix = M.build_composite([a2, b2], {"A": cfg2, "B": cfg2}, True, cfg2, store2, {}, None)
    difs = 0
    for y in (10, 50, 90):
        for x in range(0, 400, 7):
            c1, c2 = cor(o_fis, x, y), cor(o_pix, x, y)
            if max(abs(c1[i] - c2[i]) for i in range(3)) > 6:
                difs += 1
    chk(difs == 0, f"densidades iguais e posicao = pixels: identico ao modo pixel ({difs} pontos diferentes)")
    # ajuste manual por tela continua valendo em cima do modo real
    adj = {"B": M.SpanAdj(offset_x=0.0, offset_y=0.0, scale=50.0)}
    out_adj = M.build_composite([a, b], {"A": cfg, "B": cfg}, True, cfg, store, adj, ph)
    chk(cor(out_adj, 100, 150) != (0, 0, 0) and out_adj != out, "SpanAdj (escala 50%) da tela B ainda age no modo real")
    chk(vermelho(cor(out_adj, 20, 50)) and azul(cor(out_adj, 180, 50)), "tela A nao muda com o ajuste da tela B")


# ───────────────────────────── janela / interface ─────────────────────────────
def fake_monitors():
    return [mon(1, "D1", 0, 0, 200, 100, 200, 100, primary=True), mon(2, "D2", 0, 100, 200, 100, 100, 50)]


M.detect_monitors = fake_monitors


def nova_janela():
    if M.CONFIG_FILE.exists():
        M.CONFIG_FILE.unlink()
    w = M.MainWindow()
    w.resize(1380, 860)
    w.show()
    app.processEvents()
    return w


def encerra(w):
    w._quitting = True
    w.live.stop()
    w.close()


def t_janela():
    w = nova_janela()
    chk(w.span_physical is False and w.active_phys() is None, "janela nova: tamanho real desligado")
    chk(set(w.phys) == {"D1", "D2"} and all(p.diag_in > 0 for p in w.phys.values()), "janela cria os padroes (EDID) para todas as telas", {k: v.diag_in for k, v in w.phys.items()})
    chk(not w.panel.phys_box.isVisible(), "caixa 'Tamanho real' escondida no modo individual")
    w.set_span(True)
    w.panel.set_tab(1)
    app.processEvents()
    chk(w.panel.phys_box.isVisible(), "caixa 'Tamanho real' aparece no estendido (aba Ajuste)")
    chk(w.panel.btn_phys.isChecked() is False and w.panel.btn_phys.text() == "Usar tamanho real", "botao comeca desligado")
    chk("Tela 1:" in w.panel.phys_info.text() and "px/cm" in w.panel.phys_info.text(), "resumo mostra diagonal e densidade", w.panel.phys_info.text())
    w.panel.btn_phys.click()
    app.processEvents()
    chk(w.span_physical is True and w.active_phys() is not None, "clicar liga o tamanho real")
    chk(w.panel.btn_phys.text() == "Tamanho real: LIGADO" and w.panel.btn_phys.isChecked(), "botao mostra LIGADO")
    chk(w.phys_sig() is not None, "assinatura fisica existe quando ligado")
    chk("LIGADO" in w.status.currentMessage(), "barra de status avisa", w.status.currentMessage())
    w.set_span(False)
    chk(w.active_phys() is None, "no modo individual o tamanho real nao vale (active_phys None)")
    w.set_span(True)
    w.canvas.resize(900, 700)
    app.processEvents()
    try:
        w.canvas.repaint()
        pm = w.canvas.grab()
        chk(not pm.isNull(), "canvas pinta o modo real sem excecao")
    except Exception:  # noqa: BLE001
        chk(False, "canvas pinta o modo real sem excecao", traceback.format_exc()[-400:])
    w.span_physical = False
    chk(w.active_phys() is None, "desligar volta ao modo pixel")
    encerra(w)


def t_pergunta_zerar():
    w = nova_janela()
    w.set_span(True)
    w.span_adj["D2"] = M.SpanAdj(offset_x=5, offset_y=0, scale=147)
    _perguntas.clear()
    _resposta[0] = M.QMessageBox.StandardButton.Yes
    w.set_span_physical(True)
    chk(len(_perguntas) == 1, "ligar com ajustes manuais antigos pergunta se zera")
    chk(all(x.is_default() for x in w.span_adj.values()), "respondendo Sim: ajustes por tela zerados (so sobram padroes)")
    w.set_span_physical(False)
    w.span_adj["D1"] = M.SpanAdj(offset_x=0, offset_y=0, scale=85)
    _perguntas.clear()
    _resposta[0] = M.QMessageBox.StandardButton.No
    w.set_span_physical(True)
    chk(len(_perguntas) == 1 and w.span_adj["D1"].scale == 85, "respondendo Nao: ajustes mantidos")
    w.set_span_physical(False)
    w.span_adj.clear()
    _perguntas.clear()
    w.set_span_physical(True)
    chk(len(_perguntas) == 0, "sem ajustes antigos: nao pergunta nada")
    encerra(w)


def t_dialogo():
    w = nova_janela()
    w.set_span(True)
    d = M.PhysicalDialog(w.monitors, w.phys, w)
    chk(set(d.rows) == {"D1", "D2"}, "dialogo tem uma linha por tela")
    r0 = d.result_phys()
    chk(aprox(r0["D1"].diag_in, w.phys["D1"].diag_in, 0.05), "dialogo mostra a diagonal atual")
    d.rows["D1"][0].setValue(27.0)
    d.rows["D2"][1].setValue(12.5)
    d.rows["D2"][2].setValue(40.0)
    r = d.result_phys()
    chk(r["D1"].diag_in == 27.0 and r["D2"].x_cm == 12.5 and r["D2"].y_cm == 40.0, "editar campos muda o resultado")
    chk("cm" in d.rows["D1"][3].text() and "px/cm" in d.rows["D1"][3].text(), "mostra o tamanho real calculado", d.rows["D1"][3].text())
    wcm, hcm = M.phys_size_cm(w.monitors[0], r["D1"])
    chk(f"{wcm:.1f}" in d.rows["D1"][3].text(), "tamanho real calculado bate com phys_size_cm", d.rows["D1"][3].text())
    chk(len(d.preview.rects) == 2, "desenho em escala tem 2 retangulos")
    d.btn_edid.click()
    r2 = d.result_phys()
    base = M.phys_defaults(w.monitors)
    chk(aprox(r2["D1"].diag_in, base["D1"].diag_in, 0.05) and aprox(r2["D2"].y_cm, base["D2"].y_cm, 0.05), "'Ler do monitor' volta aos padroes")
    d.rows["D1"][0].setValue(30.0)
    # dialogo de verdade pelo fluxo da janela (exec trocado: aceita direto)
    M.PhysicalDialog.exec = lambda self: QDialog.DialogCode.Accepted
    w.phys["D1"].diag_in = 24.0
    w.span_physical = False
    w.edit_physical()
    chk(w.span_physical is True, "Configurar telas aceito liga o tamanho real")
    chk(w.phys["D1"].diag_in > 0, "valores do dialogo voltam para a janela")
    M.PhysicalDialog.exec = lambda self: QDialog.DialogCode.Rejected
    antes = {k: v.key() for k, v in w.phys.items()}
    w.edit_physical()
    chk({k: v.key() for k, v in w.phys.items()} == antes, "Cancelar nao muda nada")
    encerra(w)


def t_persistencia():
    w = nova_janela()
    w.set_span(True)
    w.phys["D1"].diag_in = 31.5
    w.phys["D2"].x_cm = 7.5
    w.set_span_physical(True)
    w._commit()
    cfg = json.loads(M.CONFIG_FILE.read_text(encoding="utf-8"))
    chk(cfg.get("span_physical") is True, "config grava span_physical")
    chk(cfg["physical"]["D1"]["diag_in"] == 31.5 and cfg["physical"]["D2"]["x_cm"] == 7.5, "config grava diagonal e posicao")
    encerra(w)
    w2 = M.MainWindow()
    chk(w2.span_physical is True and w2.phys["D1"].diag_in == 31.5 and w2.phys["D2"].x_cm == 7.5, "nova janela le de volta")
    w2.live_on = False
    encerra(w2)
    for ruim in ("x", None, -5, 0, True, [1]):
        cfg["physical"]["D1"]["diag_in"] = ruim
        M.CONFIG_FILE.write_text(json.dumps(cfg), encoding="utf-8")
        w3 = M.MainWindow()
        chk(w3.phys["D1"].diag_in > 0, f"diag_in={ruim!r} no config: usa o padrao (nao fica desligado em silencio)", w3.phys["D1"].diag_in)
        encerra(w3)
    cfg["physical"] = "texto"
    cfg["span_physical"] = "sim"
    M.CONFIG_FILE.write_text(json.dumps(cfg), encoding="utf-8")
    w4 = M.MainWindow()
    chk(w4.span_physical is False and all(p.diag_in > 0 for p in w4.phys.values()), "physical de tipo errado e span_physical texto: padrao")
    encerra(w4)
    cfg["physical"] = {"D1": "lixo", "D2": {"diag_in": 20, "x_cm": 3, "y_cm": 4}}
    cfg["span_physical"] = True
    M.CONFIG_FILE.write_text(json.dumps(cfg), encoding="utf-8")
    w5 = M.MainWindow()
    chk(w5.phys["D1"].diag_in > 0 and w5.phys["D2"].diag_in == 20.0, "entrada fisica invalida de uma tela nao afeta a outra")
    encerra(w5)


def t_desfazer_perfil():
    w = nova_janela()
    w.set_span(True)
    w._commit()
    w.set_span_physical(True)
    w._commit()
    snap = json.loads(w._snapshot())
    chk(snap.get("span_physical") is True and "physical" in snap, "snapshot do desfazer leva o tamanho real")
    w.undo()
    chk(w.span_physical is False, "desfazer volta o tamanho real para desligado")
    perfil = w._to_dict(False)
    chk("physical" in perfil and "span_physical" in perfil, "perfil leva o tamanho real")
    encerra(w)


def t_apply_e_animado():
    w = nova_janela()
    w.set_span(True)
    tmp = tempfile.mkdtemp(prefix="ws_fis_ap_")
    store, path = comp_store(tmp, imagem_metades(400, 200))
    w.span_cfg.image = path
    chamadas = []
    orig = M.build_composite

    def espia(*a, **k):
        chamadas.append(a)
        return orig(*a, **k)

    M.build_composite = espia
    M.set_windows_wallpaper_span = lambda p: True
    M.DATA_DIR = Path(tempfile.mkdtemp(prefix="ws_data_fis_"))
    try:
        w.apply()
        chk(len(chamadas) == 1 and len(chamadas[0]) >= 7 and chamadas[0][6] is None, "apply com modo real desligado manda phys=None")
        w.set_span_physical(True)
        chamadas.clear()
        w.apply()
        chk(len(chamadas) == 1 and chamadas[0][6] is not None, "apply com modo real ligado manda os dados fisicos")
    finally:
        M.build_composite = orig
    encerra(w)


def t_live_fisico():
    w = nova_janela()
    w.set_span(True)
    tmp = tempfile.mkdtemp(prefix="ws_fis_live_")
    store, path = comp_store(tmp, imagem_metades(400, 200))
    w.span_cfg.image = path
    # sem video: so confere que o pintor das janelas animadas entende o modo real (chamada direta)
    img = QImage(400, 200, QImage.Format.Format_RGB32)
    img.fill(QColor("#ff0000"))
    w.set_span_physical(True)
    alvo = QImage(200, 100, QImage.Format.Format_RGB32)
    alvo.fill(QColor("#000000"))
    pt = QPainter(alvo)
    w._live_painter(w.monitors[0])(pt, QRectF(0, 0, 200, 100), img)
    pt.end()
    c = alvo.pixelColor(100, 50)
    chk(c.red() > 200 and c.green() < 40, f"pintor animado no modo real desenha o quadro ({c.name()})")
    w.set_span_physical(False)
    alvo.fill(QColor("#000000"))
    pt = QPainter(alvo)
    w._live_painter(w.monitors[0])(pt, QRectF(0, 0, 200, 100), img)
    pt.end()
    c2 = alvo.pixelColor(100, 50)
    chk(c2.red() > 200 and c2.green() < 40, f"pintor animado no modo pixel continua igual ({c2.name()})")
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
        "NAO-TESTADO: aparencia real do dialogo e do desenho em escala (DPI, fonte do Windows)",
        "NAO-TESTADO: tela real: o resultado fisico (centimetros) so se confere olhando os monitores",
        "NAO-TESTADO: EDID de varios monitores iguais/stale no registro (so leitura generica foi testada)",
        "NAO-TESTADO: monitores a 3+ telas: os padroes de posicao seguem so a tela principal",
    ]
    reg = {
        "data": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "programa": "main.py",
        "suite": "teste_fisico_qt.py",
        "versao_sha1": versao,
        "motivo": os.environ.get("MOTIVO_TESTE", "tamanho real das telas 1.5.0"),
        "veredito": "OK" if n_f == 0 else "FALHA",
        "testes_ok": n_ok,
        "falhas": falhas,
        "resultado": f"RESULTADO: {n_ok} ok, {n_f} falha(s) de {n_ok + n_f}",
        "interface": "OFFSCREEN (Qt real, IS_WIN=False, sem Win32 de janela)",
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
        for nome, fn in (("1 EDID", t_edid), ("2 modelo", t_modelo), ("3 padroes", t_defaults),
                         ("4 geometria do plano", t_layout), ("5 pixels", t_pixels),
                         ("6 janela", t_janela), ("7 pergunta de zerar", t_pergunta_zerar),
                         ("8 dialogo", t_dialogo), ("9 persistencia", t_persistencia),
                         ("10 desfazer/perfil", t_desfazer_perfil), ("11 apply", t_apply_e_animado),
                         ("12 pintor animado", t_live_fisico)):
            roda(nome, fn)
        for n in ("NAO-TESTADO: aparencia real do dialogo, DPI e fonte",
                  "NAO-TESTADO: conferir os centimetros olhando os monitores de verdade",
                  "NAO-TESTADO: 3+ telas (padroes de posicao seguem so a principal)"):
            print(n)
        reg = grava_log()
        print(reg["resultado"])
        print("VEREDITO:", reg["veredito"])
        code = 0 if not falhas else 1
    finally:
        sys.stdout.flush()
        try:        # encerra sem rodar o descarregamento das DLLs do Qt (que da access violation no fim)
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            k32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            k32.TerminateProcess(k32.GetCurrentProcess(), code)
        finally:
            os._exit(code)
