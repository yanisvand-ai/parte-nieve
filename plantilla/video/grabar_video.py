"""Genera el MP4 de la story animada (1080x1920, 30 fps, 13 s, sin audio).

Uso desde Python:
    from grabar_video import grabar_video, grabar_cierre
    grabar_video(datos: dict, nevar: bool, salida="salida/parte.mp4")      # parte del día
    grabar_cierre({"dia", "mes", "diaSemana", "motivo"}, salida="salida/cierre.mp4")   # estación cerrada

Requisitos: playwright (chromium) y ffmpeg en el PATH.
Tarda unos 3-4 min con 2 procesos en paralelo (2 núcleos); usa hasta 4 si el equipo los tiene.
Salida: H.264 + pista AAC en silencio, 13 s, lista para subir como story.
"""
import json, os, subprocess, tempfile, shutil
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

AQUI = Path(__file__).resolve().parent
FPS = 30
K0, K1 = 30, 420          # fotogramas 30..419 = segundos 1,0 a 14,0 del timeline -> vídeo de 13 s
FONDO_FRAMES = 399        # fondo.mp4 tiene 399 fotogramas (13,3 s)


def _fondo(k):
    """El fondo va un 6 % más lento desde el segundo 1 para estirar 13,3 s hasta 14 s."""
    t = k / FPS
    tb = t if t <= 1 else 1 + (t - 1) * (12.25 / 13)
    return min(round(tb * FPS) + 1, FONDO_FRAMES)


def _trozo_cierre(args):
    datos, ks, dir_frames = args
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": 1920})
        pg.add_init_script(f"window.DATOS = {json.dumps(datos, ensure_ascii=False)};")
        pg.goto((AQUI / "cierre_video.html").as_uri())
        pg.evaluate("window.listo")
        for k in ks:
            pg.evaluate(f"window.render({k / FPS})")
            pg.screenshot(path=str(Path(dir_frames) / f"{k:04d}.jpg"), type="jpeg", quality=93)
        b.close()


def duracion_cierre(motivo: str) -> float:
    """Todo ha entrado hacia 1,5 s; luego hace falta tiempo para leer el motivo con calma.
    15 s como mínimo y medio segundo más por palabra a partir de 14 palabras (máx. 25 s)."""
    palabras = len(motivo.replace("*", "").split())
    return min(25.0, max(15.0, 8.0 + 0.5 * palabras))


def _codificar(dir_frames, k0, salida):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-start_number", str(k0),
                    "-i", str(Path(dir_frames) / "%04d.jpg"),
                    # pista de audio en silencio: algunos procesos de vídeo de Instagram fallan sin audio
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-profile:v", "high",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(salida)], check=True)


def grabar_cierre(datos: dict, salida, procesos: int = None):
    """Story de cierre de la estación. datos = {dia, mes, diaSemana, motivo}."""
    procesos = procesos or max(1, min(4, os.cpu_count() or 2))
    salida = Path(salida); salida.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="cierre_video_"))
    try:
        n = int(duracion_cierre(datos.get("motivo", "")) * FPS)
        ks = list(range(n))
        partes = [ks[i::procesos] for i in range(procesos)]
        with ProcessPoolExecutor(procesos) as ex:
            list(ex.map(_trozo_cierre, [(datos, pk, str(tmp)) for pk in partes]))
        _codificar(tmp, 0, salida)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return salida


def _trozo(args):
    datos, nevar, ks, dir_fondo, dir_frames = args
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": 1920})
        pg.add_init_script(f"window.DATOS = {json.dumps(datos, ensure_ascii=False)}; window.NEVAR = {str(nevar).lower()};")
        pg.goto((AQUI / "story_video.html").as_uri())
        pg.evaluate("window.listo")
        for k in ks:
            pg.evaluate("src => window.ponerFondo(src)", (Path(dir_fondo).resolve() / f"{_fondo(k):04d}.jpg").as_uri())
            pg.evaluate(f"window.render({k / FPS})")
            pg.screenshot(path=str(Path(dir_frames) / f"{k:04d}.jpg"), type="jpeg", quality=93)
        b.close()


def grabar_video(datos: dict, nevar: bool, salida, procesos: int = None):
    procesos = procesos or max(1, min(4, os.cpu_count() or 2))
    salida = Path(salida); salida.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="parte_video_"))
    try:
        dir_fondo, dir_frames = tmp / "fondo", tmp / "frames"
        dir_fondo.mkdir(); dir_frames.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(AQUI / "fondo.mp4"), "-q:v", "3",
                        str(dir_fondo / "%04d.jpg")], check=True)
        ks = list(range(K0, K1))
        partes = [ks[i::procesos] for i in range(procesos)]
        with ProcessPoolExecutor(procesos) as ex:
            list(ex.map(_trozo, [(datos, nevar, pk, str(dir_fondo), str(dir_frames)) for pk in partes]))
        _codificar(dir_frames, K0, salida)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return salida


if __name__ == "__main__":
    import sys
    ejemplo = {
        "temporada": "26/27", "diaDosCifras": "19", "mes": "DIC", "anio": "26", "diaSemana": "SÁBADO",
        "pistas": "6", "km": "2,8", "desnivel": "115", "remontes": "8", "remontesDesglose": "2 TC - 3 TS - 3 ALF",
        "zonas": "Borreguiles, Jardín de Nieve", "espesor": "20-40", "temperatura": "-7°C a 1°C", "viento": "35",
        "estadoCielo": "Nevando", "calidadNieve": "Polvo", "uv": "Bajo", "nieveNueva": "+10-20 cm desde ayer",
    }
    if len(sys.argv) > 1 and sys.argv[1] == "cierre":
        print(grabar_cierre({"dia": "19", "mes": "DIC", "diaSemana": "SÁBADO",
                             "motivo": "Por la previsión de mal tiempo, **Sierra Nevada permanece cerrada hoy.**"},
                            AQUI / "prueba_cierre.mp4"))
    else:
        nevar = len(sys.argv) > 1 and sys.argv[1] == "nieve"
        print(grabar_video(ejemplo, nevar, AQUI / "prueba.mp4"))
