"""Genera los MP4 de las stories (1080x1920, 30 fps) y sus imágenes.

Uso desde Python:
    from grabar_video import grabar_parte, foto_parte, grabar_cierre, leer_fondos
    fondo = leer_fondos()[0]                                                  # {"nombre", "numeros", "dias_grises"}
    grabar_parte(datos: dict, nevar: bool, fondo, salida="salida/parte.mp4")  # parte del día; dura lo que el vídeo de fondo
    foto_parte(datos, nevar, fondo, salida="salida/parte.jpg")                # lo mismo en imagen
    grabar_cierre({"dia", "mes", "diaSemana", "motivo"}, salida="salida/cierre.mp4")   # estación cerrada

Para ver cómo queda un fondo con datos de ejemplo (deja prueba.mp4 en esta carpeta):
    python plantilla/video/grabar_video.py veleta [nieve]      python plantilla/video/grabar_video.py cierre

Requisitos: playwright (chromium) y ffmpeg en el PATH. Usa hasta 4 procesos en paralelo.
Salida: H.264 + pista AAC en silencio, lista para subir como story.
"""
import json, os, subprocess, tempfile, shutil
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

AQUI = Path(__file__).resolve().parent
FONDOS = AQUI / "fondos"  # un .mp4 por fondo; dónde van los números en cada uno está en fondos.json
FPS = 30
MAX_SEGUNDOS = 15         # la story del parte dura lo que su fondo, como mucho esto
T_FOTO = 6.0              # segundo que se usa para la imagen: todos los datos dentro y contados
# Los vídeos van en BT.709 y los JPG en BT.601: sin decirlo, los colores de la marca salen cambiados
FINO = "flags=bicubic+accurate_rnd+full_chroma_int+full_chroma_inp"
A_JPG = f"scale=in_color_matrix=bt709:in_range=tv:out_color_matrix=bt601:out_range=pc:{FINO},format=yuvj420p"
A_VIDEO = f"scale=in_color_matrix=bt601:in_range=pc:out_color_matrix=bt709:out_range=tv:{FINO},format=yuv420p"


def leer_fondos():
    """Fondos de fondos.json que tienen su vídeo en la carpeta fondos/, en orden."""
    lista = json.loads((AQUI / "fondos.json").read_text(encoding="utf-8"))
    return [f for f in lista if (FONDOS / f"{f['nombre']}.mp4").exists()]


def _abrir(p, plantilla, **variables):
    """Abre una plantilla con sus datos y la deja lista para dibujar."""
    nav = p.chromium.launch()
    pg = nav.new_page(viewport={"width": 1080, "height": 1920})
    errores = []
    pg.on("pageerror", lambda e: errores.append(str(e)))
    pg.add_init_script("".join(f"window.{k} = {json.dumps(v, ensure_ascii=False)};" for k, v in variables.items()))
    pg.goto((AQUI / plantilla).as_uri())
    listo = pg.evaluate("window.listo")
    if errores or not listo:
        nav.close()
        raise RuntimeError(f"La plantilla {plantilla} ha fallado: {errores or 'no ha cargado'}")
    return nav, pg


def _abrir_parte(p, datos, nevar, fondo):
    return _abrir(p, "parte_video.html", DATOS=datos, NEVAR=bool(nevar),
                  DISENO={"numeros": fondo.get("numeros", "abajo")})


def _trozo_parte(args):
    datos, nevar, fondo, ks, dir_fondo, dir_frames = args
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        nav, pg = _abrir_parte(p, datos, nevar, fondo)
        for k in ks:
            pg.evaluate("src => window.ponerFondo(src)", (Path(dir_fondo) / f"{k + 1:04d}.jpg").as_uri())
            pg.evaluate(f"window.render({k / FPS})")
            pg.screenshot(path=str(Path(dir_frames) / f"{k:04d}.jpg"), type="jpeg", quality=94)
        nav.close()


def _trozo_cierre(args):
    datos, ks, dir_frames = args
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        nav, pg = _abrir(p, "cierre_video.html", DATOS=datos)
        for k in ks:
            pg.evaluate(f"window.render({k / FPS})")
            pg.screenshot(path=str(Path(dir_frames) / f"{k:04d}.jpg"), type="jpeg", quality=93)
        nav.close()


def _repartir(ks, procesos):
    n = procesos or max(1, min(4, os.cpu_count() or 2))
    return n, [ks[i::n] for i in range(n)]


def _codificar(dir_frames, salida):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(Path(dir_frames) / "%04d.jpg"),
                    # pista de audio en silencio: algunos procesos de vídeo de Instagram fallan sin audio
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-vf", A_VIDEO,
                    # Instagram no admite más de 25 Mbps: con tanta nieve en movimiento hay que ponerle tope
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-maxrate", "14M", "-bufsize", "20M", "-profile:v", "high",
                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(salida)], check=True)


def grabar_parte(datos: dict, nevar: bool, fondo: dict, salida, procesos: int = None):
    salida = Path(salida).resolve(); salida.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="parte_video_"))
    try:
        dir_fondo, dir_frames = tmp / "fondo", tmp / "frames"
        dir_fondo.mkdir(); dir_frames.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(FONDOS / f"{fondo['nombre']}.mp4"), "-t", str(MAX_SEGUNDOS),
                        "-r", str(FPS), "-vf", A_JPG, "-q:v", "2", str(dir_fondo / "%04d.jpg")], check=True)
        n = len(list(dir_fondo.glob("*.jpg")))
        if n < 5 * FPS:
            raise RuntimeError(f"El fondo {fondo['nombre']} dura muy poco ({n / FPS:.1f} s).")
        procesos, partes = _repartir(list(range(n)), procesos)
        with ProcessPoolExecutor(procesos) as ex:
            list(ex.map(_trozo_parte, [(datos, nevar, fondo, pk, str(dir_fondo), str(dir_frames)) for pk in partes]))
        _codificar(dir_frames, salida)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return salida


def foto_parte(datos: dict, nevar: bool, fondo: dict, salida, t: float = T_FOTO):
    """Un fotograma de la story, como imagen (respaldo del vídeo y registro del día)."""
    from playwright.sync_api import sync_playwright
    salida = Path(salida).resolve(); salida.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="parte_foto_") as tmp:
        jpg = Path(tmp) / "fondo.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(FONDOS / f"{fondo['nombre']}.mp4"),
                        "-frames:v", "1", "-vf", A_JPG, "-q:v", "2", str(jpg)], check=True)
        with sync_playwright() as p:
            nav, pg = _abrir_parte(p, datos, nevar, fondo)
            pg.evaluate("src => window.ponerFondo(src)", jpg.as_uri())
            pg.evaluate(f"window.render({t})")
            pg.screenshot(path=str(salida), type="jpeg", quality=92)
            nav.close()
    return salida


def duracion_cierre(motivo: str) -> float:
    """Todo ha entrado hacia 1,5 s; luego hace falta tiempo para leer el motivo con calma.
    15 s como mínimo y medio segundo más por palabra a partir de 14 palabras (máx. 25 s)."""
    palabras = len(motivo.replace("*", "").split())
    return min(25.0, max(15.0, 8.0 + 0.5 * palabras))


def grabar_cierre(datos: dict, salida, procesos: int = None):
    """Story de cierre de la estación. datos = {dia, mes, diaSemana, motivo}."""
    salida = Path(salida).resolve(); salida.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="cierre_video_"))
    try:
        procesos, partes = _repartir(list(range(int(duracion_cierre(datos.get("motivo", "")) * FPS))), procesos)
        with ProcessPoolExecutor(procesos) as ex:
            list(ex.map(_trozo_cierre, [(datos, pk, str(tmp)) for pk in partes]))
        _codificar(tmp, salida)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return salida


EJEMPLO = {
    "temporada": "26/27", "dia": "19", "mes": "DIC", "anio": "26", "diaSemana": "SÁBADO",
    "pistas": "6", "pistasPrevistas": "8", "km": "2,8", "desnivel": "115", "remontes": "8", "remontesDesglose": "2 TC - 3 TS - 3 ALF",
    "zonas": "Borreguiles, Jardín de Nieve",
    "espesor": "20-40", "temperatura": "-7°C a 1°C", "viento": "20-35", "estadoCielo": "Despejado",
    "calidadNieve": "Polvo", "uv": "Bajo", "nieveNueva": "",
}

if __name__ == "__main__":
    import sys
    que, nieve = (sys.argv[1] if len(sys.argv) > 1 else ""), "nieve" in sys.argv[2:]
    fondo = next((f for f in leer_fondos() if f["nombre"] == que), None)
    if que == "cierre":
        print(grabar_cierre({"dia": "19", "mes": "DIC", "diaSemana": "SÁBADO",
                             "motivo": "Por la previsión de mal tiempo, **Sierra Nevada permanece cerrada hoy.**"},
                            AQUI / "prueba_cierre.mp4"))
    elif fondo:
        datos = dict(EJEMPLO, estadoCielo="Nevando", nieveNueva="+10-20 cm desde ayer") if nieve else EJEMPLO
        print(grabar_parte(datos, nieve, fondo, AQUI / "prueba.mp4"))
    else:
        sys.exit(__doc__ + "\nFondos: " + ", ".join(f["nombre"] for f in leer_fondos()))
