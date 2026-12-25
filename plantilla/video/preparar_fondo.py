"""Convierte un vídeo grabado con el móvil en un fondo para la story del parte (1080x1920, 30 fps, sin sonido).

    python plantilla/video/preparar_fondo.py veleta ~/Descargas/IMG_0656.mov

El primer dato es el nombre de la receta (abajo, en RECETAS) y el segundo el vídeo original.
Deja el resultado en plantilla/video/fondos/<nombre>.mp4, sin los datos del móvil (lugar y fecha de grabación).
No lo usa el robot cada mañana: solo hace falta al añadir un vídeo. Necesita ffmpeg, numpy y opencv-python-headless.

Receta de un vídeo nuevo:
    tiempo:   [(segundo de la story, segundo del vídeo original), ...]. Con más separación en el original va a cámara rápida.
    encuadre: [(segundo de la story, centro x, borde de arriba, alto), ...], en fracción del vídeo original (0 a 1).
              Con (0, .5, 0, 1) se usa el vídeo vertical entero. El ancho sale solo (9:16).
    paisaje:  True si la cámara gira o hace zoom sin nadie en primer plano: permite cámara lenta sin saltos.
"""
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

AQUI = Path(__file__).resolve().parent
ANCHO, ALTO, FPS = 1080, 1920, 30
FINO = "flags=bicubic+accurate_rnd+full_chroma_int+full_chroma_inp"   # sin esto el color se oscurece un poco

RECETAS = {
    # Zoom lento a la cumbre del Veleta (vídeo horizontal): la cumbre se queda quieta bajo el título
    "veleta": {
        "tiempo": [(0, 1.8), (13, 9.3)], "paisaje": True,      # antes del 1,6 el iPhone cambia de lente y da un salto
        "encuadre": [(0, .442, .082, .889), (4.0, .445, .084, .889), (7.3, .446, .094, .889), (9.0, .447, .100, .875),
                     (10.8, .450, .133, .855), (12.5, .455, .165, .835), (13, .455, .167, .833)],
    },
    # Nacho bajando en Borreguiles: se acerca un poco para que quede siempre por debajo de los datos
    "borreguiles": {
        "tiempo": [(0, 0), (11.2, 11.2)],
        "encuadre": [(0, .5, 0, 1), (1.5, .5, 0, .965), (3.5, .5, 0, .925), (8.0, .5, 0, .905), (9.3, .5, 0, .875), (11.2, .5, 0, .86)],
    },
    # Barrido de Borreguiles al Veleta
    "panoramica": {"tiempo": [(0, 1.95), (13, 14.95)], "paisaje": True, "encuadre": [(0, .5, 0, 1), (13, .5, 0, 1)]},
    # Chaqueta blanca: empieza en el logo, arranca rápido y sigue a velocidad normal
    "chaqueta-blanca": {
        "tiempo": [(0, .95), (.40, 1.35), (1.05, 3.50), (9.95, 12.40)],
        "encuadre": [(0, .515, .04, .70), (.40, .515, .04, .72), (1.05, .50, 0, .89), (2.6, .50, 0, .94), (4.5, .5, 0, 1), (9.95, .5, 0, 1)],
    },
}


def sonda(ruta):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams", "-of", "json", str(ruta)],
                       check=True, capture_output=True, text=True)
    v = json.loads(r.stdout)["streams"][0]
    giro = next((abs(int(s["rotation"])) for s in v.get("side_data_list", []) if "rotation" in s), 0)
    w, h = (v["height"], v["width"]) if giro in (90, 270) else (v["width"], v["height"])
    a, b = v["avg_frame_rate"].split("/")
    return w, h, float(a) / float(b)


def curva(puntos, t, suave=.35):
    """Interpola los puntos y redondea las esquinas (media de medio segundo largo) para que no haya tirones."""
    p = np.array(puntos, float)
    dt = 1 / 120
    eje = np.arange(p[0, 0] - 2, p[-1, 0] + 2, dt)
    v = np.interp(eje, p[:, 0], p[:, 1])
    if suave:
        n = int(3 * suave / dt)
        g = np.exp(-.5 * (np.arange(-n, n + 1) * dt / suave) ** 2)
        v = np.convolve(np.pad(v, n, mode="edge"), g / g.sum(), mode="valid")
    return np.interp(t, eje, v)


def movimiento(a, b):
    """Movimiento de la cámara entre dos fotogramas seguidos (giro, zoom y desplazamiento)."""
    k = 4
    ga, gb = (cv2.cvtColor(cv2.resize(x, None, fx=1 / k, fy=1 / k, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY) for x in (a, b))
    p = cv2.goodFeaturesToTrack(ga, 300, .01, 12)
    if p is None:
        return np.eye(3)
    q, ok, _ = cv2.calcOpticalFlowPyrLK(ga, gb, p, None)
    ok = ok.ravel() == 1
    m, _ = cv2.estimateAffinePartial2D(p[ok] * k, q[ok] * k, method=cv2.RANSAC, ransacReprojThreshold=3)
    return np.eye(3) if m is None else np.vstack([m, [0, 0, 1]])


def preparar(nombre, origen, salida=None):
    r = RECETAS[nombre]
    w, h, fps = sonda(origen)
    n = round(r["tiempo"][-1][0] * FPS)
    ts = np.arange(n) / FPS
    fuente = curva(r["tiempo"], ts, .12 if len(r["tiempo"]) > 2 else 0) * fps   # fotograma del original (con decimales)
    enc = np.array(r["encuadre"], float)
    cx, y0, alto = (curva(enc[:, [0, i]], ts) for i in (1, 2, 3))
    salida = Path(salida or AQUI / "fondos" / f"{nombre}.mp4")
    salida.parent.mkdir(parents=True, exist_ok=True)
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(origen), "-map", "0:v:0", "-fps_mode", "passthrough",
                            "-vf", f"scale=in_color_matrix=bt709:out_range=pc:{FINO},format=rgb24", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    cod = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{ANCHO}x{ALTO}", "-r", str(FPS),
                            "-i", "-", "-vf", f"scale=out_color_matrix=bt709:out_range=tv:{FINO},format=yuv420p", "-an", "-map_metadata", "-1",
                            "-c:v", "libx265", "-preset", "medium", "-crf", "23", "-tag:v", "hvc1", "-x265-params", "log-level=error:vbv-maxrate=9000:vbv-bufsize=14000",
                            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                            "-movflags", "+faststart", str(salida)], stdin=subprocess.PIPE)
    leidos, act, sig = -1, None, None

    def leer():
        d = dec.stdout.read(w * h * 3)
        return np.frombuffer(d, np.uint8).reshape(h, w, 3) if len(d) == w * h * 3 else None

    for i in range(n):
        base = int(np.floor(fuente[i])) if r.get("paisaje") else int(round(fuente[i]))
        while leidos < base:
            act, sig = (sig if sig is not None else leer()), None
            leidos += 1
        frac = fuente[i] - base
        m = np.eye(3)
        if r.get("paisaje") and frac > .02:      # entre dos fotogramas: se mueve el fotograma lo que se movió la cámara
            if sig is None:
                sig = leer()
            if sig is not None:
                m = np.eye(3) + (movimiento(act, sig) - np.eye(3)) * frac
        # recorte a 2x (sin saltos de un píxel) y reducción por área
        H = alto[i] * h
        s = 2 * ALTO / H
        x = min(max(cx[i] * w - H * ANCHO / ALTO / 2, 0), w - H * ANCHO / ALTO)
        y = min(max(y0[i] * h, 0), h - H)
        c = np.array([[s, 0, -x * s], [0, s, -y * s], [0, 0, 1]])
        grande = cv2.warpAffine(act, (c @ m)[:2], (2 * ANCHO, 2 * ALTO), flags=cv2.INTER_CUBIC if s > 1 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        cod.stdin.write(cv2.resize(grande, (ANCHO, ALTO), interpolation=cv2.INTER_AREA).tobytes())
    cod.stdin.close()
    cod.wait()
    dec.kill()
    print(f"{salida.name}: {n / FPS:.1f} s, {salida.stat().st_size / 1e6:.1f} MB")
    return salida


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in RECETAS:
        sys.exit(__doc__ + "\nRecetas: " + ", ".join(RECETAS))
    preparar(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
