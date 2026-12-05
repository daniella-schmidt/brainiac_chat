"""Renderiza index.html em vídeo, quadro a quadro.

Como funciona: abre a página num Chromium sem janela, chama render(t) para cada
quadro (t = n / FPS), tira um print e manda os prints direto para o ffmpeg.

Uso:
  python render.py --preview 2 9.5 16 ...   -> salva PNGs desses segundos em previews/
  python render.py                           -> gera brainiac-45s.mp4 (com musica.wav, se existir)

Precisa de: playwright (pip install playwright) e ffmpeg no sistema.
Se o Playwright não achar o navegador, passe --chrome /caminho/do/chrome.
"""
import argparse
import os
import subprocess
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
FPS, DUR = 30, 45.0

ap = argparse.ArgumentParser()
ap.add_argument("--preview", nargs="*", type=float)
ap.add_argument("--chrome", default=None)
ap.add_argument("--out", default=os.path.join(HERE, "brainiac-45s.mp4"))
args = ap.parse_args()

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=args.chrome) if args.chrome else p.chromium.launch()
    page = browser.new_page(viewport={"width": 1080, "height": 1920})
    page.goto("file://" + os.path.join(HERE, "index.html"))
    page.wait_for_load_state("networkidle")
    page.evaluate("document.fonts.ready")

    if args.preview is not None:
        os.makedirs(os.path.join(HERE, "previews"), exist_ok=True)
        for t in args.preview:
            page.evaluate(f"render({t})")
            page.screenshot(path=os.path.join(HERE, "previews", f"t{t:05.1f}.png"))
        print("prévias salvas em", os.path.join(HERE, "previews"))
    else:
        music = os.path.join(HERE, "musica.wav")
        cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", str(FPS), "-i", "-"]
        if os.path.exists(music):
            # loudnorm: volume no padrão das redes (~ -14 LUFS)
            cmd += ["-i", music, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-shortest"]
        # yuv420p + faststart: o formato que Instagram e LinkedIn aceitam sem reclamar
        # libx264 se existir; senão libopenh264 (o ffmpeg do Fedora vem sem o x264 por patente)
        encs = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
        if "libx264" in encs:
            cmd += ["-c:v", "libx264", "-preset", "slow", "-crf", "18"]
        else:
            cmd += ["-c:v", "libopenh264", "-b:v", "14M", "-maxrate", "18M"]
        cmd += ["-pix_fmt", "yuv420p", "-movflags", "+faststart", args.out]
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        total = int(DUR * FPS)
        for n in range(total):
            page.evaluate(f"render({n / FPS})")
            ff.stdin.write(page.screenshot(type="jpeg", quality=95))
            if n % 150 == 0:
                print(f"quadro {n}/{total}")
        ff.stdin.close()
        ff.wait()
        print("pronto:", args.out)
    browser.close()
