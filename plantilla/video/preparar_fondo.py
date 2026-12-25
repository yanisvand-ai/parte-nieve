"""Convierte un vídeo grabado con el móvil en un fondo para la story del parte (1080x1920, 30 fps, sin sonido).

    python plantilla/video/preparar_fondo.py veleta ~/Descargas/IMG_0656.mov

El primer dato es el nombre de la receta (abajo, en RECETAS) y el segundo el vídeo original.
Deja el resultado en plantilla/video/fondos/<nombre>.mp4, sin los datos del móvil (lugar y fecha de grabación).
No lo usa el robot cada mañana: solo hace falta al añadir un vídeo. Necesita ffmpeg, numpy y opencv-python-headless.

Receta de un vídeo nuevo:
    tiempo:   [(segundo de la story, segundo del vídeo original), ...]. El ritmo sale de aquí: 10 s de story con
              7 s de original es cámara lenta.
    encuadre: [(segundo de la story, centro x, borde de arriba, alto), ...], en fracción del vídeo original (0 a 1).
              Con (0, .5, 0, 1) se usa el vídeo vertical entero. El ancho sale solo (9:16).
    lenta:    cómo se crean los fotogramas que faltan en cámara lenta (sin esto, se repiten y va a saltos):
              "flujo" si hay alguien moviéndose; "fija" si la cámara apenas se mueve y no hay nadie (admite 10 veces más lento).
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
    # Los primeros segundos, antes de que el iPhone haga zoom, a cámara muy lenta (vídeo horizontal)
    "veleta": {
        "tiempo": [(0, .04), (11, 1.30)], "lenta": "fija",
        "encuadre": [(0, .4535, .058, .889), (11, .4425, .058, .889)],
    },
    # Nacho bajando en Borreguiles: se acerca un poco para que quede siempre por debajo de los datos
    "borreguiles": {
        "tiempo": [(0, 0), (11.2, 11.2)],
        "encuadre": [(0, .5, 0, 1), (1.5, .5, 0, .965), (3.5, .5, 0, .925), (8.0, .5, 0, .905), (9.3, .5, 0, .875), (11.2, .5, 0, .86)],
    },
    # Barrido de Borreguiles al Veleta
    "panoramica": {"tiempo": [(0, 1.95), (13, 14.95)], "encuadre": [(0, .5, 0, 1), (13, .5, 0, 1)]},
    # Chaqueta blanca: empieza cuando ya ha bajado un poco y se la ve entera por debajo de los datos
    "chaqueta-blanca": {
        "tiempo": [(0, 5.45), (10, 12.35)], "lenta": "flujo",
        "encuadre": [(0, .5, 0, .943), (10, .5, 0, .943)],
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
    """Interpola los puntos y redondea las esquinas para que no haya tirones."""
    p = np.array(puntos, float)
    dt = 1 / 120
    eje = np.arange(p[0, 0] - 2, p[-1, 0] + 2, dt)
    v = np.interp(eje, p[:, 0], p[:, 1])
    if suave:
        n = int(3 * suave / dt)
        g = np.exp(-.5 * (np.arange(-n, n + 1) * dt / suave) ** 2)
        v = np.convolve(np.pad(v, n, mode="edge"), g / g.sum(), mode="valid")
    return np.interp(t, eje, v)


def leer(origen, w, h, desde, hasta):
    """Fotogramas desde..hasta (incluidos) del original, en RGB."""
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(origen), "-map", "0:v:0", "-fps_mode", "passthrough", "-vf",
                            f"select=between(n\\,{desde}\\,{hasta}),scale=in_color_matrix=bt709:out_range=pc:{FINO},format=rgb24",
                            "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    try:
        while len(d := dec.stdout.read(w * h * 3)) == w * h * 3:
            yield np.frombuffer(d, np.uint8).reshape(h, w, 3)
    finally:
        dec.kill()


def recortar(img, x, y, alto):
    """Recorte 9:16 que empieza en (x, y), sin saltos de un píxel: a doble tamaño y reducido por área."""
    s = 2 * ALTO / alto
    m = np.array([[s, 0, -x * s], [0, s, -y * s]])
    grande = cv2.warpAffine(img, m, (2 * ANCHO, 2 * ALTO), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return cv2.resize(grande, (ANCHO, ALTO), interpolation=cv2.INTER_AREA)


def normales(origen, w, h, fuente):
    """El fotograma del original más cercano a cada momento."""
    n = np.round(fuente).astype(int)
    origenes, k, act = leer(origen, w, h, n[0], n[-1]), n[0] - 1, None
    for i in n:
        while k < i:
            act, k = next(origenes, act), k + 1
        yield act, 0, 0


def con_flujo(origen, w, h, fuente):
    """Cámara lenta con gente: calcula cómo se mueve cada punto entre dos fotogramas y dibuja los de en medio."""
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    malla = np.stack(np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)), -1)
    origenes, k = leer(origen, w, h, int(fuente[0]), int(np.ceil(fuente[-1])) + 1), int(fuente[0])
    a, b, flujos = next(origenes), next(origenes), None
    gris = lambda im: cv2.cvtColor(cv2.resize(im, (w // 2, h // 2), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    for u in fuente:
        while k < int(u):
            a, b, k, flujos = b, next(origenes, b), k + 1, None
        f = float(u - k)
        if f < .02:
            yield a, 0, 0
            continue
        if flujos is None:
            ga, gb = gris(a), gris(b)
            ida, vuelta = dis.calc(ga, gb, None), dis.calc(gb, ga, None)
            # donde la ida y la vuelta no cuadran (un bastón rápido) no se mezclan los dos fotogramas: saldría doble
            chica = malla[:h // 2, :w // 2]
            error = np.linalg.norm(ida + cv2.remap(vuelta, chica + ida, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), axis=2)
            error = cv2.dilate(np.clip((error - 1) / 1.5, 0, 1), np.ones((9, 9), np.uint8))
            duda = cv2.resize(cv2.GaussianBlur(error, (0, 0), 4), (w, h), interpolation=cv2.INTER_LINEAR)
            flujos = [cv2.resize(x, (w, h), interpolation=cv2.INTER_LINEAR) * 2 for x in (ida, vuelta)]
        ab, ba = flujos
        ia = cv2.remap(a, malla + (-(1 - f) * f * ab + f * f * ba), None, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        ib = cv2.remap(b, malla + ((1 - f) ** 2 * ab - f * (1 - f) * ba), None, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        peso = f + duda * (round(f) - f)
        yield cv2.blendLinear(ia, ib, 1 - peso, peso), 0, 0


def camara_fija(origen, w, h, fuente, caja, sigma=1.8):
    """Cámara muy lenta de un paisaje: alinea todos los fotogramas con el del medio (quita el pulso) y cada momento es
    la media de los que tiene alrededor. Así solo se mueve lo que se mueve de verdad y desaparece el ruido."""
    n0, n1 = int(fuente[0]), int(np.ceil(fuente[-1]))
    x0, y0, x1, y1 = caja
    fr = [f[y0:y1, x0:x1].copy() for f in leer(origen, w, h, n0, n1)]
    gris = [cv2.cvtColor(cv2.resize(f, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY) for f in fr]
    ref, S = gris[len(fr) // 2], np.diag([2., 2., 1.])
    mascara = np.zeros_like(ref); mascara[int(.40 * ref.shape[0]):] = 255     # solo la montaña: el cielo no sirve para alinear
    alineados = []
    for f, g in zip(fr, gris):
        p = cv2.goodFeaturesToTrack(ref, 1500, .01, 8, mask=mascara)
        q, ok, _ = cv2.calcOpticalFlowPyrLK(ref, g, p, None, winSize=(31, 31), maxLevel=4)
        ok = ok.ravel() == 1
        m, _ = cv2.findHomography(p[ok], q[ok], cv2.RANSAC, 1.0)
        _, m = cv2.findTransformECC(ref, g, (m / m[2, 2]).astype(np.float32), cv2.MOTION_HOMOGRAPHY,
                                    (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 40, 1e-6), mascara, 5)
        m = S @ m @ np.linalg.inv(S)
        alineados.append(cv2.warpPerspective(f, m, (f.shape[1], f.shape[0]), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE))
    for u in fuente - n0:
        ks = [k for k in range(len(fr)) if abs(k - u) <= 3 * sigma]
        pesos = np.exp(-.5 * ((np.array(ks) - u) / sigma) ** 2)
        media = np.zeros(fr[0].shape, np.float32)
        for k, p in zip(ks, pesos / pesos.sum()):
            media += alineados[k] * np.float32(p)
        media += .6 * (media - cv2.GaussianBlur(media, (0, 0), 1.4))      # recupera la nitidez que quita la media
        yield np.clip(media, 0, 255).astype(np.uint8), x0, y0


def preparar(nombre, origen, salida=None):
    r = RECETAS[nombre]
    w, h, fps = sonda(origen)
    n = round(r["tiempo"][-1][0] * FPS)
    ts = np.arange(n) / FPS
    fuente = curva(r["tiempo"], ts, .12 if len(r["tiempo"]) > 2 else 0) * fps   # fotograma del original (con decimales)
    enc = np.array(r["encuadre"], float)
    cx, arriba, alto = (curva(enc[:, [0, i]], ts) for i in (1, 2, 3))
    alto = alto * h
    ancho = alto * ANCHO / ALTO
    xs, ys = np.clip(cx * w - ancho / 2, 0, w - ancho), np.clip(arriba * h, 0, h - alto)
    modo = r.get("lenta")
    if modo == "fija":
        margen = 70
        caja = (int(max(xs.min() - margen, 0)), int(max(ys.min() - margen, 0)),
                int(min((xs + ancho).max() + margen, w)), int(min((ys + alto).max() + margen, h)))
        fotogramas = camara_fija(origen, w, h, fuente, caja)
    else:
        fotogramas = (con_flujo if modo == "flujo" else normales)(origen, w, h, fuente)
    salida = Path(salida or AQUI / "fondos" / f"{nombre}.mp4")
    salida.parent.mkdir(parents=True, exist_ok=True)
    cod = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{ANCHO}x{ALTO}", "-r", str(FPS),
                            "-i", "-", "-vf", f"scale=out_color_matrix=bt709:out_range=tv:{FINO},format=yuv420p", "-an", "-map_metadata", "-1",
                            "-c:v", "libx265", "-preset", "medium", "-crf", "16" if modo == "fija" else "23", "-tag:v", "hvc1", "-x265-params", "log-level=error:keyint=600:vbv-maxrate=9000:vbv-bufsize=14000",
                            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                            "-movflags", "+faststart", str(salida)], stdin=subprocess.PIPE)
    for i, (img, ox, oy) in enumerate(fotogramas):
        cod.stdin.write(recortar(img, xs[i] - ox, ys[i] - oy, alto[i]).tobytes())
    cod.stdin.close()
    cod.wait()
    print(f"{salida.name}: {n / FPS:.1f} s, {salida.stat().st_size / 1e6:.1f} MB")
    return salida


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in RECETAS:
        sys.exit(__doc__ + "\nRecetas: " + ", ".join(RECETAS))
    preparar(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
