"""
Parte de nieve automático: Sierra Nevada -> plantilla de la escuela -> Instagram.

Pasos (los lanza el workflow de GitHub Actions, también se pueden probar a mano):

    python automatizar.py comprobar   # ¿hay parte de hoy sin publicar? (rápido, sin navegador)
    python automatizar.py esperar     # repite la comprobación cada minuto hasta que sale el parte
    python automatizar.py generar     # rellena la plantilla y guarda salida/AAAA-MM-DD.jpg
    python automatizar.py publicar URL_PUBLICA_DE_LA_IMAGEN
    python automatizar.py probar      # genera la imagen aunque ya esté publicada (no publica)

Variables de entorno para publicar (secretos de GitHub):
    IG_USER_ID       ID de la cuenta de Instagram Business
    IG_ACCESS_TOKEN  token de usuario del sistema de Meta (no caduca)
"""

import html
import json
import os
import runpy
import sys
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from parte_a_campos import campos

RAIZ = Path(__file__).resolve().parent
URL_PARTE = "https://umb.sierranevada.es/umbraco/api/parte/previsiones?culture=es"
PUBLICADOS = RAIZ / "publicados.txt"
NOTA = RAIZ / "nota.txt"
HISTORIAL = RAIZ / "historial.json"  # espesor de cada día publicado, para calcular la nieve nueva
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MADRID = ZoneInfo("Europe/Madrid")
GRAPH = "https://graph.facebook.com/" + os.environ.get("GRAPH_VERSION", "v23.0")
TAMANOS = {"story": (1080, 1920), "post": (1080, 1350)}


def config():
    return json.loads((RAIZ / "config.json").read_text(encoding="utf-8"))


def ahora():
    return datetime.now(MADRID)


def leer_parte():
    req = Request(URL_PARTE, headers={"User-Agent": "Mozilla/5.0 (parte-escuela)"})
    with urlopen(req, timeout=30) as r:
        return campos(r.read().decode("utf-8"), "hoy")


def ya_publicado(clave):
    return PUBLICADOS.exists() and clave in PUBLICADOS.read_text(encoding="utf-8").splitlines()


def salida_github(**valores):
    """Pasa valores al siguiente paso del workflow."""
    fichero = os.environ.get("GITHUB_OUTPUT")
    for k, v in valores.items():
        print(f"{k}={v}")
        if fichero:
            with open(fichero, "a", encoding="utf-8") as f:
                f.write(f"{k}={v}\n")


def revisar():
    """Mira si hay parte de hoy sin publicar. Devuelve (listo, clave, motivo)."""
    cfg = config()
    hoy = ahora()
    if hoy.strftime("%H:%M") < cfg.get("hora_minima", "00:00"):
        return False, None, "Aún es pronto para el parte."
    d = leer_parte()
    print(f"Parte de Sierra Nevada: {d['fechaParte']} {d['horaParte']} ({d['estadoEstacion']})")
    if d["fechaParte"] != hoy.strftime("%d/%m/%Y"):
        return False, None, "Todavía no está el parte de hoy."
    if not d["hayPistas"] and not cfg.get("publicar_si_cerrada"):
        return False, None, "Estación sin pistas abiertas: hoy no se publica."
    if ya_publicado(d["clave"]):
        return False, None, "El parte de hoy ya está publicado."
    return True, d["clave"], ""


def comprobar():
    listo, clave, motivo = revisar()
    if not listo:
        print(motivo)
        return salida_github(listo="false")
    salida_github(listo="true", clave=clave)


def esperar():
    """Repite la comprobación cada minuto hasta que sale el parte de hoy o llega la hora límite."""
    cfg = config()
    limite = cfg.get("esperar_hasta", "10:30")
    cada = int(cfg.get("esperar_cada_segundos", 60))
    print(f"Esperando al parte de hoy (como mucho hasta las {limite}, hora de España).")
    while True:
        try:
            listo, clave, motivo = revisar()
        except Exception as e:  # la web de Sierra Nevada puede fallar un momento
            listo, clave, motivo = False, None, f"No se pudo leer el parte ({e})."
        if listo:
            print(f"{ahora():%H:%M:%S} Parte de hoy listo.")
            return salida_github(listo="true", clave=clave)
        print(f"{ahora():%H:%M:%S} {motivo}", flush=True)
        if "ya está publicado" in motivo or ahora().strftime("%H:%M") >= limite:
            return salida_github(listo="false")
        time.sleep(cada)


def espesor_cm(texto):
    """'20-40' -> (20, 40). None si no se puede leer."""
    try:
        minimo, maximo = (int(x) for x in str(texto).split("-")[:2])
        return minimo, maximo
    except ValueError:
        return None


def leer_historial():
    return json.loads(HISTORIAL.read_text(encoding="utf-8")) if HISTORIAL.exists() else {}


def fecha_parte(d):
    return datetime.strptime(d["fechaParte"], "%d/%m/%Y").date()


def nieve_nueva(d):
    """Compara el espesor de hoy con el último día guardado. Devuelve p. ej. '+10-20 cm desde ayer' o ''."""
    hoy = fecha_parte(d)
    actual = espesor_cm(d.get("espesor"))
    historial = leer_historial()
    anteriores = sorted(f for f in historial if f < hoy.isoformat())
    if not actual or not anteriores:
        return ""
    anterior = date.fromisoformat(anteriores[-1])
    dias = (hoy - anterior).days
    if dias > 7:  # si hace mucho del último parte, la comparación ya no dice nada
        return ""
    (min_antes, max_antes), (min_hoy, max_hoy) = historial[anteriores[-1]], actual
    sube_min, sube_max = min_hoy - min_antes, max_hoy - max_antes
    alto, bajo = max(sube_min, sube_max), min(sube_min, sube_max)
    if alto < 5:
        return ""
    if bajo == alto:
        cm = f"+{alto} cm"
    elif bajo > 0:
        cm = f"+{bajo}-{alto} cm"
    else:
        cm = f"hasta +{alto} cm"
    return f"{cm} desde ayer" if dias == 1 else f"{cm} desde el {DIAS[anterior.weekday()]}"


def guardar_historial(d):
    espesor = espesor_cm(d.get("espesor"))
    if espesor:
        historial = leer_historial()
        historial[fecha_parte(d).isoformat()] = list(espesor)
        HISTORIAL.write_text(json.dumps(historial, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def nota_del_coach(d):
    """Texto de nota.txt si la escuela lo ha escrito; si no, las observaciones de Sierra Nevada."""
    propia = NOTA.read_text(encoding="utf-8").strip() if NOTA.exists() else ""
    if propia:
        return propia
    obs = [o.lstrip("• ").strip() for o in d["observaciones"].split("\n") if o.strip()]
    return ". ".join(obs) + "." if obs else ""


def temporada(fecha):
    inicio = fecha.year if fecha.month >= 7 else fecha.year - 1
    return f"{inicio % 100:02d}/{(inicio + 1) % 100:02d}"


def rellenar(plantilla, d):
    valores = {k: html.escape(str(v)) for k, v in d.items()}
    valores["diaDosCifras"] = d["dia"].zfill(2)
    valores["temporada"] = temporada(ahora())
    valores["horaParte"] = html.escape(":".join(d["horaParte"].split(":")[:2]))  # 8:30:41 -> 8:30
    valores["nota"] = html.escape(nota_del_coach(d))
    for k, v in valores.items():
        plantilla = plantilla.replace("{{" + k + "}}", v)
    return plantilla


def generar(forzar=False):
    from playwright.sync_api import sync_playwright

    cfg = config()
    d = leer_parte()
    if not forzar and ya_publicado(d["clave"]):
        sys.exit("Ese parte ya está publicado.")
    d["nieveNueva"] = nieve_nueva(d)
    formato = cfg.get("formato", "story")
    ancho, alto = TAMANOS[formato]
    # Genera assets/fondo.png a partir de la plantilla de plantilla/original (sin los huecos de los datos)
    runpy.run_path(str(RAIZ / "plantilla" / "limpiar_fondo.py"), run_name="__main__")
    pagina = rellenar((RAIZ / "plantilla" / f"{formato}.html").read_text(encoding="utf-8"), d)
    html_tmp = RAIZ / "plantilla" / "_render.html"  # junto a assets/ para que carguen logo y fondo
    html_tmp.write_text(pagina, encoding="utf-8")

    (RAIZ / "salida").mkdir(exist_ok=True)
    destino = RAIZ / "salida" / ("prueba.jpg" if forzar else f"{ahora():%Y-%m-%d}.jpg")
    with sync_playwright() as p:
        nav = p.chromium.launch()
        pag = nav.new_page(viewport={"width": ancho, "height": alto})
        pag.goto(html_tmp.as_uri(), wait_until="networkidle")
        pag.wait_for_selector("body[data-listo]", state="attached", timeout=30000)
        pag.screenshot(path=str(destino), type="jpeg", quality=92)
        nav.close()
    html_tmp.unlink()
    (RAIZ / "salida" / "ultimo.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Imagen generada: {destino.relative_to(RAIZ)}")
    salida_github(imagen=str(destino.relative_to(RAIZ)), clave=d["clave"])


def graph(metodo, ruta, **params):
    params["access_token"] = os.environ["IG_ACCESS_TOKEN"]
    datos = urlencode(params).encode()
    url = f"{GRAPH}/{ruta}"
    if metodo == "GET":
        req = Request(f"{url}?{datos.decode()}")
    else:
        req = Request(url, data=datos, method="POST")
    try:
        with urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except Exception as e:
        cuerpo = getattr(e, "read", lambda: b"")().decode(errors="ignore")
        sys.exit(f"Error de la API de Instagram en {ruta}: {e} {cuerpo}")


def esperar_url(url, intentos=20):
    """raw.githubusercontent.com tarda unos segundos en servir un fichero recién subido."""
    for _ in range(intentos):
        try:
            with urlopen(Request(url, method="HEAD"), timeout=20) as r:
                if r.status == 200:
                    return
        except Exception:
            pass
        time.sleep(6)
    sys.exit(f"La imagen no es accesible en {url}")


def publicar(url_imagen):
    cfg = config()
    ig = os.environ["IG_USER_ID"]
    d = json.loads((RAIZ / "salida" / "ultimo.json").read_text(encoding="utf-8"))
    esperar_url(url_imagen)

    params = {"image_url": url_imagen}
    if cfg.get("formato", "story") == "story":
        params["media_type"] = "STORIES"
    else:
        params["caption"] = (
            f"❄️ Parte de nieve · {d['diaSemana'].capitalize()} {d['dia']} {d['mes'].capitalize()}\n"
            f"{d['pistas']} pistas · {d['km']} km · {d['calidadNieve']} · {d['temperatura']}\n"
            f"Fuente: Sierra Nevada\n#SierraNevada #esquí #Granada"
        )
    contenedor = graph("POST", f"{ig}/media", **params)["id"]

    for _ in range(30):  # Instagram procesa la imagen antes de dejar publicarla
        estado = graph("GET", contenedor, fields="status_code").get("status_code")
        if estado == "FINISHED":
            break
        if estado == "ERROR":
            sys.exit("Instagram no pudo procesar la imagen.")
        time.sleep(5)

    publicado = graph("POST", f"{ig}/media_publish", creation_id=contenedor)
    with open(PUBLICADOS, "a", encoding="utf-8") as f:
        f.write(d["clave"] + "\n")
    guardar_historial(d)
    NOTA.write_text("", encoding="utf-8")  # la nota del coach es para un solo día
    print(f"Publicado en Instagram: {publicado.get('id')}")


if __name__ == "__main__":
    accion = sys.argv[1] if len(sys.argv) > 1 else "probar"
    if accion == "comprobar":
        comprobar()
    elif accion == "esperar":
        esperar()
    elif accion == "generar":
        generar()
    elif accion == "probar":
        generar(forzar=True)
    elif accion == "publicar":
        publicar(sys.argv[2])
    else:
        sys.exit(__doc__)
