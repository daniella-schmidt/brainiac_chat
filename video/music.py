"""Gera musica.wav: trilha eletrônica original de 45 s, 120 BPM (1 batida = 0,5 s).

Por ser sintetizada aqui, não tem direito autoral de ninguém: pode postar sem medo
de o Instagram ou o LinkedIn silenciarem o vídeo.

Estrutura (casada com o roteiro):
  0-4 s   intro tensa (pad + tique-taque + subida)
  4 s     impacto: entra o groove (bumbo, chimbal, baixo, arpejo)
  15,5 s  brilho no "Agendado!"
  31-37 s filtro fecha um pouco (cena séria: transferência para humano)
  42 s    impacto final, 44-45 s fade
Uso: python music.py   (precisa de numpy)
"""
import os
import wave
import numpy as np

SR, DUR, BPM = 44100, 45.0, 120
BEAT = 60 / BPM
N = int(SR * DUR)
t_all = np.arange(N) / SR
mix = np.zeros((N, 2))
rng = np.random.default_rng(3)


def note(m):  # número MIDI -> frequência
    return 440 * 2 ** ((m - 69) / 12)


def add(sig, start, gain=1.0, pan=0.0):
    i = int(start * SR)
    if i >= N:
        return
    sig = sig[: N - i]
    mix[i:i + len(sig), 0] += sig * gain * (1 - pan) / 1
    mix[i:i + len(sig), 1] += sig * gain * (1 + pan) / 1


def env(n, a=0.005, d=0.2):
    t = np.arange(n) / SR
    return np.minimum(t / a, 1) * np.exp(-t / d)


def lowpass(x, cut):  # filtro passa-baixa simples de 1 polo
    a = np.exp(-2 * np.pi * cut / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc = (1 - a) * v + a * acc
        y[i] = acc
    return y


def kick():
    n = int(0.45 * SR); t = np.arange(n) / SR
    f = 50 + 120 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7)


def hat(open_=False):
    n = int((0.18 if open_ else 0.05) * SR)
    x = rng.standard_normal(n); x = x - np.concatenate([[0], x[:-1]])  # tira o grave
    return x * env(n, 0.001, 0.06 if open_ else 0.015) * 0.35


def clap():
    n = int(0.25 * SR); x = rng.standard_normal(n)
    e = sum(env(n, 0.001, 0.02) * (np.arange(n) >= int(k * SR)) for k in (0, .01, .02)) + env(n, .001, .09) * .6
    return lowpass(x, 3000) * e * .6


def saw(freq, dur, detune=0.0):
    t = np.arange(int(dur * SR)) / SR
    out = 0
    for d in (-detune, 0, detune):
        out = out + 2 * ((t * freq * (1 + d)) % 1) - 1
    return out / 3


def pluck(m, dur=0.22):
    n = int(dur * SR); t = np.arange(n) / SR
    x = np.sign(np.sin(2 * np.pi * note(m) * t)) * .5 + np.sin(2 * np.pi * note(m) * 2 * t) * .3
    return lowpass(x * env(n, .002, .09), 4500)


def boom():
    n = int(1.6 * SR); t = np.arange(n) / SR
    s = np.sin(2 * np.pi * np.cumsum(35 + 80 * np.exp(-t * 8)) / SR) * np.exp(-t * 2.2)
    nz = lowpass(rng.standard_normal(n), 900) * np.exp(-t * 4) * .5
    return s + nz


def chime(m):
    n = int(1.2 * SR); t = np.arange(n) / SR
    return sum(np.sin(2 * np.pi * note(m) * k * t) / k for k in (1, 2, 3.01)) * np.exp(-t * 3) * .3


def riser(dur):
    n = int(dur * SR); t = np.arange(n) / SR
    x = rng.standard_normal(n)
    out = np.zeros(n); step = int(.05 * SR)
    for i in range(0, n, step):  # passa-baixa que vai abrindo ao longo da subida
        out[i:i + step] = lowpass(x[i:i + step], 300 + 6000 * (i / n) ** 2)
    return out * (t / dur) ** 2 * .5


# Progressão (1 compasso = 4 batidas = 2 s): Lá menor, Fá, Dó, Sol
CHORDS = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]]
BASS = [45, 41, 36, 43]

# --- pads (o tempo todo, mais baixo na intro) ---
for bar in range(int(DUR / (4 * BEAT))):
    st = bar * 4 * BEAT; ch = CHORDS[bar % 4]
    pad = sum(saw(note(m), 4 * BEAT, 0.004) for m in ch) / 3
    n = len(pad); e = np.minimum(np.arange(n) / (.3 * SR), 1) * np.minimum((n - np.arange(n)) / (.3 * SR), 1)
    cut = 900 if st < 4 else (700 if 31 <= st < 37 else 1600)
    add(lowpass(pad * e, cut), st, .16 if st >= 4 else .12, -.2)

# --- intro: tique-taque e subida ---
for b in range(8):
    add(hat(), b * BEAT, .8, .3)
    add(pluck(81 if b % 2 == 0 else 76, .12), b * BEAT, .25, -.3)
add(riser(3.0), 1.0, .9)

# --- impactos nos momentos-chave ---
add(boom(), 4.0, .9)
add(boom(), 42.0, .9)
for c in (8, 18, 25, 31, 37):
    add(riser(.6) * .6, c - .6, .6)
    add(hat(True) * 2, c, .8)

# --- groove: 4 s até 42 s ---
for b in range(int(4 / BEAT), int(42 / BEAT)):
    st = b * BEAT; bar = int(st / (4 * BEAT))
    serious = 31 <= st < 37
    add(kick(), st, .85 if not serious else .6)
    add(hat(), st + BEAT / 2, .9, .4)
    if b % 4 in (1, 3) and st >= 8:
        add(clap(), st, .55, -.1)
    if b % 2 == 1:
        add(hat(), st + BEAT * .75, .45, -.4)
    # baixo em colcheias, com o grave da progressão
    for k in (0, .5):
        bn = saw(note(BASS[bar % 4]), BEAT / 2 * .9)
        add(lowpass(bn * env(len(bn), .003, .18), 500 if serious else 800), st + k * BEAT, .32)
    # arpejo a partir de 8 s (entra a conversa)
    if st >= 8:
        ch = CHORDS[bar % 4]
        for k in range(4):
            m = ch[(b * 4 + k) % 3] + 12 + (12 if k == 3 else 0)
            add(pluck(m), st + k * BEAT / 4, .1 if serious else .16, .35 if k % 2 else -.35)

# --- brilho no "Agendado!" (15,5 s) e no "Nos chame" ---
for i, m in enumerate((76, 79, 84, 88)):
    add(chime(m), 15.5 + i * .07, .5, (-.3, .3)[i % 2])
for i, m in enumerate((69, 72, 76, 81)):
    add(chime(m), 43.3 + i * .09, .45, (-.3, .3)[i % 2])
# fim: acorde longo depois do último impacto
add(lowpass(sum(saw(note(m), 3.0, .005) for m in (57, 60, 64, 69)) / 4 * env(int(3 * SR), .02, 1.2), 1800), 42.0, .35)

# fade-in curto, fade-out no fim e normalização
fade = np.ones(N)
fade[: int(.05 * SR)] = np.linspace(0, 1, int(.05 * SR))
fo = int(1.2 * SR); fade[-fo:] = np.linspace(1, 0, fo) ** 2
mix *= fade[:, None]
mix = np.tanh(mix * 1.2)  # saturação leve, deixa mais "cheio"
mix /= np.abs(mix).max() / 0.89

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "musica.wav")
with wave.open(out, "w") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((mix * 32767).astype("<i2").tobytes())
print("pronto:", out)
