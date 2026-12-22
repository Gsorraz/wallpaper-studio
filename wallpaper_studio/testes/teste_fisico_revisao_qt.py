# Testes extras da revisao do TAMANHO REAL (main.py 1.5.0): 3 telas, diagonais extremas, X/Y negativos,
# monitor 0x0. Qt offscreen, sem janela real, sem Win32, APPDATA temporario. Nao toca no registro.
import json
import math
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ws_appdata_revisao_")
PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
sys.path.insert(0, str(PROJ))
T0 = time.time()

import animado as A  # noqa: E402

A.IS_WIN = False

from PySide6.QtWidgets import QApplication  # noqa: E402

import main as M  # noqa: E402

app = QApplication.instance() or QApplication(["teste_revisao"])

ok_list, falhas = [], []


def chk(cond, desc, detalhe=""):
    if cond:
        ok_list.append(desc)
        print("OK " + desc, flush=True)
    else:
        falhas.append(desc)
        print("FALHA " + desc + (f" | {detalhe}" if detalhe != "" else ""), flush=True)


def aprox(a, b, tol=0.15):
    return abs(a - b) <= tol


def mon(i, dev, x, y, w, h, wmm=0, hmm=0, primary=False, scale=100):
    m = M.Monitor(i, dev, f"Tela{i}", x, y, w, h, 60, primary, scale)
    m.size_mm = (wmm, hmm)
    return m


def cantos_ok(lay, mons):
    """Cada transformacao leva o canto da parte do plano exatamente ao retangulo (0,0)-(w,h) da tela."""
    _, parts = lay
    ruins = []
    for m in mons:
        part, tf = parts[m.device]
        a, b = tf.map(part.topLeft()), tf.map(part.bottomRight())
        if not (aprox(a.x(), 0, 0.01) and aprox(a.y(), 0, 0.01)
                and aprox(b.x(), m.w, 0.01) and aprox(b.y(), m.h, 0.01)):
            ruins.append((m.device, round(a.x(), 2), round(a.y(), 2), round(b.x(), 2), round(b.y(), 2)))
    return not ruins, ruins


def t_tres_telas():
    lg = mon(1, "D1", 0, 0, 3440, 1440, 800, 334, primary=True)
    nb = mon(2, "D2", 481, 1440, 2560, 1600, 345, 215)
    t3 = mon(3, "D3", 3440, 0, 1920, 1080, 527, 296)
    mons = [lg, nb, t3]
    lay = M.span_layout(mons, M.phys_defaults(mons))
    chk(lay is not None, "3 telas (LG + notebook embaixo + 3a a direita): layout existe")
    if lay is None:
        return
    plane, parts = lay
    chk(math.isfinite(plane.width()) and math.isfinite(plane.height()), "3 telas: plano finito")
    okc, ruins = cantos_ok(lay, mons)
    chk(okc, "3 telas: cada transformacao leva a parte ao retangulo exato da tela", ruins)
    sobre = []
    itens = list(parts.items())
    for i in range(len(itens)):
        for j in range(i + 1, len(itens)):
            r = itens[i][1][0].intersected(itens[j][1][0])
            if r.width() > 1e-6 and r.height() > 1e-6:
                sobre.append((itens[i][0], itens[j][0]))
    chk(not sobre, "3 telas: partes do plano nao se sobrepoem", sobre)


def t_diagonais_extremas():
    for diag in (0.5, 150.0):
        a = mon(1, "A", 0, 0, 1920, 1080)
        b = mon(2, "B", 1920, 0, 2560, 1600)
        lay = M.span_layout([a, b], {"A": M.PhysCfg(diag, 0, 0), "B": M.PhysCfg(16.0, 1.0, 0.0)})
        if lay is None:
            chk(False, f"diagonal {diag} extrema: layout existe")
            continue
        okc, ruins = cantos_ok(lay, [a, b])
        chk(okc and math.isfinite(lay[0].width()) and math.isfinite(lay[0].height()),
            f"diagonal {diag}\" extrema: plano finito e transformacao exata", ruins)


def t_x_negativo():
    lg = mon(1, "D1", 0, 0, 3440, 1440, 800, 334, primary=True)
    neg = mon(2, "N", -2560, 0, 2560, 1600, 345, 215)
    lay = M.span_layout([lg, neg], {"D1": M.PhysCfg(34.1, 0, 0), "N": M.PhysCfg(16.0, -30.0, -5.0)})
    if lay is None:
        chk(False, "X/Y negativos: layout existe")
        return
    okc, ruins = cantos_ok(lay, [lg, neg])
    p_n = lay[1]["N"][0]
    chk(okc, "X/Y negativos: transformacao exata", ruins)
    chk(aprox(p_n.x(), 0, 0.01) and aprox(p_n.y(), 0, 0.01),
        "X/Y negativos: a tela mais a esquerda/acima comeca na origem do plano", (p_n.x(), p_n.y()))


def t_zero_por_zero():
    z = mon(1, "Z", 0, 0, 0, 0, primary=True)
    try:
        M.span_layout([z], {"Z": M.PhysCfg(10.0, 0, 0)})
        ok_z = True
    except ZeroDivisionError:
        ok_z = False
    chk(ok_z, "monitor 0x0 em span_layout nao quebra (ZeroDivisionError em phys_size_cm; caso degenerado)")
    try:
        M.phys_defaults([z])
        ok_d = True
    except ZeroDivisionError:
        ok_d = False
    chk(ok_d, "monitor 0x0 em phys_defaults nao quebra (ZeroDivisionError; caso degenerado)")


def roda(nome, fn):
    print(f">>> {nome}", flush=True)
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        chk(False, f"{nome}: excecao {type(e).__name__}: {e}")


def grava_log():
    import hashlib
    versao = hashlib.sha1((PROJ / "main.py").read_bytes()).hexdigest()[:8].upper()
    n_ok, n_f = len(ok_list), len(falhas)
    reg = {
        "data": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "programa": "main.py",
        "suite": "teste_fisico_revisao_qt.py",
        "versao_sha1": versao,
        "motivo": os.environ.get("MOTIVO_TESTE", "revisao tamanho real 1.5.0"),
        "veredito": "OK" if n_f == 0 else "FALHA",
        "testes_ok": n_ok,
        "falhas": falhas,
        "resultado": f"RESULTADO: {n_ok} ok, {n_f} falha(s) de {n_ok + n_f}",
        "interface": "OFFSCREEN (Qt real, IS_WIN=False, sem Win32 de janela)",
        "tempo_s": round(time.time() - T0, 1),
    }
    log = PASTA_TESTES / "logs" / "execucoes.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    return reg


if __name__ == "__main__":
    for nome, fn in (("3 telas", t_tres_telas), ("diagonais extremas", t_diagonais_extremas),
                     ("X/Y negativos", t_x_negativo), ("monitor 0x0", t_zero_por_zero)):
        roda(nome, fn)
    reg = grava_log()
    print(reg["resultado"])
    print("VEREDITO:", reg["veredito"])
    sys.exit(0 if reg["veredito"] == "OK" else 1)
