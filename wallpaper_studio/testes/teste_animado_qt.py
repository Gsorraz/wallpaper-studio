# Testes do PAPEL DE PAREDE ANIMADO (main.py 1.4.0 + animado.py), PySide6 REAL, offscreen.
# SEGURANCA: animado.IS_WIN = False desliga TODO o Win32 (nada de Progman/WorkerW/SetParent/janela no
# desktop real) e desktop_parent/attach_window sao trocados por funcoes que derrubam o teste se forem
# chamadas. Plataforma offscreen: nenhuma janela real, nenhum mouse real, APPDATA temporario, tray falso,
# apply() nunca roda de verdade. Midia gerada com ffmpeg numa pasta temporaria.
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ws_appdata_anim_")
PASTA_TESTES = Path(__file__).resolve().parent
PROJ = PASTA_TESTES.parent
sys.path.insert(0, str(PROJ))
T0 = time.time()

import animado as A  # noqa: E402

A.IS_WIN = False                      # <<< desliga o Win32 ANTES de qualquer coisa


def _proibido(*a, **k):
    raise AssertionError("Win32 real chamado no teste (proibido: criaria janela no desktop)")


A.desktop_parent = _proibido
A.attach_window = _proibido

from PySide6.QtCore import QEventLoop, QMimeData, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QCloseEvent, QFontDatabase, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import main as M  # noqa: E402

app = QApplication.instance() or QApplication(["teste_animado"])
for _f in ("segoeui.ttf", "segoeuib.ttf", "SegoeIcons.ttf", "segmdl2.ttf", "seguisym.ttf", "seguiemj.ttf"):
    _fp = "C:/Windows/Fonts/" + _f
    if os.path.exists(_fp):
        QFontDatabase.addApplicationFont(_fp)
app.setStyleSheet(M.STYLE)

# QApplication.quit() real marcaria "quitNow" e faria os QEventLoop seguintes retornarem na hora
M.QApplication.quit = staticmethod(lambda: None)

ok_list, falhas = [], []


class _SemTray:
    """Substitui QSystemTrayIcon: nunca cria tray de verdade."""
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


class TrayFalso:
    def __init__(self):
        self.msgs, self.escondido = [], False

    def showMessage(self, *a):
        self.msgs.append(a)

    def hide(self):
        self.escondido = True


M.QSystemTrayIcon = _SemTray


def fake_monitors():
    return [M.Monitor(1, "D1", "A", 0, 0, 200, 100, 60, True, 100),
            M.Monitor(2, "D2", "B", 200, 0, 200, 100, 60, False, 100)]


M.detect_monitors = fake_monitors
_stub_set = []
M.set_windows_wallpaper_span = lambda p: (_stub_set.append(p) or True)


def chk(cond, desc, detalhe=""):
    if cond:
        ok_list.append(desc)
        print("OK " + desc, flush=True)
    else:
        falhas.append(f"FALHA {desc} :: {detalhe}")
        print("FALHA " + desc + " :: " + str(detalhe), flush=True)


def esperar(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def esperar_ate(cond, ms=5000, passo=40):
    t0 = time.time()
    while time.time() - t0 < ms / 1000:
        if cond():
            return True
        esperar(passo)
    return bool(cond())


# ───────────────────────────── mídia de teste ─────────────────────────────
MIDIA = Path(tempfile.mkdtemp(prefix="ws_midia_"))


def ff(*args):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("ffmpeg falhou: " + r.stderr[:300])


def gera_midia():
    ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=3", "-c:v", "libx264",
       "-pix_fmt", "yuv420p", str(MIDIA / "teste.mp4"))
    ff("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=2", "-vf", "fps=10", str(MIDIA / "teste.gif"))
    ff("-f", "lavfi", "-i", "color=c=red:size=64x64:rate=1:duration=1", "-frames:v", "1", str(MIDIA / "um_quadro.gif"))
    ff("-f", "lavfi", "-i", "color=c=red:size=320x180:rate=15:duration=2", "-c:v", "libx264",
       "-pix_fmt", "yuv420p", str(MIDIA / "vermelho.mp4"))
    ff("-f", "lavfi", "-i", "color=c=blue:size=320x180:rate=15:duration=2", "-c:v", "libx264",
       "-pix_fmt", "yuv420p", str(MIDIA / "azul.mp4"))
    ff("-f", "lavfi", "-i", "color=c=red:s=160x180:r=15:d=2", "-f", "lavfi", "-i", "color=c=blue:s=160x180:r=15:d=2",
       "-filter_complex", "hstack", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(MIDIA / "metades.mp4"))
    (MIDIA / "corrompido.mp4").write_text("isto nao e um video", encoding="utf-8")
    img = QImage(200, 100, QImage.Format.Format_RGB32)
    img.fill(0x00FF00)
    img.save(str(MIDIA / "verde.png"))


def P(nome):
    return str(MIDIA / nome)


def vermelho(c):
    return c.red() > 190 and c.green() < 70 and c.blue() < 70


def azul(c):
    return c.blue() > 190 and c.red() < 70 and c.green() < 70


def nova_janela():
    if M.CONFIG_FILE.exists():
        M.CONFIG_FILE.unlink()
    w = M.MainWindow()
    w.resize(1380, 820)
    w.show()
    app.processEvents()
    return w


def encerra(w):
    w._quitting = True
    w.live.stop()
    w.close()


def centro(win):
    win.repaint()
    img = win.grab().toImage()
    return img.pixelColor(img.width() // 2, img.height() // 2)


# ───────────────────────────── testes ─────────────────────────────
def t_is_animated():
    chk(A.is_animated(P("teste.mp4")) is True, "is_animated: mp4 = True")
    chk(A.is_animated(P("teste.gif")) is True, "is_animated: GIF de 10 quadros = True")
    chk(A.is_animated(P("um_quadro.gif")) is False, "is_animated: GIF de 1 quadro = False (imagem)")
    chk(A.is_animated(P("nao_existe.mp4")) is False, "is_animated: inexistente = False")
    chk(A.is_animated(P("verde.png")) is False, "is_animated: png = False")
    chk(A.is_animated("") is False, "is_animated: vazio = False")
    chk(A.is_video("X.MP4") and A.is_video("a.webm") and not A.is_video("a.gif"), "is_video por extensao (maiuscula ok)")


def t_first_frame():
    f = A.first_frame(P("teste.mp4"))
    chk(f is not None and (f.width(), f.height()) == (1280, 720), "first_frame mp4 = 1280x720",
        None if f is None else (f.width(), f.height()))
    g = A.first_frame(P("teste.gif"))
    chk(g is not None and (g.width(), g.height()) == (320, 180), "first_frame gif = 320x180")
    chk(A.first_frame(P("nao_existe.mp4")) is None, "first_frame inexistente = None")
    t0 = time.time()
    r = A.first_frame(P("corrompido.mp4"), timeout_ms=6000)
    dt = time.time() - t0
    chk(r is None, "first_frame de arquivo corrompido = None sem excecao")
    chk(dt < 8, f"first_frame corrompido nao trava (>8 s): {dt:.1f}s", dt)


def conta(src, ms):
    n = [0]
    src.changed.connect(lambda: n.__setitem__(0, n[0] + 1))
    src.start()
    esperar(ms)
    return n


def t_fontes():
    s10 = A.make_source(P("teste.mp4"), fps=10)
    n10 = conta(s10, 1500)
    s10.stop()
    s60 = A.make_source(P("teste.mp4"), fps=60)
    n60 = conta(s60, 1500)
    chk(n10[0] >= 5 and s10.error == "", f"video fps=10 entrega quadros ({n10[0]}) sem erro", s10.error)
    chk(n60[0] > n10[0] * 1.4, f"limite de fps funciona: fps=60 -> {n60[0]} > fps=10 -> {n10[0]}")
    chk(s60.image is not None and (s60.image.width(), s60.image.height()) == (1280, 720), "quadro do video tem 1280x720")
    s60.set_paused(True)
    esperar(150)
    antes = n60[0]
    esperar(500)
    chk(n60[0] == antes, f"video pausado nao entrega quadros ({n60[0] - antes} novos)")
    s60.set_paused(False)
    esperar(700)
    chk(n60[0] > antes, "video retomado volta a entregar quadros")
    s60.stop()
    g = A.make_source(P("teste.gif"), fps=30)
    ng = conta(g, 1500)
    chk(isinstance(g, A.GifSource) and ng[0] >= 5, f"GIF entrega quadros ({ng[0]})")
    g.set_paused(True)
    esperar(150)
    a = ng[0]
    esperar(400)
    chk(ng[0] == a, "GIF pausado nao entrega quadros")
    g.stop()
    chk(isinstance(A.make_source(P("teste.mp4")), A.VideoSource), "make_source(mp4) = VideoSource")


def t_live_wallpaper():
    lw = A.LiveWallpaper()
    estados = []
    lw.state_changed.connect(estados.append)
    chk(lw.state() == "parado" and not lw.running, "LiveWallpaper novo = parado")
    chk(lw.start([], 30) is False and lw.error != "", "start sem specs -> False e error preenchido", lw.error)
    spec_ruim = A.LiveSpec("k", 0, 0, 100, 50, P("nao_existe.mp4"), lambda p, r, i: None)
    chk(lw.start([spec_ruim], 30) is False, "start com arquivo inexistente -> False")
    quadros = []
    spec = A.LiveSpec("k", 0, 0, 160, 90, P("vermelho.mp4"), lambda p, r, i: quadros.append(i))
    chk(lw.start([spec], 30) is True, "start valido -> True")
    chk(lw.running and lw.state() == "rodando" and len(lw._windows) == 1, "rodando com 1 janela")
    chk(esperar_ate(lambda: len(quadros) > 3 and quadros[-1] is not None), f"janela pinta quadros do video ({len(quadros)})")
    lw.set_user_paused(True)
    chk(lw.state() == "pausado" and lw.paused, "pausa do usuario -> pausado")
    lw.set_user_paused(False)
    chk(lw.state() == "rodando", "retomar -> rodando")
    lw.set_fps(15)
    chk(lw.fps == 15 and lw._sources[P("vermelho.mp4")]._min_dt > 0.06, "set_fps(15) chega na fonte")
    # auto-pausa com tela cheia (fullscreen_busy trocado: leitura nunca e real aqui)
    orig = A.fullscreen_busy
    try:
        A.fullscreen_busy = lambda: True
        lw._check()
        chk(lw.auto_paused and lw.state() == "pausado", "tela cheia detectada -> pausa sozinho")
        lw.pause_fullscreen = False
        lw._check()
        chk(not lw.auto_paused and lw.state() == "rodando", "com 'pausar com jogo' desligado -> nao pausa")
        lw.pause_fullscreen = True
        lw._check()
        A.fullscreen_busy = lambda: False
        lw._check()
        chk(not lw.auto_paused and lw.state() == "rodando", "saiu da tela cheia -> volta sozinho")
    finally:
        A.fullscreen_busy = orig
    w0 = lw._windows[0]
    lw.stop()
    chk(lw.state() == "parado" and not lw.running and lw._sources == {}, "stop -> parado, sem janelas nem fontes")
    chk("rodando" in estados and "pausado" in estados and estados[-1] == "parado", "state_changed emitiu rodando/pausado/parado", estados)
    chk(not w0.isVisible(), "janela escondida depois do stop")
    # duas telas com o mesmo arquivo dividem UMA fonte
    s2 = [A.LiveSpec("a", 0, 0, 100, 50, P("vermelho.mp4"), lambda p, r, i: None),
          A.LiveSpec("b", 100, 0, 100, 50, P("vermelho.mp4"), lambda p, r, i: None)]
    lw.start(s2, 30)
    chk(len(lw._windows) == 2 and len(lw._sources) == 1, "2 telas, mesmo video -> 2 janelas e 1 fonte")
    lw.stop()
    chk(isinstance(A.fullscreen_busy(), bool), "fullscreen_busy() so leitura devolve bool")


def t_main_individual():
    w = nova_janela()
    w.select(0)
    w.set_image(P("vermelho.mp4"))
    specs = w._live_specs()
    chk(len(specs) == 1 and specs[0].key == "D1", "individual: 1 spec so na tela com video", [s.key for s in specs])
    chk(w.start_live(quiet=True) is True and w.live.running, "start_live (individual)")
    chk(len(w.live._windows) == 1, "so 1 janela animada (a outra tela e estatica)")
    win = w.live._windows[0]
    chk(esperar_ate(lambda: win.source.image is not None), "quadro chegou na janela")
    c = centro(win)
    chk(vermelho(c), f"pixel central da janela e vermelho do video ({c.name()})")
    chk((win.width(), win.height()) == (200, 100), "janela com o tamanho da tela (200x100)", (win.width(), win.height()))
    # tela 2 com azul -> 2 janelas
    w.select(1)
    w.set_image(P("azul.mp4"))
    esperar(300)
    chk(len(w.live._windows) == 2, "segunda tela com video -> reinicia com 2 janelas", len(w.live._windows))
    chk(esperar_ate(lambda: all(x.source.image is not None for x in w.live._windows)), "as 2 janelas receberam quadros")
    cores = {x.spec.key: centro(x) for x in w.live._windows}
    chk(vermelho(cores["D1"]) and azul(cores["D2"]), "tela 1 vermelha e tela 2 azul", {k: v.name() for k, v in cores.items()})
    # editar escala => so redesenha (mesmas janelas, mesma assinatura)
    antes_ids, sig = [id(x) for x in w.live._windows], w._live_sig
    w.active_cfg().scale = 150.0
    w.on_cfg_edited()
    chk([id(x) for x in w.live._windows] == antes_ids and w._live_sig == sig, "editar escala NAO reinicia a animacao")
    # trocar o arquivo de uma tela => reinicia
    w.select(0)
    w.set_image(P("azul.mp4"))
    esperar(300)
    chk(w._live_sig != sig and [id(x) for x in w.live._windows] != antes_ids, "trocar o arquivo reinicia (nova assinatura)")
    # trocar por PNG estatico em ambas => para a animacao e live_on cai para False
    w.select(1)
    w.set_image(P("verde.png"))
    w.select(0)
    w.set_image(P("verde.png"))
    esperar(200)
    chk(not w.live.running, "sem nenhuma midia animada -> animacao parada")
    chk(w.live_on is False, "live_on volta a False quando nao ha mais o que animar")
    encerra(w)


def t_main_estendido():
    w = nova_janela()
    w.set_span(True)
    w.set_image(P("metades.mp4"))
    chk(len(w._live_specs()) == 2, "estendido: 1 spec por tela")
    chk(w.start_live(quiet=True) is True and len(w.live._windows) == 2, "estendido: 2 janelas")
    chk(esperar_ate(lambda: all(x.source.image is not None for x in w.live._windows)), "janelas receberam quadros")
    por_tela = {x.spec.key: centro(x) for x in w.live._windows}
    chk(vermelho(por_tela["D1"]), f"estendido: tela 1 recorta a metade vermelha ({por_tela['D1'].name()})")
    chk(azul(por_tela["D2"]), f"estendido: tela 2 recorta a metade azul ({por_tela['D2'].name()})")
    # ajuste so da tela 2 (SpanAdj) nao reinicia e nao muda a tela 1
    sig = w._live_sig
    ids = [id(x) for x in w.live._windows]
    w.select(1)
    w.active_adj().scale = 50.0
    w.on_cfg_edited()
    chk(w._live_sig == sig and [id(x) for x in w.live._windows] == ids, "ajuste so da tela 2 so redesenha")
    chk(vermelho(centro([x for x in w.live._windows if x.spec.key == "D1"][0])), "tela 1 continua vermelha")
    # voltar ao individual => assinatura muda; sem video individual => para
    w.set_span(False)
    esperar(200)
    chk(not w.live.running, "voltar ao individual (sem video nas telas) para a animacao")
    encerra(w)


def t_persistencia():
    w = nova_janela()
    w.select(0)
    w.set_image(P("vermelho.mp4"))
    w.start_live(quiet=True)
    w._set_live_fps(24)
    w._set_pause_full(False)
    w._commit()
    cfg = json.loads(M.CONFIG_FILE.read_text(encoding="utf-8"))
    chk(cfg.get("live_on") is True and cfg.get("live_fps") == 24 and cfg.get("live_pause_full") is False,
        "config.json grava live_on/live_fps/live_pause_full", {k: cfg.get(k) for k in ("live_on", "live_fps", "live_pause_full")})
    perfil = w._to_dict(False)
    chk("live_on" not in perfil and "live_fps" not in perfil, "perfil/desfazer NAO levam as opcoes de animacao")
    encerra(w)
    w2 = M.MainWindow()
    chk(w2.live_on is True and w2.live_fps == 24 and w2.live_pause_full is False, "nova janela le de volta as opcoes")
    chk(w2.live.fps == 24 and w2.live.pause_fullscreen is False, "LiveWallpaper nasce com as opcoes salvas")
    chk(w2.act_pause_full.isChecked() is False, "menu reflete 'pausar com jogo' desligado")
    chk([a.text() for a in w2.fps_group.actions() if a.isChecked()] == ["24 fps"], "menu reflete 24 fps")
    w2.live_on = False
    encerra(w2)
    for ruim, esperado in ((7, 30), ("x", 30), (None, 30), (24.5, 30), (60, 60)):
        cfg["live_fps"] = ruim
        M.CONFIG_FILE.write_text(json.dumps(cfg), encoding="utf-8")
        w3 = M.MainWindow()
        chk(w3.live_fps == esperado, f"live_fps={ruim!r} -> {esperado}", w3.live_fps)
        w3.live_on = False
        encerra(w3)
    cfg["live_on"] = "sim"
    cfg["live_pause_full"] = "nao"
    M.CONFIG_FILE.write_text(json.dumps(cfg), encoding="utf-8")
    w4 = M.MainWindow()
    chk(w4.live_on is False, "live_on='sim' (texto) -> False")
    chk(w4.live_pause_full is True, "live_pause_full texto -> padrao True (so false literal desliga)")
    encerra(w4)


def t_apply_e_autostart_do_app():
    w = nova_janela()
    w.select(0)
    w.set_image(P("vermelho.mp4"))
    chk(w.live.running is False, "set_image de video NAO inicia sozinho (so no Aplicar)")
    w._live_after_apply()
    chk(w.live.running and w.live_on, "_live_after_apply com video -> inicia")
    w.select(0)
    w.set_image(P("verde.png"))
    esperar(100)
    w._live_after_apply()
    chk(not w.live.running, "_live_after_apply sem video -> parado")
    # apply() com stub: grava o PNG estatico a partir do 1o quadro do video e inicia a animacao
    w.select(0)
    w.set_image(P("vermelho.mp4"))
    M.DATA_DIR = Path(tempfile.mkdtemp(prefix="ws_data_"))
    _stub_set.clear()
    w.apply()
    esperar(200)
    pngs = list(M.DATA_DIR.glob("wallpaper_*.png"))
    chk(len(pngs) == 1, "apply grava 1 PNG estatico", pngs)
    if pngs:
        im = QImage(str(pngs[0]))
        chk(vermelho(im.pixelColor(50, 50)), "PNG estatico usa o 1o quadro do video (vermelho na tela 1)", im.pixelColor(50, 50).name())
    chk(len(_stub_set) == 1, "set_windows_wallpaper_span foi so o stub")
    chk(w.live.running, "apply com video inicia a animacao")
    encerra(w)
    # autostart ao abrir (live_on salvo + arquivo existe)
    w = nova_janela()
    w.select(0)
    w.set_image(P("vermelho.mp4"))
    w.live_on = True
    w._commit()
    encerra(w)
    w2 = M.MainWindow()
    w2.show()
    esperar(1300)
    chk(w2.live.running, "abrir o app com live_on salvo religa a animacao sozinho")
    encerra(w2)
    # live_on salvo mas o arquivo sumiu => nao quebra e desliga
    cfg = json.loads(M.CONFIG_FILE.read_text(encoding="utf-8"))
    cfg["monitors"]["D1"]["image"] = P("sumiu.mp4")
    cfg["live_on"] = True
    M.CONFIG_FILE.write_text(json.dumps(cfg), encoding="utf-8")
    w3 = M.MainWindow()
    esperar(1300)
    chk(not w3.live.running and w3.live_on is False, "arquivo sumiu: nao quebra, live_on vira False")
    encerra(w3)


def t_fechar():
    w = nova_janela()
    w.select(0)
    w.set_image(P("vermelho.mp4"))
    w.start_live(quiet=True)
    tray = TrayFalso()
    w.tray = tray
    ev = QCloseEvent()
    w.closeEvent(ev)
    chk(ev.isAccepted() is False, "fechar com animacao + bandeja: NAO encerra (ignora)")
    chk(not w.isVisible() and w.live.running, "janela escondida e animacao rodando")
    chk(len(tray.msgs) == 1, "avisa na bandeja uma vez")
    w.show()
    w.closeEvent(QCloseEvent())
    chk(len(tray.msgs) == 1, "aviso da bandeja nao repete")
    w._quitting = True
    ev2 = QCloseEvent()
    w.closeEvent(ev2)
    chk(ev2.isAccepted() is True and not w.live.running and tray.escondido, "Sair de verdade: aceita, para a animacao e esconde o icone")
    w2 = nova_janela()
    ev3 = QCloseEvent()
    w2.closeEvent(ev3)
    chk(ev3.isAccepted() is True, "sem animacao: fecha normal")
    w3 = nova_janela()
    w3.select(0)
    w3.set_image(P("vermelho.mp4"))
    w3.start_live(quiet=True)
    w3.tray = None
    ev4 = QCloseEvent()
    w3.closeEvent(ev4)
    chk(ev4.isAccepted() is True and not w3.live.running, "animacao sem bandeja disponivel: fecha e para (nao fica invisivel)")


def t_menu():
    w = nova_janela()
    chk(w.act_live.text() == "Iniciar animação" and not w.act_live_pause.isEnabled(), "menu parado: 'Iniciar animação' e pausar desativado")
    w.select(0)
    w.set_image(P("vermelho.mp4"))
    w._toggle_live()
    chk(w.live.running and w.act_live.text() == "Parar animação" and w.act_live_pause.isEnabled(), "menu rodando: 'Parar animação' e pausar ativo")
    chk(w.act_live_pause.text() == "Pausar", "texto 'Pausar'")
    w._toggle_live_pause()
    chk(w.live.state() == "pausado" and w.act_live_pause.text() == "Retomar", "pausar -> texto 'Retomar'")
    w._toggle_live_pause()
    chk(w.live.state() == "rodando" and w.act_live_pause.text() == "Pausar", "retomar -> 'Pausar'")
    a15 = [a for a in w.fps_group.actions() if a.text() == "15 fps"][0]
    a15.trigger()
    chk(w.live_fps == 15 and w.live.fps == 15, "menu 15 fps muda live_fps e o LiveWallpaper")
    w.act_pause_full.setChecked(False)
    chk(w.live_pause_full is False and w.live.pause_fullscreen is False, "menu 'pausar com jogo' desmarcado")
    w._toggle_live()
    chk(not w.live.running and w.act_live.text() == "Iniciar animação" and w.live_on is False, "menu parar -> parado e live_on False")
    chk("rodando" in w.status.currentMessage() or "parada" in w.status.currentMessage().lower(), "barra de status informa o estado", w.status.currentMessage())
    encerra(w)
    # iniciar sem midia animada: aviso, nao liga (QMessageBox trocado)
    w = nova_janela()
    avisos = []
    M.QMessageBox.information = staticmethod(lambda *a, **k: avisos.append(a))
    w._toggle_live()
    chk(not w.live.running and len(avisos) == 1, "iniciar sem video/GIF avisa e nao liga")
    encerra(w)


def t_store_e_drop():
    st = M.ImageStore()
    img, size = st.preview(P("vermelho.mp4"))
    chk(img is not None and size == (320, 180), "ImageStore.preview(mp4) = 1o quadro 320x180", size)
    chk(P("vermelho.mp4") in M._VIDEO_FRAMES, "primeiro quadro do video fica em cache")
    chk(st.full(P("vermelho.mp4")) is not None, "ImageStore.full(mp4) devolve imagem")
    st.forget(P("vermelho.mp4"))
    chk(P("vermelho.mp4") not in M._VIDEO_FRAMES, "forget limpa o cache do video")
    t0 = time.time()
    r = st.preview(P("corrompido.mp4"))
    chk(r[0] is None and time.time() - t0 < 9, "mp4 corrompido: preview None, sem excecao e sem travar", time.time() - t0)
    chk(st.full(P("sumiu.mp4")) is None, "mp4 inexistente: full() = None")
    for nome, esperado in (("a.mp4", True), ("b.WEBM", True), ("c.gif", True), ("d.mkv", True), ("e.txt", False)):
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(str(MIDIA / nome))])
        got = M.LayoutCanvas._image_from_mime(md)
        chk((got is not None) == esperado, f"arrastar {nome} -> {'aceita' if esperado else 'recusa'}")
    chk(all(e in M.IMG_EXT for e in A.VIDEO_EXT), "IMG_EXT inclui todas as extensoes de video")
    chk(M.IMG_EXT.count(".gif") == 1, "GIF aparece uma vez em IMG_EXT")


def t_autostart():
    nome = f"WallpaperStudioTeste_{os.getpid()}"
    A.IS_WIN = True          # so durante este teste: autostart_* usam apenas o registro (sem janelas)
    try:
        chk(A.autostart_cmd(r"C:\x\WS.exe") == '"C:\\x\\WS.exe" --bandeja', "autostart_cmd leva --bandeja entre aspas")
        chk(A.autostart_get(nome) is False, "autostart (nome de teste) comeca desligado")
        chk(A.autostart_set(True, r"C:\falso\ws.exe", nome) is True, "autostart_set(True)")
        chk(A.autostart_get(nome) is True, "autostart_get = True")
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, A.RUN_KEY) as k:
            v = winreg.QueryValueEx(k, nome)[0]
        chk(v == '"C:\\falso\\ws.exe" --bandeja', "valor gravado correto", v)
        chk(A.autostart_set(False, "", nome) is True and A.autostart_get(nome) is False, "autostart_set(False) remove")
        chk(A.autostart_set(False, "", nome) is True, "remover de novo nao da erro")
    finally:
        A.autostart_set(False, "", nome)
        gone = A.autostart_get(nome) is False
        A.IS_WIN = False     # volta a desligar o Win32 para o resto do processo
    chk(gone, "limpeza: chave de teste removida")


def t_desempenho():
    f1080 = MIDIA / "1080.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30:duration=5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f1080))
    t0 = time.perf_counter()
    f = A.first_frame(str(f1080))
    dt = time.perf_counter() - t0
    chk(f is not None and (f.width(), f.height()) == (1920, 1080), "first_frame 1080p ok")
    chk(dt < 3.0, f"first_frame 1080p nao bloqueia a UI >3 s ({dt:.2f}s)", dt)
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainter
    out = QImage(3440, 1440, QImage.Format.Format_RGB32)
    cfg = M.WallCfg()
    t0 = time.perf_counter()
    for _ in range(6):
        p = QPainter(out)
        M.paint_wallpaper(p, cfg, f, f.width(), f.height(), QRectF(0, 0, 3440, 1440), 1.0)
        p.end()
    ms = (time.perf_counter() - t0) / 6 * 1000
    print(f"   info paint 1080p -> 3440x1440: {ms:.1f} ms/quadro", flush=True)
    chk(ms < 60, f"desenhar um quadro 1080p em 3440x1440 < 60 ms ({ms:.1f} ms)", ms)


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
        "NAO-TESTADO: Win32 real (desktop_parent/attach_window/SetParent): janela atras dos icones no desktop (proibido com jogo aberto)",
        "NAO-TESTADO: z-order no Windows 11 25H2 (24H2+: DefView filho do Progman) e coordenadas em multi-monitor reais",
        "NAO-TESTADO: pausa real com jogo em tela cheia (fullscreen_busy so substituido/lido)",
        "NAO-TESTADO: icone de bandeja real (TrayFalso) e menu da bandeja",
        "NAO-TESTADO: aparencia real do botao Animado, DPI e fonte do Windows",
        "NAO-TESTADO: audio (o video e tocado sem QAudioOutput) e videos 4K/HEVC/AV1",
    ]
    reg = {
        "data": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "programa": "main.py + animado.py",
        "suite": "teste_animado_qt.py",
        "versao_sha1": versao,
        "motivo": os.environ.get("MOTIVO_TESTE", "papel de parede animado 1.4.0"),
        "veredito": "OK" if n_f == 0 else "FALHA",
        "testes_ok": n_ok,
        "falhas": falhas,
        "resultado": f"RESULTADO: {n_ok} ok, {n_f} falha(s) de {n_ok + n_f}",
        "interface": "OFFSCREEN (Qt real + Qt Multimedia, animado.IS_WIN=False, sem Win32 real)",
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
        gera_midia()
        for nome, fn in (("1 is_animated", t_is_animated), ("2 first_frame", t_first_frame),
                         ("3 fontes de quadros", t_fontes), ("4 LiveWallpaper", t_live_wallpaper),
                         ("5 janela: individual", t_main_individual), ("6 janela: estendido", t_main_estendido),
                         ("7 persistencia", t_persistencia), ("8 apply/autostart do app", t_apply_e_autostart_do_app),
                         ("9 fechar/bandeja", t_fechar), ("10 menu Animado", t_menu),
                         ("11 ImageStore e drop", t_store_e_drop), ("12 iniciar com o Windows", t_autostart),
                         ("13 desempenho", t_desempenho)):
            roda(nome, fn)
        for n in ("NAO-TESTADO: Win32 real (janela atras dos icones, z-order 25H2, multi-monitor)",
                  "NAO-TESTADO: pausa real com jogo em tela cheia e icone de bandeja real",
                  "NAO-TESTADO: aparencia real, DPI, audio e videos 4K/HEVC/AV1"):
            print(n)
        reg = grava_log()
        print(reg["resultado"])
        print("VEREDITO:", reg["veredito"])
        code = 0 if not falhas else 1
    finally:
        shutil.rmtree(MIDIA, ignore_errors=True)
        sys.stdout.flush()
        os._exit(code)           # evita o crash de encerramento do Qt Multimedia no fim do interpretador
