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
    # El trozo más nítido del vídeo (justo al cambiar el iPhone de lente), sin el zoom y a cámara muy lenta. La cumbre
    # queda por encima del título. Vídeo horizontal. "nitido": segundos de los que sale la imagen de la montaña.
    # "detalle": momentos en los que el móvil ya se había acercado; de ahí sale el detalle fino de la cumbre
    "veleta": {
        "tiempo": [(0, 1.60), (15, 4.60)], "lenta": "fija", "nitido": (1.60, 2.70),
        "detalle": [(4.2, 4.6), (7.0, 7.4), (9.8, 10.2), (13.2, 15.7)],
        "encuadre": [(0, .420, .318, .68), (15, .406, .318, .68)],
    },
    # Nacho bajando en Borreguiles: el encuadre baja con la cámara para que la estación se vea siempre encima del título
    "borreguiles": {
        "tiempo": [(0, 0), (11.2, 11.2)], "suave": .6,
        "encuadre": [(0, .5, 0, 1), (2, .5, 0, 1), (4, .48, .025, .95), (6, .54, .076, .90), (8, .45, .10, .85), (9.5, .52, .115, .82), (11.2, .46, .137, .80)],
    },
    # El observatorio, a cámara muy lenta y siempre encima del título. "sigue": dónde está en el primer fotograma; con
    # "sigue", el encuadre dice en qué parte de la imagen queda (a lo ancho y a lo alto) y cuánto se ve
    "panoramica": {
        "tiempo": [(0, .70), (13, 3.20)], "lenta": "flujo", "sigue": (.133, .419), "nitidez": .6,
        "encuadre": [(0, .24, .112, .47), (13, .80, .112, .47)],
    },
    # Chaqueta blanca: desde que empieza el primer giro, a cámara lenta, con la estación encima del título
    "chaqueta-blanca": {
        "tiempo": [(0, 7.0), (10, 12.38)], "lenta": "flujo", "suave": .6,
        "encuadre": [(0, .45, .262, .63), (3.7, .52, .262, .60), (7.4, .50, .240, .57), (10, .555, .205, .54)],
    },
    # Nacho con los brazos en alto: el primer vídeo que se usó, entero (ya estaba en 1080x1920)
    "nacho": {"tiempo": [(0, .3), (13, 13.3)], "encuadre": [(0, .5, 0, 1), (13, .5, 0, 1)]},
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


def leer(origen, w, h, desde, hasta, inicio=0):
    """Fotogramas desde..hasta (incluidos) del original, en RGB. Se cuentan a partir del segundo "inicio"."""
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", str(inicio), "-i", str(origen), "-map", "0:v:0", "-fps_mode", "passthrough", "-vf",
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
        yield act, 0, 0, 1


def seguir(origen, w, h, fuente, punto):
    """Por dónde va un punto del paisaje en cada momento, en píxeles del original. Al encuadrar respecto a él, el pulso desaparece."""
    n0, modelo, x, y, donde = int(fuente[0]), None, punto[0] * w, punto[1] * h, []
    for f in leer(origen, w, h, n0, int(np.ceil(fuente[-1])) + 1):
        g = cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)
        if modelo is None:
            x0, y0 = int(x) - 150, int(y) - 80
            modelo, dx, dy = g[y0:y0 + 160, x0:x0 + 300], x - x0, y - y0
        else:
            x0, y0 = max(int(x - dx) - 50, 0), max(int(y - dy) - 50, 0)
            r = cv2.matchTemplate(g[y0:y0 + 260, x0:x0 + 400], modelo, cv2.TM_CCOEFF_NORMED)
            j, i = np.unravel_index(r.argmax(), r.shape)
            fino = lambda v: 0 if len(v) < 3 else .5 * (v[0] - v[2]) / (v[0] - 2 * v[1] + v[2])     # el máximo, entre píxel y píxel
            x, y = x0 + i + fino(r[j, i - 1:i + 2]) + dx, y0 + j + fino(r[j - 1:j + 2, i]) + dy
        donde.append((x, y))
    t = np.arange(len(donde)) + n0
    return np.interp(fuente, t, [q[0] for q in donde]), np.interp(fuente, t, [q[1] for q in donde])


def con_flujo(origen, w, h, fuente, xs, ys, alto):
    """Cámara lenta con gente: calcula cómo se mueve cada punto entre dos fotogramas y dibuja los de en medio (solo la zona que se va a ver)."""
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    origenes, k = leer(origen, w, h, int(fuente[0]), int(np.ceil(fuente[-1])) + 1), int(fuente[0])
    a, b, flujos = next(origenes), next(origenes), None
    gris = lambda im: cv2.cvtColor(cv2.resize(im, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    for u in fuente:
        while k < int(u):
            a, b, k, flujos = b, next(origenes, b), k + 1, None
        f = float(u - k)
        if f < .02:
            yield a, 0, 0, 1
            continue
        if flujos is None:
            juntos = fuente.astype(int) == k                                    # los momentos que salen de esta pareja de fotogramas
            izq, arr = (int(max(v[juntos].min() - 64, 0)) // 2 * 2 for v in (xs, ys))
            der = int(min((xs + alto * ANCHO / ALTO)[juntos].max() + 64, w)) // 2 * 2
            aba = int(min((ys + alto)[juntos].max() + 64, h)) // 2 * 2
            za, zb = a[arr:aba, izq:der], b[arr:aba, izq:der]
            ah, an = za.shape[:2]
            malla = np.stack(np.meshgrid(np.arange(an, dtype=np.float32), np.arange(ah, dtype=np.float32)), -1)
            ga, gb = gris(za), gris(zb)
            ida, vuelta = dis.calc(ga, gb, None), dis.calc(gb, ga, None)
            # donde la ida y la vuelta no cuadran (un bastón rápido) no se mezclan los dos fotogramas: saldría doble
            chica = malla[:ah // 2, :an // 2]
            error = np.linalg.norm(ida + cv2.remap(vuelta, chica + ida, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), axis=2)
            error = cv2.dilate(np.clip((error - 1) / 1.5, 0, 1), np.ones((9, 9), np.uint8))
            duda = cv2.resize(cv2.GaussianBlur(error, (0, 0), 4), (an, ah), interpolation=cv2.INTER_LINEAR)
            flujos = [cv2.resize(x, (an, ah), interpolation=cv2.INTER_LINEAR) * 2 for x in (ida, vuelta)]
        ab, ba = flujos
        ia = cv2.remap(za, malla + (-(1 - f) * f * ab + f * f * ba), None, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        ib = cv2.remap(zb, malla + ((1 - f) ** 2 * ab - f * (1 - f) * ba), None, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        peso = f + duda * (round(f) - f)
        yield cv2.blendLinear(ia, ib, 1 - peso, peso), izq, arr, 1


def movimiento(a, b):
    """Movimiento de la cámara entre dos fotogramas seguidos (giro, zoom y desplazamiento), en píxeles del original."""
    k = 4
    ga, gb = (cv2.cvtColor(cv2.resize(x, None, fx=1 / k, fy=1 / k, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY) for x in (a, b))
    p = cv2.goodFeaturesToTrack(ga, 400, .01, 12)
    q, ok, _ = cv2.calcOpticalFlowPyrLK(ga, gb, p, None)
    ok = ok.ravel() == 1
    m, _ = cv2.estimateAffinePartial2D(p[ok] * k, q[ok] * k, method=cv2.RANSAC, ransacReprojThreshold=3)
    return np.vstack([m, [0, 0, 1]])


def homografia(a, b):
    """Paso de un fotograma a otro parecido, en píxeles del original."""
    ga, gb = (cv2.cvtColor(cv2.resize(x, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY) for x in (a, b))
    p = cv2.goodFeaturesToTrack(ga, 1500, .005, 9)
    q, ok, _ = cv2.calcOpticalFlowPyrLK(ga, gb, p, None, winSize=(25, 25), maxLevel=4)
    ok = ok.ravel() == 1
    return cv2.findHomography((p[ok] + .25) * 2, (q[ok] + .25) * 2, cv2.RANSAC, 1.0)[0]


def reconocer(base, f):
    """Paso de una imagen a otra de la misma montaña a otra escala."""
    sift = cv2.SIFT_create(9000)
    (k0, d0), (k1, d1) = (sift.detectAndCompute(cv2.cvtColor(x, cv2.COLOR_RGB2GRAY), None)
                          for x in (base, cv2.resize(f, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)))
    b = [m for m, otro in cv2.BFMatcher().knnMatch(d0, d1, k=2) if m.distance < .75 * otro.distance]
    return cv2.findHomography(np.float32([k0[m.queryIdx].pt for m in b]), np.float32([k1[m.trainIdx].pt for m in b]) * 2 + .5, cv2.RANSAC, 3.0)[0]


def camara_fija(origen, w, h, fps, fuente, caja, nitido, detalle, sigma=2.5, rejilla=1.5):
    """Cámara muy lenta de un paisaje. Alinea todos los fotogramas con el primero (quita el pulso y el zoom) y hace una sola
    imagen de la montaña: la suma de los de "nitido" y, donde llegan, el detalle fino de los momentos en los que el móvil se
    había acercado. Lo que se mueve de verdad (la nieve que levanta el viento) sale de los fotogramas de cada momento."""
    n0, n1 = int(fuente[0]), int(np.ceil(fuente[-1]))
    x0, y0, x1, y1 = caja
    tam = (int((x1 - x0) * rejilla), int((y1 - y0) * rejilla))                  # la montaña se monta en una rejilla más fina
    chica = ((x1 - x0) // 4, (y1 - y0) // 4)                                    # y el movimiento, en una copia pequeña
    A = np.array([[1 / rejilla, 0, x0], [0, 1 / rejilla, y0], [0, 0, 1.]])      # de la rejilla al primer fotograma
    T, S = np.array([[1., 0, x0], [0, 1, y0], [0, 0, 1]]), np.array([[2, 0, .5], [0, 2, .5], [0, 0, 1]])
    blanco = np.full((h, w), 255, np.uint8)

    def encajar(f, M):
        """El fotograma f en la rejilla (M: de la rejilla a f) y hasta dónde llega."""
        reduce = np.sqrt(abs(np.linalg.det((M / M[2, 2])[:2, :2])))
        if reduce > 1.05:                                                       # tiene más detalle del que cabe: se suaviza antes de reducir
            f = cv2.GaussianBlur(f, (0, 0), .42 * np.sqrt(reduce ** 2 - 1))
        z = cv2.warpPerspective(f, M, tam, flags=cv2.WARP_INVERSE_MAP | (cv2.INTER_CUBIC if reduce > 1.05 else cv2.INTER_LANCZOS4), borderMode=cv2.BORDER_REPLICATE)
        c = cv2.erode(cv2.warpPerspective(blanco, M, tam, flags=cv2.WARP_INVERSE_MAP | cv2.INTER_LINEAR), np.ones((61, 61), np.uint8))
        return z, c.astype(np.float32) / 255

    cero = lambda: [np.zeros((*tam[::-1], 3), np.float32), np.full(tam[::-1], 1e-6, np.float32)]
    suma, chicos, cubre, M, ant, ref, parecido = cero(), [], [], np.eye(3), None, None, []
    for k, f in enumerate(leer(origen, w, h, n0, n1)):
        g = cv2.cvtColor(cv2.resize(f, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
        if ref is None:
            ref = g[y0 // 2:y1 // 2, x0 // 2:x1 // 2]
            mascara = np.zeros_like(ref)
            mascara[int(.12 * ref.shape[0]):int(.80 * ref.shape[0])] = 255      # solo la montaña: el cielo no sirve para alinear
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
        z, c = encajar(f, M @ A)
        if k == 0:
            c = np.maximum(c, 1e-3)                                             # el borde de abajo solo lo tiene el primero
        if k <= (nitido[1] - nitido[0]) * fps:
            suma[0] += z * c[..., None]
            suma[1] += c
        chicos.append(cv2.resize(z, chica, interpolation=cv2.INTER_AREA).astype(np.float32))
        cubre.append(cv2.GaussianBlur(cv2.resize(c, chica, interpolation=cv2.INTER_AREA), (0, 0), 3))
    print(f"{len(chicos)} fotogramas alineados (parecido mínimo {min(parecido):.4f})")

    ancha = suma[0] / suma[1][..., None]
    fino = lambda x, s: x - cv2.GaussianBlur(x, (0, 0), s)
    base = ancha + .8 * fino(ancha, 1.7)                                        # recupera la nitidez que quita la suma
    for desde, hasta in detalle:
        n = int((hasta - desde) * fps)                                          # con una docena basta (y caben en la memoria)
        fs = [f for i, f in enumerate(leer(origen, w, h, 0, n, desde)) if i % max(1, n // 12) == 0]
        medio = fs[len(fs) // 2]
        Hm, (z, c) = reconocer(np.clip(base, 0, 255).astype(np.uint8), medio), cero()
        for f in fs:
            zf, cf = encajar(f, Hm if f is medio else homografia(medio, f) @ Hm)
            z += zf * cf[..., None]
            c += cf
        z /= c[..., None]
        z += .5 * fino(z, 1.3)
        llega = cv2.erode((c > .98 * len(fs)).astype(np.float32), np.ones((61, 61), np.uint8))
        llega = cv2.GaussianBlur(llega, (0, 0), 24, borderType=cv2.BORDER_REPLICATE)
        base += llega[..., None] * (fino(z, 16) - fino(base, 16))               # solo el detalle: la luz sigue siendo la misma
    base_chica = cv2.resize(ancha, chica, interpolation=cv2.INTER_AREA)
    for u in fuente - n0:
        ks = [k for k in range(len(chicos)) if abs(k - u) <= 3 * sigma]
        p = np.exp(-.5 * ((np.array(ks) - u) / sigma) ** 2)
        peso = sum(cubre[k] * q for k, q in zip(ks, p))
        ahora = sum(chicos[k] * (cubre[k] * q)[..., None] for k, q in zip(ks, p)) / np.maximum(peso, 1e-6)[..., None]
        dif = cv2.GaussianBlur((ahora - base_chica) * np.clip(peso * 2, 0, 1)[..., None], (0, 0), 2.2)
        yield np.clip(base + cv2.resize(dif, tam, interpolation=cv2.INTER_CUBIC), 0, 255).astype(np.uint8), x0, y0, rejilla


def preparar(nombre, origen, salida=None):
    r = RECETAS[nombre]
    w, h, fps = sonda(origen)
    n = round(r["tiempo"][-1][0] * FPS)
    ts = np.arange(n) / FPS
    fuente = curva(r["tiempo"], ts, .12 if len(r["tiempo"]) > 2 else 0) * fps   # fotograma del original (con decimales)
    paso = np.median(np.diff(fuente))
    if abs(paso - round(paso)) < .01:                                           # a velocidad normal, siempre el mismo salto (59,94 no es 60)
        fuente = round(fuente[0]) + round(paso) * np.arange(n)
    enc = np.array(r["encuadre"], float)
    cx, arriba, alto = (curva(enc[:, [0, i]], ts, r.get("suave", .35)) for i in (1, 2, 3))
    alto = alto * h
    ancho = alto * ANCHO / ALTO
    if "sigue" in r:                                                            # cx y arriba: en qué parte de la imagen queda ese punto
        px, py = seguir(origen, w, h, fuente, r["sigue"])
        xs, ys = np.clip(px - cx * ancho, 0, w - ancho), py - arriba * alto
    else:
        xs, ys = np.clip(cx * w - ancho / 2, 0, w - ancho), arriba * h
    modo = r.get("lenta")
    if modo == "fija":
        margen = 40
        caja = (int(max(xs.min() - margen, 0)), int(max(ys.min() - margen, 0)),
                int(min((xs + ancho).max() + margen, w)), int(min((ys + alto).max() + margen, h)))
        fotogramas = camara_fija(origen, w, h, fps, fuente, caja, r["nitido"], r.get("detalle", ()))
    else:
        fotogramas = con_flujo(origen, w, h, fuente, xs, ys, alto) if modo == "flujo" else normales(origen, w, h, fuente)
    salida = Path(salida or AQUI / "fondos" / f"{nombre}.mp4")
    salida.parent.mkdir(parents=True, exist_ok=True)
    cod = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{ANCHO}x{ALTO}", "-r", str(FPS),
                            "-i", "-", "-vf", f"scale=out_color_matrix=bt709:out_range=tv:{FINO},format=yuv420p", "-an", "-map_metadata", "-1",
                            "-c:v", "libx265", "-preset", "medium", "-crf", "16" if modo == "fija" else "19" if "nitidez" in r else "23", "-tag:v", "hvc1", "-x265-params", "log-level=error:keyint=600:vbv-maxrate=9000:vbv-bufsize=14000",
                            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                            "-movflags", "+faststart", str(salida)], stdin=subprocess.PIPE)
    for i, (img, ox, oy, k) in enumerate(fotogramas):
        f = recortar(img, (xs[i] - ox) * k, (ys[i] - oy) * k, alto[i] * k)
        if "nitidez" in r:
            f = cv2.addWeighted(f, 1 + r["nitidez"], cv2.GaussianBlur(f, (0, 0), 1.6), -r["nitidez"], 0)
        cod.stdin.write(f.tobytes())
    cod.stdin.close()
    cod.wait()
    print(f"{salida.name}: {n / FPS:.1f} s, {salida.stat().st_size / 1e6:.1f} MB")
    return salida


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in RECETAS:
        sys.exit(__doc__ + "\nRecetas: " + ", ".join(RECETAS))
    preparar(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
