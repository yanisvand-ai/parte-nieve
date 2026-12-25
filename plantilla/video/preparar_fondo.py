"""Convierte un vídeo grabado con el móvil en un fondo para la story del parte (1080x1920, 30 fps, sin sonido).

    python plantilla/video/preparar_fondo.py veleta ~/Descargas/IMG_0656.mov

El primer dato es el nombre de la receta (abajo, en RECETAS) y el segundo el vídeo original.
Deja el resultado en plantilla/video/fondos/<nombre>.mp4, sin los datos del móvil (lugar y fecha de grabación).
No lo usa el robot cada mañana: solo hace falta al añadir un vídeo. Necesita ffmpeg, numpy y opencv-python-headless.

Receta de un vídeo nuevo:
    tiempo:   [(segundo de la story, segundo del vídeo original), ...]. El ritmo sale de aquí: 10 s de story con
              7 s de original es cámara lenta.
    encuadre: [(segundo de la story, centro x, borde de arriba, alto), ...], en fracción del vídeo original (0 a 1).
              Con (0, .5, 0, 1) se usa el vídeo vertical entero. El ancho sale solo (9:16). Si se sale un poco por
              arriba se completa con el reflejo del cielo, y por abajo se estira la nieve que queda detrás de los datos.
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
    # El trozo más nítido del vídeo (justo al cambiar el iPhone de lente), sin el zoom y a cámara muy lenta.
    # Vídeo horizontal. "nitido": segundos de los que sale el detalle de la montaña
    "veleta": {
        "tiempo": [(0, 1.60), (15, 4.60)], "lenta": "fija", "nitido": (1.60, 2.70),
        "encuadre": [(0, .452, .111, .889), (15, .436, .111, .889)],
    },
    # Nacho bajando en Borreguiles: el encuadre le sigue para que quede en el hueco entre los bloques
    "borreguiles": {
        "tiempo": [(0, 0), (11.2, 11.2)],
        "encuadre": [(0, .44, .06, .8), (1.2, .51, .09, .8), (2.3, .60, .115, .8), (2.9, .60, .125, .8), (4.2, .40, .17, .8), (4.8, .40, .19, .8),
                     (6.1, .60, .20, .8), (6.7, .60, .20, .8), (8.1, .40, .175, .8), (8.6, .40, .145, .8), (9.9, .56, .09, .8), (11.2, .47, .08, .8)],
    },
    # Barrido de Borreguiles al Veleta: al final baja un poco la imagen para que la cumbre no quede detrás del título
    "panoramica": {
        "tiempo": [(0, 1.95), (13, 14.95)],
        "encuadre": [(0, .5, 0, 1), (4.5, .5, 0, 1), (7, .5, -.06, 1), (9, .5, -.10, 1), (11.5, .5, -.10, 1), (13, .5, -.07, 1)],
    },
    # Chaqueta blanca: desde que empieza el primer giro, a cámara lenta y acercándose según se aleja
    "chaqueta-blanca": {
        "tiempo": [(0, 7.0), (10, 12.38)], "lenta": "flujo",
        "encuadre": [(0, .48, .231, .769), (1.85, .48, .242, .758), (3.7, .50, .242, .735), (5.56, .51, .247, .704),
                     (7.4, .51, .255, .671), (9.26, .53, .246, .637), (10, .53, .247, .625)],
    },
    # Nacho con los brazos en alto (el primer vídeo que se usó, ya en 1080x1920): la imagen sube cuando se aleja
    "nacho": {
        "tiempo": [(0, 0), (13, 13)],
        "encuadre": [(0, .5, 0, 1), (5.2, .5, 0, 1), (7.5, .5, .085, .955), (9.5, .5, .145, .943), (13, .5, .150, .943)],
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
    sobra = y + alto - img.shape[0]
    if sobra > .5:                                # se sale por abajo: se estira poco a poco el 38 % de abajo
        v, desde = (np.arange(2 * ALTO) + .5) / (2 * ALTO), .62
        k = np.clip((v - desde) / (1 - desde), 0, 1)
        filas = y + alto * (v - k * k * sobra / alto) - .5
        columnas = x + (np.arange(2 * ANCHO) + .5) / s - .5
        grande = cv2.remap(img, *np.meshgrid(columnas.astype(np.float32), filas.astype(np.float32)), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101)
        return cv2.resize(grande, (ANCHO, ALTO), interpolation=cv2.INTER_AREA)
    m = np.array([[s, 0, -x * s], [0, s, -y * s]])
    grande = cv2.warpAffine(img, m, (2 * ANCHO, 2 * ALTO), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101)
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


def movimiento(a, b):
    """Movimiento de la cámara entre dos fotogramas seguidos (giro, zoom y desplazamiento), en píxeles del original."""
    k = 4
    ga, gb = (cv2.cvtColor(cv2.resize(x, None, fx=1 / k, fy=1 / k, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY) for x in (a, b))
    p = cv2.goodFeaturesToTrack(ga, 400, .01, 12)
    q, ok, _ = cv2.calcOpticalFlowPyrLK(ga, gb, p, None)
    ok = ok.ravel() == 1
    m, _ = cv2.estimateAffinePartial2D(p[ok] * k, q[ok] * k, method=cv2.RANSAC, ransacReprojThreshold=3)
    return np.vstack([m, [0, 0, 1]])


def camara_fija(origen, w, h, fuente, caja, nitido, sigma=2.5):
    """Cámara muy lenta de un paisaje. Alinea todos los fotogramas con el primero (quita el pulso y el zoom). El detalle
    sale de sumar los más nítidos; lo que se mueve de verdad (la nieve que levanta el viento) se añade encima suavizado."""
    n0, n1 = int(fuente[0]), int(np.ceil(fuente[-1]))
    x0, y0, x1, y1 = caja
    tam, T = (x1 - x0, y1 - y0), np.array([[1., 0, x0], [0, 1, y0], [0, 0, 1]])
    S = np.array([[2, 0, .5], [0, 2, .5], [0, 0, 1]])                            # de la copia a mitad de tamaño a la entera
    alineados, cubre, M, ant, ref, parecido = [], [], np.eye(3), None, None, []
    for f in leer(origen, w, h, n0, n1):
        g = cv2.cvtColor(cv2.resize(f, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
        if ref is None:
            ref = g[y0 // 2:y1 // 2, x0 // 2:x1 // 2]
            mascara = np.zeros_like(ref)
            mascara[int(.33 * ref.shape[0]):int(.80 * ref.shape[0])] = 255      # solo la montaña: el cielo no sirve para alinear
        else:
            M = movimiento(ant, f) @ M                                          # de coordenadas del primero a las de este
            m = (np.linalg.inv(S) @ M @ T @ S).astype(np.float32)
            donde = cv2.warpPerspective(mascara, m, g.shape[::-1], flags=cv2.INTER_NEAREST)
            c, m = cv2.findTransformECC(ref, g, m, cv2.MOTION_HOMOGRAPHY,
                                        (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-7), donde, 5)
            parecido.append(c)
            M = S @ m @ np.linalg.inv(S) @ np.linalg.inv(T)
            M /= M[2, 2]
        ant = f
        modo = cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP
        alineados.append(cv2.warpPerspective(f, M @ T, tam, flags=modo, borderMode=cv2.BORDER_REPLICATE))
        borde = cv2.warpPerspective(np.full((h, w), 255, np.uint8), M @ T, tam, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        cubre.append(cv2.GaussianBlur(cv2.erode(borde, np.ones((41, 41), np.uint8)), (0, 0), 12))
    print(f"{len(alineados)} fotogramas alineados (parecido mínimo {min(parecido):.4f})")

    def media(ks, pesos):
        a, b = np.zeros((*tam[::-1], 3), np.float32), np.zeros(tam[::-1], np.float32)
        for k, p in zip(ks, pesos):
            c = cubre[k].astype(np.float32) * (p / 255)
            a += alineados[k] * c[..., None]
            b += c
        return a / np.maximum(b, 1e-6)[..., None], b

    fps = (n1 - n0) / max(nitido[2], 1e-6)
    ks = range(int((nitido[1] - nitido[0]) * fps) + 1)
    base, _ = media(ks, np.ones(len(ks)))
    base += .55 * (base - cv2.GaussianBlur(base, (0, 0), 1.2))                  # recupera la nitidez que quita la suma
    chica = (tam[0] // 4, tam[1] // 4)
    for u in fuente - n0:
        ks = [k for k in range(len(alineados)) if abs(k - u) <= 3 * sigma]
        ahora, peso = media(ks, np.exp(-.5 * ((np.array(ks) - u) / sigma) ** 2))
        dif = cv2.resize((ahora - base) * np.clip(peso * 2, 0, 1)[..., None], chica, interpolation=cv2.INTER_AREA)
        dif = cv2.resize(cv2.GaussianBlur(dif, (0, 0), 2.2), tam, interpolation=cv2.INTER_CUBIC)
        yield np.clip(base + dif, 0, 255).astype(np.uint8), x0, y0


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
    xs, ys = np.clip(cx * w - ancho / 2, 0, w - ancho), arriba * h
    modo = r.get("lenta")
    if modo == "fija":
        margen = 70
        caja = (int(max(xs.min() - margen, 0)), int(max(ys.min() - margen, 0)),
                int(min((xs + ancho).max() + margen, w)), int(min((ys + alto).max() + margen, h)))
        fotogramas = camara_fija(origen, w, h, fuente, caja, (*r["nitido"], r["tiempo"][-1][1] - r["tiempo"][0][1]))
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
