# Teste com PySide6 REAL (offscreen). Nao cria janela, nao toca mouse, nao aplica papel de parede.
# Usa APPDATA temporario. Importa main.py de verdade. Grava registro em logs\execucoes.jsonl.
import os
import sys
import time
import json
import hashlib
import tempfile
import traceback
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
_tmp_appdata = tempfile.mkdtemp(prefix="ws_appdata_")
os.environ["APPDATA"] = _tmp_appdata

PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
sys.path.insert(0, str(PROJ))
T0 = time.time()

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter
from PySide6.QtWidgets import QApplication

import main as M  # noqa: E402  importa de verdade (sem janela: nada e criado no import)

app = QApplication.instance() or QApplication(["teste_qt"])

# Qt offscreen nao enumera as fontes do Windows: carrega as Segoe para medir como no PC real
from PySide6.QtGui import QFontDatabase as _QFD
for _f in ("segoeui.ttf", "segoeuib.ttf", "SegoeIcons.ttf", "segmdl2.ttf", "seguisym.ttf", "seguiemj.ttf"):
    _fp = "C:/Windows/Fonts/" + _f
    if os.path.exists(_fp):
        _QFD.addApplicationFont(_fp)

ok_list, falhas, nao_testado = [], [], []
TMP = Path(tempfile.mkdtemp(prefix="ws_qt_"))


def chk(cond, desc, detalhe=""):
    if cond:
        ok_list.append(desc)
        print("OK " + desc)
    else:
        falhas.append(f"FALHA {desc} :: {detalhe}")
        print("FALHA " + desc + " :: " + str(detalhe))


def cor(img, x, y):
    c = img.pixelColor(x, y)
    return (c.red(), c.green(), c.blue())


def perto_cor(c, esperado, tol=12):
    return all(abs(a - b) <= tol for a, b in zip(c, esperado))


RED, GREEN, BLUE, BLACK = (255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 0, 0)


def png_solido(nome, w, h, cor):
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(*cor))
    p = str(TMP / nome)
    assert img.save(p, "PNG"), "save PNG falhou"
    return p


def png_metade(nome, w, h, esq, dir_):
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(*dir_))
    pr = QPainter(img)
    pr.fillRect(0, 0, w // 2, h, QColor(*esq))
    pr.end()
    p = str(TMP / nome)
    img.save(p, "PNG")
    return p


def roda(nome, fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        falhas.append(f"FALHA {nome} :: EXCECAO {type(e).__name__}: {e}")
        print(f"FALHA {nome} :: EXCECAO {e}")
        traceback.print_exc()


store = M.ImageStore()


def comp_mono(cfg, w=100, h=100):
    mon = M.Monitor(index=0, device=r"\\.\DISPLAY1", name="t", x=0, y=0, w=w, h=h)
    return M.build_composite([mon], {mon.device: cfg}, False, None, store)


# ── 1. Pixels: fill/fit/stretch/tile/center/offset/scale/flip ───────────────
def t_pixels_modos():
    split = png_metade("metade.png", 40, 20, RED, BLUE)
    cfg = M.WallCfg(image=split, mode="stretch", bg="#00ff00")
    im = comp_mono(cfg)
    chk(im.width() == 100 and im.height() == 100, "composite 100x100 de 1 tela")
    chk(perto_cor(cor(im, 10, 50), RED), "stretch: esquerda vermelha", cor(im, 10, 50))
    chk(perto_cor(cor(im, 90, 50), BLUE), "stretch: direita azul", cor(im, 90, 50))

    cfg = M.WallCfg(image=split, mode="fill", bg="#00ff00")
    im = comp_mono(cfg)
    chk(perto_cor(cor(im, 40, 50), RED) and perto_cor(cor(im, 60, 50), BLUE),
        "fill: corta sobra, divisao em x=50", (cor(im, 40, 50), cor(im, 60, 50)))
    chk(perto_cor(cor(im, 10, 10), RED), "fill: cobre a tela toda (canto)", cor(im, 10, 10))

    cfg = M.WallCfg(image=split, mode="fit", bg="#00ff00")
    im = comp_mono(cfg)
    chk(perto_cor(cor(im, 10, 50), RED) and perto_cor(cor(im, 90, 50), BLUE),
        "fit: imagem inteira na largura", (cor(im, 10, 50), cor(im, 90, 50)))
    chk(perto_cor(cor(im, 10, 5), GREEN) and perto_cor(cor(im, 10, 95), GREEN),
        "fit: sobra em cima/embaixo vira cor de fundo", (cor(im, 10, 5), cor(im, 10, 95)))

    cfg = M.WallCfg(image=split, mode="center", bg="#00ff00")
    im = comp_mono(cfg)
    chk(perto_cor(cor(im, 35, 50), RED) and perto_cor(cor(im, 65, 50), BLUE),
        "center: tamanho original no centro (40x20)", (cor(im, 35, 50), cor(im, 65, 50)))
    chk(perto_cor(cor(im, 5, 5), GREEN), "center: fora da imagem = fundo", cor(im, 5, 5))

    cfg = M.WallCfg(image=split, mode="tile", bg="#00ff00")
    im = comp_mono(cfg)
    a = [cor(im, x, 50) for x in (5, 15, 25)]
    b = [cor(im, x + 40, 50) for x in (5, 15, 25)]
    chk(a == b, "tile: repete a cada 40px (periodico)", (a, b))
    chk(all(perto_cor(c, RED) or perto_cor(c, BLUE) for c in a),
        "tile: so cores da imagem (sem fundo)", a)

    cfg = M.WallCfg(image=split, mode="stretch", scale=50.0, bg="#00ff00")
    im = comp_mono(cfg)
    chk(perto_cor(cor(im, 10, 50), GREEN) and perto_cor(cor(im, 40, 50), RED)
        and perto_cor(cor(im, 60, 50), BLUE),
        "escala 50%: imagem menor e centralizada", (cor(im, 10, 50), cor(im, 40, 50), cor(im, 60, 50)))

    cfg = M.WallCfg(image=split, mode="stretch", offset_x=50.0, bg="#00ff00")
    im = comp_mono(cfg)
    # tela 100px: rect vai de x=50 a 150 e a divisa cai em x=100 (fora da tela) -> so vermelho visivel
    chk(perto_cor(cor(im, 10, 50), GREEN) and perto_cor(cor(im, 60, 50), RED)
        and perto_cor(cor(im, 90, 50), RED),
        "offset_x 50%: imagem desloca 50px p/ direita (sobra fundo a esquerda)",
        (cor(im, 10, 50), cor(im, 60, 50), cor(im, 90, 50)))

    cfg = M.WallCfg(image=split, mode="stretch", flip_h=True, bg="#00ff00")
    im = comp_mono(cfg)
    chk(perto_cor(cor(im, 10, 50), BLUE) and perto_cor(cor(im, 90, 50), RED),
        "flip_h: troca esquerda/direita", (cor(im, 10, 50), cor(im, 90, 50)))

    cfg = M.WallCfg(image=split, mode="stretch", flip_v=True, bg="#00ff00")
    im = comp_mono(cfg)
    chk(perto_cor(cor(im, 10, 10), RED) and perto_cor(cor(im, 10, 90), RED),
        "flip_v: nao muda divisao vertical (imagem so tem metades em x)",
        (cor(im, 10, 10), cor(im, 10, 90)))


# ── 2. Multi-monitor com x negativo ──────────────────────────────────────────
def t_multi_monitor():
    pr = png_solido("vermelho.png", 64, 64, RED)
    pg = png_solido("verde.png", 64, 64, GREEN)
    m1 = M.Monitor(index=0, device=r"\\.\DISPLAY1", name="esq", x=-1280, y=0, w=1280, h=1024)
    m2 = M.Monitor(index=1, device=r"\\.\DISPLAY2", name="dir", x=0, y=0, w=1920, h=1080, primary=True)
    cfgs = {m1.device: M.WallCfg(image=pr, mode="stretch"),
            m2.device: M.WallCfg(image=pg, mode="stretch")}
    im = M.build_composite([m1, m2], cfgs, False, None, store)
    chk(im.width() == 3200 and im.height() == 1080,
        "bbox com x negativo: 3200x1080", (im.width(), im.height()))
    chk(perto_cor(cor(im, 640, 500), RED), "monitor x=-1280 (esq) pinta vermelho",
        cor(im, 640, 500))
    chk(perto_cor(cor(im, 2240, 500), GREEN), "monitor x=0 (dir) pinta verde",
        cor(im, 2240, 500))
    chk(perto_cor(cor(im, 1279, 500), RED) and perto_cor(cor(im, 1280, 500), GREEN),
        "divisa exata entre telas (x=1279 vermelho, x=1280 verde)",
        (cor(im, 1279, 500), cor(im, 1280, 500)))
    # tela com y negativo: nao precisa; so confere monitor menor que o bbox nao deixa lixo
    span = M.WallCfg(image=pr, mode="stretch")
    im2 = M.build_composite([m1, m2], cfgs, True, span, store)
    chk(perto_cor(cor(im2, 10, 10), RED) and perto_cor(cor(im2, 3190, 1070), RED),
        "modo estender (span): imagem unica cobre o bbox inteiro",
        (cor(im2, 10, 10), cor(im2, 3190, 1070)))


# ── 3. ImageStore com arquivos reais ─────────────────────────────────────────
def t_imagens():
    p = png_solido("pequena.png", 30, 20, RED)
    prev, size = store.preview(p)
    chk(prev is not None and size == (30, 20), "ImageStore: PNG real le tamanho 30x20", size)
    full = store.full(p)
    chk(full is not None and full.width() == 30 and full.height() == 20,
        "ImageStore.full: PNG real 30x20")
    ruim = str(TMP / "corrompido.png")
    Path(ruim).write_bytes(b"isto nao e uma imagem \x00\xff" * 20)
    prev, size = store.preview(ruim)
    chk(prev is None and size == (0, 0), "arquivo corrompido: preview None, sem excecao", size)
    chk(store.full(ruim) is None, "arquivo corrompido: full None, sem excecao")
    chk(store.preview(str(TMP / "nao_existe.png"))[0] is None, "arquivo inexistente: None")
    grande = png_solido("grande.png", 2500, 1000, GREEN)
    prev, size = store.preview(grande)
    chk(size == (2500, 1000), "imagem > PREVIEW_MAX: tamanho original preservado", size)
    chk(prev is not None and max(prev.width(), prev.height()) <= M.ImageStore.PREVIEW_MAX,
        "imagem > PREVIEW_MAX: preview reduzido <= 1800",
        (prev.width() if prev else None, prev.height() if prev else None))
    chk(prev is not None and prev.width() == 1800 and prev.height() == 720,
        "imagem > PREVIEW_MAX: proporcao mantida (1800x720)",
        (prev.width() if prev else None, prev.height() if prev else None))
    th = store.thumb(p)
    chk(th is not None and th.width() == 128 and th.height() == 72, "thumb 128x72 gerado")


# ── 4. Icone e recursos ──────────────────────────────────────────────────────
def t_icone():
    caminho = M.resource_path(M.ICON_NAME)
    chk(caminho.exists(), "resource_path(ICON_NAME) existe", str(caminho))
    ic = M.app_icon()
    chk(isinstance(ic, QIcon) and not ic.isNull(), "app_icon() nao e nulo (QIcon.isNull False)")
    sizes = ic.availableSizes()
    chk(len(sizes) > 0, "app_icon() tem tamanhos disponiveis", sizes)
    pm = ic.pixmap(32, 32)
    chk(not pm.isNull() and pm.width() > 0, "app_icon().pixmap(32) gera imagem",
        (pm.width(), pm.height()))
    chk(QColor(M.ACCENT).isValid(), "ACCENT e cor valida", M.ACCENT)


# ── 5. STYLE ─────────────────────────────────────────────────────────────────
def t_style():
    st = M.STYLE
    chk(isinstance(st, str) and len(st) > 100, "STYLE e string nao vazia", len(st))
    chk(st.count("{") == st.count("}"), "STYLE: chaves balanceadas (f-string sem escape errado)",
        (st.count("{"), st.count("}")))
    chk("{{" not in st and "}}" not in st, "STYLE: sem chaves duplas sobrando")
    try:
        app.setStyleSheet(st)
        chk(app.styleSheet() == st, "STYLE aplicada no QApplication offscreen sem excecao")
    except Exception as e:  # noqa: BLE001
        falhas.append(f"FALHA STYLE aplicar :: {e}")
    app.setStyleSheet("")


# ── 6. Compilacao ────────────────────────────────────────────────────────────
def t_compila():
    src = (PROJ / "main.py").read_text(encoding="utf-8")
    compile(src, "main.py", "exec")
    chk(True, "py_compile (compile em memoria) main.py")


def main():
    roda("pixels modos", t_pixels_modos)
    roda("multi monitor", t_multi_monitor)
    roda("imagens", t_imagens)
    roda("icone", t_icone)
    roda("style", t_style)
    roda("compila", t_compila)
    nao_testado.extend([
        "NAO-TESTADO: janela real (MainWindow, LayoutCanvas, mouse, teclado) - jogo aberto",
        "NAO-TESTADO: QSystemTrayIcon real (menu, Abrir/Aplicar/Sair) - nao criado de proposito",
        "NAO-TESTADO: set_windows_wallpaper_span (registro/SPI) - proibido nesta rodada",
        "NAO-TESTADO: detect_monitors (Win32/Qt real) com monitores reais",
        "NAO-TESTADO: aparencia do STYLE (so aplicado offscreen, sem widget visivel)",
    ])
    total = len(ok_list) + len(falhas)
    res = f"RESULTADO: {len(ok_list)} ok, {len(falhas)} falha(s) de {total}"
    print(res)
    try:
        versao = hashlib.sha1((PROJ / "main.py").read_bytes()).hexdigest()[:8].upper()
        reg = {
            "data": time.strftime("%Y-%m-%d %H:%M:%S"),
            "programa": "main.py",
            "versao_sha1": versao,
            "motivo": "teste Qt REAL offscreen (pixels, ImageStore, icone, STYLE)",
            "veredito": "FALHA" if falhas else "PARCIAL",
            "testes_ok": len(ok_list),
            "falhas": falhas,
            "resultado": res,
            "interface": "PARCIAL: Qt real offscreen sem janela; janela/tray/mouse NAO testados",
            "nao_testado": nao_testado,
            "tempo_s": round(time.time() - T0, 1),
        }
        logs = PASTA_TESTES / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with open(logs / "execucoes.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001
        print("FALHA gravar registro :: " + str(e))
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
