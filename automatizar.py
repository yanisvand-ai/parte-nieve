"""
Parte de nieve automático: Sierra Nevada -> plantilla de la escuela -> Instagram.

Pasos (los lanza el workflow de GitHub Actions, también se pueden probar a mano):

    python automatizar.py comprobar      # ¿hay parte de hoy sin publicar? (rápido, sin navegador)
    python automatizar.py esperar        # repite la comprobación cada minuto hasta que sale el parte
    python automatizar.py generar        # rellena la plantilla: salida/AAAA-MM-DD.jpg (+ vídeo si "video": true)
    python automatizar.py publicar URL_PUBLICA_DE_LA_IMAGEN
    python automatizar.py vigilar-cierre # tras publicar, mira si la estación cierra (si hay "vigilar_cierre_hasta")
    python automatizar.py probar         # genera la imagen aunque ya esté publicada (no publica)
    python automatizar.py video-prueba   # graba todos los fondos con el parte real en salida/prueba/ (no publica)
    python automatizar.py subida-prueba  # sube esos vídeos a Instagram para ver si los acepta, sin publicarlos

Qué se publica cada día (una sola story por tipo y día, apuntada en publicados.txt):
    - Estación ABIERTA OFICIALMENTE: el parte ("DD/MM/AAAA hoy"), con los datos reales del bloque "Hoy".
      La previsión de primera hora no basta: si la apertura se retrasa, se espera a que abra.
      Vídeo animado si config "video" es true; si no, o si algo del vídeo falla, la imagen de siempre.
      Cada día sale un vídeo de fondo distinto (plantilla/video/fondos.json y elegir_fondo).
    - Estación CERRADA OFICIALMENTE (el bloque "Hoy" marca "Cerrada" o el aviso dice que la estación está
      cerrada), a partir de las 9:10, en plena temporada y con "publicar_cierre": true: la story de CIERRE
      ("DD/MM/AAAA cierre"). Una previsión con 0 pistas no basta: puede estar a medio rellenar.
    - Con "vigilar_cierre_hasta": "HH:MM", si después de publicar el parte el bloque "Hoy" pasa a
      cerrado antes de esa hora, se publica también la story de cierre (una vez).

Variables de entorno para publicar (secretos de GitHub):
    IG_USER_ID       ID de la cuenta de Instagram Business
    IG_ACCESS_TOKEN  token de usuario del sistema de Meta (no caduca)
"""

import html
import json
import os
import re
import runpy
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from parte_a_campos import campos

RAIZ = Path(__file__).resolve().parent
URL_PARTE = "https://umb.sierranevada.es/umbraco/api/parte/previsiones?culture=es"
PUBLICADOS = RAIZ / "publicados.txt"
NOTA = RAIZ / "nota.txt"
HISTORIAL = RAIZ / "historial.json"  # espesor de cada día publicado (nieve nueva), avisos de la estación, fondos usados y días nevando
VIDEO = RAIZ / "plantilla" / "video"  # plantillas animadas y grabar_video.py
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MADRID = ZoneInfo("Europe/Madrid")
GRAPH = "https://graph.facebook.com/" + os.environ.get("GRAPH_VERSION", "v23.0")
TAMANOS = {"story": (1080, 1920), "post": (1080, 1350)}
COTA_BORREGUILES = 2700    # metros: con la cota de nieve por debajo, lo que cae en las pistas es nieve
DIAS_TEMPORADA = 10        # la story de cierre solo sale si ha habido un parte publicado en los últimos 10 días
CONFIRMAR_CIERRE_MIN = 10  # el cierre tiene que seguir ahí 10 min después de verlo antes de publicarlo
# Frases con las que la estación dice que hoy no abre. Que esté cerrado un remonte o una pista no cuenta.
AVISO_CERRADA = re.compile(
    r"estaci[oó]n (?:de esqu[ií] |de sierra nevada )?(?:(?:permanece|permanecer[aá]|est[aá]|estar[aá]|sigue|seguir[aá]"
    r"|queda|quedar[aá]) cerrada|cerrada|no abre|no abrir[aá])|remontes y pistas cerrados", re.I)
CONFIRMAR_COMPLETO_MIN = 1 # con el parte casi completo (80 % de las pistas previstas o más), 1 min sin cambios y se publica
CONFIRMAR_APERTURA_MIN = 3 # con menos, el número de pistas tiene que llevar 3 min sin cambiar (el parte se sube por partes)...
TOPE_APERTURA_MIN = 12     # ...y ser al menos la mitad de las previstas; a los 12 min de ver la apertura se publica lo que haya
                           # (23/12/2026: 1 pista a las 9:02, 4 a las 9:08, con 8 previstas)
RAMA_VIDEO = "video-del-dia"  # rama del repositorio de la que Instagram se descarga el vídeo de la story
MARGEN_TRABAJO_MIN = 25    # al vigilar, se para 25 min antes de que GitHub corte el trabajo (grabar y publicar)
T_FOTO_CIERRE = 6.2        # segundo de la story de cierre que se usa como imagen: todo dentro y el viento entero


class ErrorInstagram(Exception):
    pass


def config():
    return json.loads((RAIZ / "config.json").read_text(encoding="utf-8"))


def ahora():
    return datetime.now(MADRID)


def leer_json():
    req = Request(URL_PARTE, headers={"User-Agent": "Mozilla/5.0 (parte-escuela)"})
    with urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def leer_parte():
    return campos(leer_json(), "hoy")


def ya_publicado(clave):
    return PUBLICADOS.exists() and clave in PUBLICADOS.read_text(encoding="utf-8").splitlines()


def clave_cierre(d):
    return f"{d['fechaParte']} cierre"


def aviso_del_dia(d):
    """Aviso de la estación del bloque del que salen los datos de hoy.
    Por la mañana el parte del día está en "Previsión" y "Hoy" todavía es el de ayer: con avisoHoy
    la caja contaría la causa de ayer. Cuando los datos salen de "Hoy" (por la tarde, o al vigilar), es avisoHoy."""
    return d.get("avisoHoy", "") if d.get("bloque", "Hoy") == "Hoy" else d.get("avisoPrevision", "")


def en_temporada(d):
    """Hay temporada si se ha publicado algún parte en los últimos DIAS_TEMPORADA días (así no sale el cierre
    antes de la apertura ni semanas después del último día) y el aviso no habla de la temporada (fin, próxima...)."""
    if "temporada" in aviso_del_dia(d).lower():
        return False
    hoy = fecha_parte(d)
    lineas = PUBLICADOS.read_text(encoding="utf-8").splitlines() if PUBLICADOS.exists() else []
    for linea in lineas:
        try:
            fecha, tipo = linea.split()
            dia = datetime.strptime(fecha, "%d/%m/%Y").date()
        except ValueError:
            continue
        if tipo == "hoy" and 0 < (hoy - dia).days <= DIAS_TEMPORADA:
            return True
    return False


_apertura_vista = {}  # fecha -> cuándo se vio por primera vez la estación abierta


def tope_apertura(fecha):
    """Hora a la que se publica el parte aunque siga cambiando: 12 min desde que se ve la apertura,
    contados como pronto desde la hora de apertura de pistas."""
    return max(_apertura_vista.setdefault(fecha, ahora()), hora_apertura()) + timedelta(minutes=TOPE_APERTURA_MIN)


def hora_apertura():
    """Las 9:00 de hoy (config "hora_apertura"). Antes, el parte puede salir "Abierta" solo con los primeros
    remontes: el 24/12/2026 daba 2 pistas a las 8:30, 8 a las 8:56 y 10 a las 9:00."""
    hora = datetime.strptime(config().get("hora_apertura", "09:00"), "%H:%M").time()
    return datetime.combine(ahora().date(), hora, MADRID)


def pistas_previstas_hoy(texto, fecha):
    """Pistas que la previsión del día da como abiertas (None si la previsión no es de hoy)."""
    try:
        for parte in json.loads(texto).get("Partes", []):
            if parte.get("Name", "").startswith("Previsi"):
                pn = parte["Parte"]["partenieve"]
                general = pn.get("general", {})
                # Por la tarde el bloque ya habla de mañana pero conserva la fecha de hoy: "...para el dia 20 de diciembre"
                dia = re.search(r"para el d[ií]a (\d+)", general.get("textoprevisionapertura") or "", re.I)
                if dia and int(dia.group(1)) != int(fecha[:2]):
                    return None
                if (general.get("fecha") or "").strip() == fecha:
                    return int(re.sub(r"\D", "", str(pn["pistas"].get("@totalpistasabiertas", ""))) or 0)
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def dice_cerrada(aviso):
    """El aviso dice que la estación no abre hoy (y no que abre más tarde)."""
    return bool(AVISO_CERRADA.search(aviso)) and not re.search(r"retras|cerrad[ao]s? hasta las", aviso, re.I)


def estado_hoy(texto, cfg, esperar_completo=True):
    """Qué toca publicar ahora con el JSON de Sierra Nevada. Devuelve (tipo, d, mensaje), con tipo
    "parte", "cierre" o None (seguir esperando o no publicar nada).

    El parte solo sale cuando la estación ha ABIERTO OFICIALMENTE: el bloque "Hoy" ya es de hoy y tiene
    pistas abiertas ("Hoy" no se actualiza hasta que abre). La previsión de las 8:05 no basta, porque la
    apertura se puede retrasar o suspender (20/12/2026: retraso a las 10:30 por hielo en los remontes)."""
    fecha = ahora().strftime("%d/%m/%Y")
    real = campos(texto, "bloque_hoy")  # lo que pasa de verdad en la estación
    prev = campos(texto, "hoy")         # por la mañana, mientras "Hoy" es el de ayer, la previsión del día
    real_hoy = real["fechaParte"] == fecha
    prev_hoy = prev["fechaParte"] == fecha and prev["bloque"] == "Previsión"
    real["clave"] = prev["clave"] = f"{fecha} hoy"
    if real_hoy and real["hayPistas"]:
        # Al abrir, Sierra Nevada sube el parte por partes: con menos de la mitad de lo previsto se espera un poco
        previstas = pistas_previstas_hoy(texto, fecha)
        abiertas = int(real["pistas"] or 0)
        real["pistasPrevistas"] = str(previstas) if previstas and previstas > abiertas else ""
        real["casiCompleto"] = bool(previstas and abiertas >= previstas * 0.8)
        tope = tope_apertura(fecha)
        apertura = hora_apertura()
        if esperar_completo and ahora() < apertura:
            return None, None, (f"Primeras pistas abiertas ({real['horaParte']}): {abiertas} de {previstas} previstas. "
                                f"No se publica antes de las {apertura:%H:%M}.")
        completo = bool(previstas) and abiertas >= previstas
        if esperar_completo and not completo and real["horaParte"].zfill(8) < f"{apertura:%H:%M:%S}" and ahora() < tope:
            return None, None, (f"El parte aún es de las {real['horaParte']} ({abiertas} pistas). Se espera al de las "
                                f"{apertura:%H:%M} (como mucho hasta las {tope:%H:%M}).")
        if esperar_completo and previstas and abiertas * 2 < previstas and ahora() < tope:
            return None, None, (f"Estación abriendo ({real['horaParte']}): {abiertas} de {previstas} pistas previstas. "
                                f"Se espera a que se complete el parte (como mucho hasta las {tope:%H:%M}).")
        return "parte", real, f"Estación abierta oficialmente ({real['horaParte']}): {abiertas} pistas (previstas: {previstas})."
    if not real_hoy and not prev_hoy:
        return None, None, "Todavía no está el parte de hoy."
    if real_hoy:
        # "Hoy" ya es de hoy pero sin pistas: solo es cierre si lo dice la estación
        aviso, d = real["avisoHoy"], real
        cerrada = dice_cerrada(aviso)
        if not cerrada and re.search(r"retras|apertura|abrir|hasta las", aviso, re.I):
            return None, None, f"Estación aún sin abrir. Aviso: {aviso}"
        # El estado oficial manda: el 22/12 marcaba "Cerrada" con un remonte suelto aún a True
        cerrada = cerrada or real["estadoEstacion"].lower() == "cerrada"
    else:
        aviso, d = prev["avisoPrevision"], prev
        if re.search(r"retras", aviso, re.I):
            return None, None, f"Apertura retrasada, se espera a que abra. Aviso: {aviso}"
        # 0 pistas en la previsión no quiere decir cerrada: el 26/12/2026 salió así a las 8:06, a medio rellenar
        # ("Previsión de apertura para el dia 26..."), se publicó un cierre falso y la estación abrió con 15 pistas
        cerrada = not prev["hayPistas"] and dice_cerrada(aviso)
    if not cerrada and not d["hayPistas"]:
        return None, None, ("El parte sale con 0 pistas, pero la estación no dice que esté cerrada. "
                            f"Se espera. Aviso: {aviso}")
    if not cerrada:
        return None, None, (f"Previsión de hoy: {prev['pistas']} pistas. "
                            "Se espera a que la estación abra oficialmente para publicar.")
    if cfg.get("publicar_si_cerrada"):
        return "parte", d, "Estación cerrada, pero publicar_si_cerrada está activado."
    if cfg.get("publicar_cierre", True) and en_temporada(d):
        return "cierre", dict(d, clave=f"{fecha} cierre"), "Estación cerrada hoy."
    return None, None, "Estación sin pistas abiertas: hoy no se publica."


def salida_github(**valores):
    """Pasa valores al siguiente paso del workflow."""
    fichero = os.environ.get("GITHUB_OUTPUT")
    for k, v in valores.items():
        print(f"{k}={v}")
        if fichero:
            with open(fichero, "a", encoding="utf-8") as f:
                f.write(f"{k}={v}\n")


_visto = {}  # (tipo, clave) -> cuándo se vio por primera vez la apertura o el cierre


def revisar():
    """Mira si toca publicar algo. Devuelve (listo, clave, motivo)."""
    cfg = config()
    hoy = ahora()
    if hoy.strftime("%H:%M") < cfg.get("hora_minima", "00:00"):
        return False, None, "Aún es pronto para el parte."
    fecha = hoy.strftime("%d/%m/%Y")
    if ya_publicado(f"{fecha} hoy"):
        return False, None, "El parte de hoy ya está publicado."
    if ya_publicado(f"{fecha} cierre"):
        return False, None, "El cierre de hoy ya está publicado."
    tipo, d, motivo = estado_hoy(leer_json(), cfg)
    if tipo is None:
        _visto.clear()
        return False, None, motivo
    if tipo == "cierre" and ahora() < hora_apertura():
        _visto.clear()  # los 10 minutos de confirmación cuentan desde la hora de apertura
        return False, None, f"{motivo} No se publica el cierre antes de confirmarlo a partir de las {hora_apertura():%H:%M}."
    # Se vuelve a mirar unos minutos después antes de publicar: el parte se sube por partes
    clave = (tipo, d["clave"], d["pistas"])  # si cambia el número de pistas, se vuelve a contar
    for k in [k for k in _visto if k != clave]:
        del _visto[k]
    visto = _visto.setdefault(clave, ahora())
    minutos = CONFIRMAR_CIERRE_MIN if tipo == "cierre" else CONFIRMAR_APERTURA_MIN
    if tipo == "parte" and d.get("casiCompleto"):
        minutos = CONFIRMAR_COMPLETO_MIN
    confirmar = visto + timedelta(minutes=minutos)
    if tipo == "parte" and d["hayPistas"]:
        confirmar = min(confirmar, tope_apertura(fecha))
    if ahora() < confirmar:
        return False, None, f"{motivo} Se confirma a las {confirmar:%H:%M:%S} antes de publicar."
    print(f"{motivo} Confirmado desde las {visto:%H:%M}.")
    return True, d["clave"], ""


def comprobar():
    """Dice qué ve ahora en el parte de Sierra Nevada y qué haría el robot. No publica nada."""
    try:
        texto = leer_json()
        print(f"Sierra Nevada ahora: {estado_hoy(texto, config())[2]}")
        r = campos(texto, "bloque_hoy")
        for k in ("horaParte", "pistas", "km", "desnivel", "remontes", "remontesDesglose", "zonas", "espesor",
                  "temperatura", "viento", "estadoCielo", "calidadNieve", "uv"):
            print(f"Dato {k}: {r[k]}")
    except Exception as e:
        print(f"No se pudo leer el parte ({e}).")
    listo, clave, motivo = revisar()
    if not listo:
        print(f"Robot: {motivo}")
        return salida_github(listo="false")
    salida_github(listo="true", clave=clave)


def esperar():
    """Repite la comprobación cada minuto hasta que sale el parte de hoy o llega la hora límite."""
    cfg = config()
    hora = datetime.strptime(cfg.get("esperar_hasta", "12:00"), "%H:%M").time()
    hasta = datetime.combine(ahora().date(), hora, MADRID)
    fin = fin_trabajo()
    if fin and fin < hasta:
        hasta = fin  # GitHub corta el trabajo antes: el siguiente arranque del día sigue esperando
    cada = int(cfg.get("esperar_cada_segundos", 60))
    print(f"Esperando a que la estación abra oficialmente (como mucho hasta las {hasta:%H:%M}, hora de España).")
    while True:
        try:
            listo, clave, motivo = revisar()
        except Exception as e:  # la web de Sierra Nevada puede fallar un momento
            listo, clave, motivo = False, None, f"No se pudo leer el parte ({e})."
        if listo:
            print(f"{ahora():%H:%M:%S} Parte de hoy listo.")
            return salida_github(listo="true", clave=clave)
        print(f"{ahora():%H:%M:%S} {motivo}", flush=True)
        if "ya está publicado" in motivo:
            return salida_github(listo="false")
        if ahora() >= hasta:
            print(f"Hora límite ({hasta:%H:%M}): la estación no ha abierto oficialmente, no se publica nada.")
            return salida_github(listo="false")
        time.sleep(pausa(cada))


def pausa(cada):
    """Segundos hasta la siguiente lectura: en la apertura se mira cada 15 s para publicar cuanto antes."""
    apertura = hora_apertura()
    abriendo = apertura - timedelta(minutes=1) <= ahora() <= apertura + timedelta(minutes=20)
    return min(cada, 15) if abriendo or _visto or _apertura_vista else cada


def espesor_cm(texto):
    """'20-40' -> (20, 40). None si no se puede leer."""
    try:
        minimo, maximo = (int(x) for x in str(texto).split("-")[:2])
        return minimo, maximo
    except ValueError:
        return None


def leer_todo_historial():
    return json.loads(HISTORIAL.read_text(encoding="utf-8")) if HISTORIAL.exists() else {}


def leer_historial():
    """Espesor de cada día publicado: {"AAAA-MM-DD": [min, max]} (sin las secciones "avisos", "fondos" y "nevando")."""
    return {k: v for k, v in leer_todo_historial().items() if k[:1].isdigit()}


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
    historial = leer_todo_historial()
    espesor = espesor_cm(d.get("espesor"))
    if espesor:
        historial[fecha_parte(d).isoformat()] = list(espesor)
    # Aviso del bloque "Hoy" con la fecha de ese bloque. Por la mañana todavía es el de ayer, así que
    # queda guardado el último aviso de cada día (sirve para afinar las palabras de motivo_cierre.py).
    try:
        dia_aviso = datetime.strptime(d.get("fechaHoy", ""), "%d/%m/%Y").date().isoformat()
        historial.setdefault("avisos", {})[dia_aviso] = d.get("avisoHoy", "")
    except ValueError:
        pass
    if nevando(d):  # mañana la story avisa de nieve nueva aunque el espesor oficial no cambie (ver aviso_nieve)
        historial.setdefault("nevando", {})[fecha_parte(d).isoformat()] = d["estadoCielo"]
    if d.get("fondo"):  # para que mañana toque otro (ver elegir_fondo)
        historial.setdefault("fondos", {})[fecha_parte(d).isoformat()] = d["fondo"]
    HISTORIAL.write_text(json.dumps(historial, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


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
    # "Previsión: 8" bajo las pistas abiertas: solo si quedan pistas previstas por abrir
    prev = d.get("pistasPrevistas") or ""
    valores["pistasPrevistasTexto"] = f'Previsión: <b style="font-weight:700; color:#f2dea2">{html.escape(prev)}</b>' if prev else ""
    valores["nota"] = html.escape(nota_del_coach(d))
    for k, v in valores.items():
        plantilla = plantilla.replace("{{" + k + "}}", v)
    return plantilla


def datos_plantilla(d):
    """Campos para la plantilla animada (sin escapar: la plantilla los pone ella)."""
    datos = dict(d)
    datos["diaDosCifras"] = d["dia"].zfill(2)
    datos["temporada"] = temporada(ahora())
    datos["pistasPrevistas"] = d.get("pistasPrevistas") or ""
    datos["avisoNieve"] = aviso_nieve(d)
    return datos


def nevando(d):
    """El parte dice que está nevando (misma regla que el icono del cielo de la plantilla animada)."""
    return bool(re.search(r"niev|nev", d.get("estadoCielo") or "", re.I))


def preve_nieve(texto):
    """La previsión oficial de hoy espera nieve en la estación. El texto es el de la AEMET ("Precipitaciones: Débiles por
    la tarde. Cota de nieve en torno a 1800 metros."). No cuenta si solo dice que no se descarta, ni si la cota de nieve
    queda por encima de Borreguiles (en las pistas llovería)."""
    t = re.sub(r"sierra nevada", "", " ".join((texto or "").split()), flags=re.I)
    m = re.search(r"precipitaci[oó]n(?:es)?\s*:\s*(.*?)(?=\s*(?:tormentas?|temperaturas?|viento|estado del cielo)\s*:|$)", t, re.I)
    cae = nieve = False
    for f in re.split(r"(?<=[.;])\s+", m.group(1) if m else t):
        if not re.match(r"(?:la )?cota de (?:la )?nieve", f, re.I) and (m or re.search(r"nevad|nevar|nevisc|precipitaci.*nieve", f, re.I)):
            no = re.search(r"no se esperan?|no se prev|no habr|sin precipitaciones|ausencia|improbable|poco probable", f, re.I)
            quiza = re.search(r"no se descarta|posible|podr[ií]an?", f, re.I) and not re.search(r"\bprobables?\b", f, re.I)
            cae = cae or bool(f.strip() and not no and not quiza)
        if re.search(r"nieve|nevad|nevar|nevisc", f, re.I):
            cotas = [int(x.replace(".", "")) for x in re.findall(r"\d\.\d{3}|\d{3,4}", f)]
            nieve = nieve or not cotas or min(cotas) <= COTA_BORREGUILES
    return cae and nieve


def nieva(d):
    """Si la story lleva la animación de nieve: está nevando o la previsión oficial de hoy espera nieve."""
    return nevando(d) or preve_nieve(d.get("textoPrevision"))


def aviso_nieve(d):
    """Etiqueta de nieve nueva de la story, haga el tiempo que haga: con los cm si el espesor ha subido desde el último
    parte; sin cifra si está nevando o nevó ayer. Vacía si no toca."""
    cm = re.sub(r"\s+desde\b.*$", "", d.get("nieveNueva") or "").strip()  # "+10-20 cm desde ayer" -> "+10-20 cm"
    if cm:
        return f"{cm} de nieve nueva en Sierra Nevada"
    ayer = (fecha_parte(d) - timedelta(days=1)).isoformat()
    return "Nieve nueva en Sierra Nevada" if nevando(d) or ayer in leer_todo_historial().get("nevando", {}) else ""


def elegir_fondo(d, descartados=()):
    """Vídeo de fondo del día: van en orden (fondos.json). Sale el que lleva más tiempo sin salir, los nuevos primero, y
    nunca el de la última story. Los usados están en historial.json ("fondos"). Devuelve None si no hay ninguno."""
    grabar_video, _ = modulos_video()
    fondos = [f for f in grabar_video.leer_fondos() if f["nombre"] not in descartados]
    hoy = fecha_parte(d).isoformat()
    usados = {dia: f for dia, f in sorted(leer_todo_historial().get("fondos", {}).items()) if dia < hoy}
    ultima_vez = {f: dia for dia, f in usados.items()}
    ultimo = list(usados.values())[-1] if usados else None
    candidatos = [f for f in fondos if f["nombre"] != ultimo] or fondos
    return min(candidatos, key=lambda f: ultima_vez.get(f["nombre"], ""), default=None)


def modulos_video():
    if str(VIDEO) not in sys.path:
        sys.path.insert(0, str(VIDEO))
    import grabar_video
    import motivo_cierre
    return grabar_video, motivo_cierre


def datos_cierre(d):
    """Datos de la story de cierre. El motivo lo elige motivo_cierre.py: nota.txt, el aviso oficial si
    explica la causa o un texto neutro (nunca se inventa la causa)."""
    _, motivo_cierre = modulos_video()
    nota = NOTA.read_text(encoding="utf-8").strip() if NOTA.exists() else ""
    motivo = motivo_cierre.elegir_motivo(aviso_del_dia(d), nota)
    return {"dia": d["dia"], "mes": d["mes"], "diaSemana": d["diaSemana"], "motivo": motivo}


def foto_parte(d, destino, formato):
    """Imagen del parte: un fotograma de la story animada con el fondo que toca hoy. De paso comprueba que ese
    fondo funciona: si falla, prueba con otro, y si tampoco, usa la plantilla clásica.
    Devuelve el fondo usado, o None si ha salido la clásica."""
    descartados = []
    while formato == "story" and len(descartados) < 2:
        try:
            grabar_video, _ = modulos_video()
            fondo = elegir_fondo(d, descartados)
        except Exception as e:
            print(f"No se pudo elegir el fondo ({e!r}).")
            break
        if not fondo:
            break
        try:
            grabar_video.foto_parte(datos_plantilla(d), nieva(d), fondo, destino)
            print(f"Fondo de hoy: {fondo['nombre']}")
            return fondo
        except Exception as e:
            print(f"El fondo {fondo['nombre']} ha fallado ({repr(e)[:160]}...): se prueba con otro.")
            descartados.append(fondo["nombre"])
    print("Sin fondo que funcione: se usa la plantilla clásica.")
    from playwright.sync_api import sync_playwright

    ancho, alto = TAMANOS[formato]
    # Genera assets/fondo.png a partir de la plantilla de plantilla/original (sin los huecos de los datos)
    runpy.run_path(str(RAIZ / "plantilla" / "limpiar_fondo.py"), run_name="__main__")
    pagina = rellenar((RAIZ / "plantilla" / f"{formato}.html").read_text(encoding="utf-8"), d)
    html_tmp = RAIZ / "plantilla" / "_render.html"  # junto a assets/ para que carguen logo y fondo
    html_tmp.write_text(pagina, encoding="utf-8")
    with sync_playwright() as p:
        nav = p.chromium.launch()
        pag = nav.new_page(viewport={"width": ancho, "height": alto})
        pag.goto(html_tmp.as_uri(), wait_until="networkidle")
        pag.wait_for_selector("body[data-listo]", state="attached", timeout=30000)
        pag.screenshot(path=str(destino), type="jpeg", quality=92)
        nav.close()
    html_tmp.unlink()
    return None


def foto_cierre(datos, destino):
    """Fotograma final de la story de cierre, como imagen (respaldo del vídeo o si "video" es false)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        nav = p.chromium.launch()
        pag = nav.new_page(viewport={"width": 1080, "height": 1920})
        pag.add_init_script(f"window.DATOS = {json.dumps(datos, ensure_ascii=False)};")
        pag.goto((VIDEO / "cierre_video.html").as_uri())
        pag.evaluate("window.listo")
        pag.evaluate(f"window.render({T_FOTO_CIERRE})")
        pag.screenshot(path=str(destino), type="jpeg", quality=92)
        nav.close()


def preparar(d, tipo, cfg, destino):
    """Genera la imagen (siempre, sirve de respaldo y de registro) y el vídeo si "video" es true.
    Guarda salida/ultimo.json con lo que hay que publicar y lo devuelve."""
    d = dict(d, tipo=tipo, video="", fondo="")
    formato = cfg.get("formato", "story")
    destino.parent.mkdir(exist_ok=True)
    if tipo == "cierre":
        d["clave"] = clave_cierre(d)
        dc = datos_cierre(d)
        d["motivo"] = dc["motivo"]
        print(f"Aviso de la estación: {aviso_del_dia(d)!r}\nMotivo del cierre: {dc['motivo']!r}")
        foto_cierre(dc, destino)
    else:
        d["nieveNueva"] = nieve_nueva(d)
        fondo = foto_parte(d, destino, formato)
        d["fondo"] = fondo["nombre"] if fondo else ""
    print(f"Imagen generada: {destino.relative_to(RAIZ)}")
    if cfg.get("video") and formato == "story":
        mp4 = RAIZ / "salida" / f"{tipo}.mp4"  # no se sube al repositorio (.gitignore)
        try:
            grabar_video, _ = modulos_video()
            t0 = time.time()
            if tipo == "cierre":
                grabar_video.grabar_cierre(dc, mp4)
            else:
                if not fondo:
                    raise RuntimeError("no hay ningún fondo que funcione")
                grabar_video.grabar_parte(datos_plantilla(d), nieva(d), fondo, mp4)
            d["video"] = str(mp4.relative_to(RAIZ))
            print(f"Vídeo generado: {d['video']} ({time.time() - t0:.0f} s, {mp4.stat().st_size / 1e6:.1f} MB)")
        except Exception as e:  # sin vídeo se publica la imagen
            print(f"No se pudo grabar el vídeo ({e!r}): se publicará la imagen.")
    (RAIZ / "salida" / "ultimo.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    return d


def generar(forzar=False):
    cfg = config()
    texto = leer_json()
    if forzar:
        tipo, d = "parte", campos(texto, "hoy")
    else:
        fecha = ahora().strftime("%d/%m/%Y")
        if ya_publicado(f"{fecha} hoy") or ya_publicado(f"{fecha} cierre"):
            sys.exit("La story de hoy ya está publicada.")
        tipo, d, motivo = estado_hoy(texto, cfg, esperar_completo=False)
        if tipo is None:
            sys.exit(motivo)
    nombre = "prueba" if forzar else f"{ahora():%Y-%m-%d}" + ("-cierre" if tipo == "cierre" else "")
    d = preparar(d, tipo, cfg, RAIZ / "salida" / f"{nombre}.jpg")
    salida_github(imagen=f"salida/{nombre}.jpg", clave=d["clave"])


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
        raise ErrorInstagram(f"Error de la API de Instagram en {ruta}: {e} {cuerpo}")


def esperar_url(url, que="La imagen", intentos=20):
    """raw.githubusercontent.com tarda unos segundos en servir un fichero recién subido."""
    for _ in range(intentos):
        try:
            with urlopen(Request(url, method="HEAD"), timeout=20) as r:
                if r.status == 200:
                    return
        except Exception:
            pass
        time.sleep(6)
    raise ErrorInstagram(f"{que} no es accesible en {url}")


def esperar_contenedor(contenedor, que, intentos, cada=5):
    """Instagram procesa la imagen o el vídeo antes de dejar publicarlo."""
    for _ in range(intentos):
        r = graph("GET", contenedor, fields="status_code,status")
        estado = r.get("status_code")
        if estado == "FINISHED":
            return
        if estado in ("ERROR", "EXPIRED"):
            raise ErrorInstagram(f"Instagram no pudo procesar {que} ({estado}). {r.get('status', '')}")
        time.sleep(cada)
    raise ErrorInstagram(f"Instagram no terminó de procesar {que} a tiempo.")


def publicar_imagen(ig, url_imagen, cfg, d):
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
    esperar_contenedor(contenedor, "la imagen", 30)
    return graph("POST", f"{ig}/media_publish", creation_id=contenedor).get("id")


def alojar_video(ruta):
    """Deja el vídeo en una dirección pública para que Instagram se lo descargue, y la devuelve. Va a una rama aparte
    del repositorio (RAMA_VIDEO) que se sustituye entera cada vez: así el repositorio no engorda."""
    def git(*args, **mas):
        return subprocess.run(["git", *args], cwd=RAIZ, check=True, capture_output=True, text=True, **mas).stdout.strip()
    ruta = Path(ruta)
    try:
        arbol = git("mktree", input=f"100644 blob {git('hash-object', '-w', str(ruta))}\t{ruta.name}\n")
        commit = git("-c", "user.name=parte-bot", "-c", "user.email=parte-bot@users.noreply.github.com",
                     "commit-tree", arbol, "-m", "Vídeo de la última story (esta rama se sustituye cada día)")
        git("push", "--force", "origin", f"{commit}:refs/heads/{RAMA_VIDEO}")
    except subprocess.CalledProcessError as e:
        raise ErrorInstagram(f"No se ha podido dejar el vídeo en GitHub: {(e.stderr or '').strip()[-300:]}")
    url = f"https://raw.githubusercontent.com/{os.environ.get('GITHUB_REPOSITORY', 'yanisvand-ai/parte-nieve')}/{commit}/{ruta.name}"
    esperar_url(url, "El vídeo")
    return url


def video_por_descarga(ig, ruta):
    """Instagram se descarga el vídeo de GitHub y lo procesa a su ritmo. Devuelve el id del contenedor."""
    contenedor = graph("POST", f"{ig}/media", media_type="STORIES", video_url=alojar_video(ruta))["id"]
    esperar_contenedor(contenedor, "el vídeo", 60)  # hasta 5 min; el 30/12/2026, con Meta lento, tardaba entre 21 y 130 s
    return contenedor


def video_por_subida(ig, ruta):
    """Sube el MP4 directamente a Meta (resumable upload). Devuelve el id del contenedor.
    Meta procesa el vídeo antes de contestar y, si tarda más de 32 s, corta con un error (400 ProcessingFailedError)
    aunque el vídeo esté bien. Por eso, si da error, aún se mira un momento si Instagram lo termina."""
    r = graph("POST", f"{ig}/media", media_type="STORIES", upload_type="resumable")
    contenedor, uri = r["id"], r.get("uri", "")
    if not uri.startswith("http"):
        uri = f"https://rupload.facebook.com/ig-api-upload/{GRAPH.rsplit('/', 1)[1]}/{contenedor}"
    datos, t0, espera = Path(ruta).read_bytes(), time.time(), 36  # hasta 3 min
    req = Request(uri, data=datos, method="POST", headers={
        "Authorization": f"OAuth {os.environ['IG_ACCESS_TOKEN']}",
        "offset": "0",
        "file_size": str(len(datos)),
    })
    try:
        with urlopen(req, timeout=300) as resp:
            resp.read()
    except Exception as e:
        cuerpo = getattr(e, "read", lambda: b"")().decode(errors="ignore")
        print(f"Error al subir el vídeo, a los {time.time() - t0:.0f} s: {e} {cuerpo}")
        espera = 6  # hasta 30 s
    esperar_contenedor(contenedor, "el vídeo", espera)
    return contenedor


def acortar_video(ruta, segundos=12):
    """Los primeros segundos del vídeo, sin recodificarlo. A los 7 s ya han salido todos los datos."""
    corto = Path(ruta).with_name(f"{Path(ruta).stem}-corto.mp4")
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(ruta), "-t", str(segundos), "-c", "copy",
                        "-movflags", "+faststart", str(corto)], check=True)
        return corto
    except Exception as e:
        print(f"No se ha podido acortar el vídeo ({e}): se sube entero.")
        return ruta


def preparar_video(ig, ruta, minutos=10):
    """Deja el vídeo procesado en Instagram, sin publicarlo todavía. Devuelve el id del contenedor.

    Primero, que Instagram se lo descargue de GitHub. Si no va, se le sube directamente, que es como se hacía hasta el
    30/12/2026: ese día Meta tardaba demasiado, cortó la subida y salió la imagen. Son cuatro intentos alternando las dos
    formas, el último con el vídeo más corto. Pasados unos minutos se deja: más vale la imagen a su hora que el vídeo tarde."""
    inicio = time.time()
    intentos = [("descarga", video_por_descarga, False), ("subida", video_por_subida, False),
                ("descarga", video_por_descarga, False), ("subida, más corto", video_por_subida, True)]
    for n, (forma, preparar_con, corto) in enumerate(intentos, 1):
        t0 = time.time()
        try:
            contenedor = preparar_con(ig, acortar_video(ruta) if corto else ruta)
            print(f"Vídeo listo en Instagram en {time.time() - t0:.0f} s (intento {n}, {forma}; {Path(ruta).stat().st_size / 1e6:.1f} MB)")
            return contenedor
        except ErrorInstagram as e:
            print(f"Intento {n} de {len(intentos)} con el vídeo ({forma}), {time.time() - t0:.0f} s: {e}")
            if n == len(intentos) or time.time() - inicio > minutos * 60:
                raise
            time.sleep(5)


def publicar_video(ig, ruta):
    """Publica el vídeo. Devuelve el id publicado, o None si no se publicó (y se puede publicar la imagen).
    Si no se puede saber si se publicó, lo da por publicado y para: nunca dos stories."""
    contenedor, publicando = None, False
    try:
        contenedor = preparar_video(ig, ruta)
        publicando = True
        return graph("POST", f"{ig}/media_publish", creation_id=contenedor).get("id") or contenedor
    except Exception as e:
        print(f"El vídeo no se ha podido publicar: {e}")
        if not publicando:
            return None
    # media_publish ha fallado: hay que saber si la story ha salido igualmente
    try:
        estado = graph("GET", contenedor, fields="status_code").get("status_code")
    except Exception as e:
        estado = f"desconocido ({e})"
    print(f"Estado del vídeo tras el fallo: {estado}")
    if estado == "PUBLISHED":
        return contenedor
    if estado in ("FINISHED", "ERROR", "EXPIRED"):
        return None
    raise ErrorInstagram("No se sabe si el vídeo se ha publicado: no se publica la imagen para no repetir. Revisa Instagram.")


def apuntar(d):
    with open(PUBLICADOS, "a", encoding="utf-8") as f:
        f.write(d["clave"] + "\n")
    guardar_historial(d)
    NOTA.write_text("", encoding="utf-8")  # la nota del coach es para un solo día


def publicar(url_imagen):
    cfg = config()
    ig = os.environ["IG_USER_ID"]
    d = json.loads((RAIZ / "salida" / "ultimo.json").read_text(encoding="utf-8"))
    if ya_publicado(d["clave"]):
        sys.exit(f"{d['clave']} ya está publicado.")
    publicado = None
    video = RAIZ / d["video"] if d.get("video") else None
    try:
        if video and video.exists():
            publicado = publicar_video(ig, video)
            if publicado:
                print(f"Vídeo publicado en Instagram: {publicado}")
            else:
                print("Se publica la imagen en su lugar.")
        if not publicado:
            publicado = publicar_imagen(ig, url_imagen, cfg, d)
            print(f"Imagen publicada en Instagram: {publicado}")
    except ErrorInstagram as e:
        if "No se sabe si" in str(e):
            apuntar(d)  # se apunta para que ningún arranque posterior la repita
        sys.exit(str(e))
    apuntar(d)


def git_subir(rutas, mensaje):
    """Sube ficheros al repositorio y devuelve el commit. Solo lo usa vigilar-cierre:
    por la mañana lo hacen los pasos del workflow."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=RAIZ, check=True, capture_output=True, text=True).stdout.strip()

    git("add", *[str(r) for r in rutas])
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=RAIZ).returncode:
        git("-c", "user.name=parte-bot", "-c", "user.email=parte-bot@users.noreply.github.com", "commit", "-m", mensaje)
    git("pull", "--rebase", "--autostash")
    git("push")
    return git("rev-parse", "HEAD")


def fin_trabajo():
    """Hasta cuándo puede esperar este trabajo de GitHub antes de que lo corten (None fuera de GitHub)."""
    inicio = os.environ.get("INICIO_TRABAJO")
    if not inicio:
        return None
    minutos = int(os.environ.get("MINUTOS_TRABAJO", "330")) - MARGEN_TRABAJO_MIN
    return datetime.fromtimestamp(int(inicio), MADRID) + timedelta(minutes=minutos)


def limite_vigilar(cfg):
    """Hasta cuándo se vigila: la hora de config, o antes si este trabajo de GitHub se va a quedar sin tiempo
    (el siguiente arranque del día sigue vigilando)."""
    hora = datetime.strptime(cfg["vigilar_cierre_hasta"], "%H:%M").time()
    hasta = datetime.combine(ahora().date(), hora, MADRID)
    fin = fin_trabajo()
    return min(hasta, fin) if fin else hasta


def publicar_cierre_ahora(h, cfg):
    destino = RAIZ / "salida" / f"{ahora():%Y-%m-%d}-cierre.jpg"
    d = preparar(h, "cierre", cfg, destino)
    commit = git_subir([destino], f"Story {d['clave']}")
    repo = os.environ.get("GITHUB_REPOSITORY", "yanisvand-ai/parte-nieve")
    publicar(f"https://raw.githubusercontent.com/{repo}/{commit}/{destino.relative_to(RAIZ)}")
    git_subir([PUBLICADOS, NOTA, HISTORIAL], f"Publicado {d['clave']}")


def vigilar_cierre():
    """Después de publicar el parte, mira el bloque "Hoy" hasta "vigilar_cierre_hasta" y, si la estación
    pasa a cerrada (0 pistas y 0 remontes, visto dos veces con 10 min de diferencia), publica el cierre."""
    cfg = config()
    if not cfg.get("vigilar_cierre_hasta"):
        return print("Vigilar el cierre está desactivado (config.json: vigilar_cierre_hasta).")
    if not cfg.get("publicar_cierre", True):
        return print("La story de cierre está desactivada (config.json: publicar_cierre).")
    hoy = ahora().strftime("%d/%m/%Y")
    if not ya_publicado(f"{hoy} hoy"):
        return print("Hoy no se ha publicado el parte: no hay nada que vigilar.")
    if ya_publicado(f"{hoy} cierre"):
        return print("La story de cierre de hoy ya está publicada.")
    hasta = limite_vigilar(cfg)
    cada = max(60, int(cfg.get("esperar_cada_segundos", 60)))
    print(f"Vigilando el bloque Hoy hasta las {hasta:%H:%M} por si la estación cierra.")
    visto = None
    while ahora() < hasta:
        try:
            h = campos(leer_json(), "bloque_hoy")
        except Exception as e:
            print(f"{ahora():%H:%M:%S} No se pudo leer el parte ({e}).", flush=True)
            time.sleep(cada)
            continue
        cerrada = h["fechaParte"] == hoy and not h["hayPistas"] and (
            h["remontes"] == "0" or h["estadoEstacion"].lower() == "cerrada")
        print(f"{ahora():%H:%M:%S} Hoy {h['fechaParte']} {h['horaParte']}: {h['pistas']} pistas, "
              f"{h['remontes']} remontes. Aviso: {h['avisoHoy']!r}", flush=True)
        if cerrada:
            visto = visto or ahora()
            if ahora() - visto >= timedelta(minutes=CONFIRMAR_CIERRE_MIN):
                print(f"La estación ha cerrado (visto desde las {visto:%H:%M}): se publica la story de cierre.")
                return publicar_cierre_ahora(h, cfg)
        else:
            visto = None
        time.sleep(cada)
    print("Hora límite de vigilancia: la estación no ha cerrado.")


def video_prueba():
    """Graba con el parte real de hoy una story por cada fondo, una nevando y la de cierre en salida/prueba/.
    No publica nada ni toca el repositorio."""
    grabar_video, motivo_cierre = modulos_video()
    cfg = config()
    d = leer_parte()
    d["nieveNueva"] = nieve_nueva(d)
    carpeta = RAIZ / "salida" / "prueba"
    carpeta.mkdir(parents=True, exist_ok=True)
    dc = datos_cierre(d)
    tipo, _, ahora_txt = estado_hoy(leer_json(), cfg)
    con_nieve = dict(d, estadoCielo="Nevando", nieveNueva=d["nieveNueva"] or "+10-20 cm desde ayer")
    fondos, del_dia = grabar_video.leer_fondos(), elegir_fondo(d)
    info = "\n".join([
        f"Parte usado: {d['fechaParte']} {d['horaParte']} (bloque {d['bloque']}): {d['pistas']} pistas, "
        f"{d['km']} km, {d['remontes']} remontes, cielo {d['estadoCielo']!r}",
        f"Animación de nieve hoy: {'sí' if nieva(d) else 'no'} (nevando: {'sí' if nevando(d) else 'no'}; prevista: "
        f"{'sí' if preve_nieve(d.get('textoPrevision')) else 'no'}) · etiqueta: {aviso_nieve(d)!r}",
        f"Previsión de hoy: {' '.join((d.get('textoPrevision') or '').split())!r}",
        f"Fondos, en orden: {', '.join(f['nombre'] for f in fondos)}. En la próxima story toca: {del_dia and del_dia['nombre']}",
        f"avisoHoy ({d['fechaHoy']}): {d['avisoHoy']!r}",
        f"avisoPrevision ({d['fechaPrevision']}): {d['avisoPrevision']!r}",
        f"Aviso usado para el cierre: {aviso_del_dia(d)!r}",
        f"nota.txt: {NOTA.read_text(encoding='utf-8').strip() if NOTA.exists() else ''!r}",
        f"Motivo del cierre elegido: {dc['motivo']!r} ({grabar_video.duracion_cierre(dc['motivo']):.1f} s)",
        f"Qué haría el robot ahora: {tipo or 'esperar / nada'} ({ahora_txt})",
    ])
    print(info)
    (carpeta / "info.txt").write_text(info + "\n", encoding="utf-8")
    trabajos = [(f"parte-{x['nombre']}.mp4", lambda f, x=x: grabar_video.grabar_parte(datos_plantilla(d), nieva(d), x, f)) for x in fondos]
    trabajos += [
        ("parte-nevando.mp4", lambda f: grabar_video.grabar_parte(datos_plantilla(con_nieve), True, del_dia, f)),
        ("cierre.mp4", lambda f: grabar_video.grabar_cierre(dc, f)),
    ]
    for nombre, grabar in trabajos:
        t0 = time.time()
        grabar(carpeta / nombre)
        print(f"{nombre}: {time.time() - t0:.0f} s, {(carpeta / nombre).stat().st_size / 1e6:.1f} MB", flush=True)
    foto_cierre(dc, carpeta / "cierre-imagen.jpg")
    print("Imagen de respaldo del cierre: cierre-imagen.jpg")


def subida_prueba():
    """Sube a Instagram los vídeos de los fondos que ha dejado video-prueba y comprueba que los procesa, SIN publicarlos:
    no los ve nadie y caducan a las 24 h. Sirve para saber si Instagram los acepta antes de que toque publicarlos."""
    ig, carpeta, mal = os.environ["IG_USER_ID"], RAIZ / "salida" / "prueba", []
    for fondo in modulos_video()[0].leer_fondos():
        nombre, t0 = f"parte-{fondo['nombre']}.mp4", time.time()
        print(f"--- {nombre}")
        try:
            preparar_video(ig, carpeta / nombre)
            print(f"{nombre}: ACEPTADO en {time.time() - t0:.0f} s (no se publica)")
        except ErrorInstagram as e:
            mal.append(nombre)
            print(f"{nombre}: RECHAZADO: {e}")
    if mal:
        sys.exit(f"Instagram no ha aceptado: {', '.join(mal)}")
    print("Instagram acepta todos los vídeos. No se ha publicado nada.")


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
    elif accion == "vigilar-cierre":
        vigilar_cierre()
    elif accion == "video-prueba":
        video_prueba()
    elif accion == "subida-prueba":
        subida_prueba()
    else:
        sys.exit(__doc__)
