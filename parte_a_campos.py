"""
Convierte el parte de Sierra Nevada en campos planos para la plantilla de la story.

Fuente (pública, es la que usa la propia web sierranevada.es):
    https://umb.sierranevada.es/umbraco/api/parte/previsiones?culture=es

Uso: lo importa automatizar.py (GitHub Actions). También vale en Make ("Code > Run code"):
    - Pasa como entrada el texto JSON que devuelve el módulo HTTP.
    - Llama a campos(texto_json, modo="hoy") y devuelve el diccionario resultante.

modo="hoy"        -> parte del día (para publicar por la mañana)
modo="prevision"  -> previsión para mañana (por si algún día se publica la víspera)
modo="bloque_hoy" -> siempre el bloque "Hoy" (para vigilar si la estación cierra durante el día)

Además de los datos de la plantilla devuelve los avisos que la estación escribe a mano
(general.textoprevisionapertura, en la web "Avisos:"), enteros y sin partir:
    avisoHoy / fechaHoy             -> bloque "Hoy"
    avisoPrevision / fechaPrevision -> bloque "Previsión"
    bloque                          -> de qué bloque salen los datos ("Hoy" o "Previsión")
"""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

MESES = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"]
DIAS = ["LUNES", "MARTES", "MIÉRCOLES", "JUEVES", "VIERNES", "SÁBADO", "DOMINGO"]

# Nombre bonito y zona de cada actividad (clave del JSON -> (zona, texto))
ACTIVIDADES = {
    "mirloblanco": ("Pradollano", "Toboganes Mirlo Blanco"),
    "mirlo2": ("Pradollano", "Trineos Mirlo Blanco"),
    "trineoruso": ("Pradollano", "Trineo zona Mirlo"),
    "pistahielo": ("Pradollano", "Pista de hielo"),
    "camarasborreguiles": ("Borreguiles", "Trineos y toboganes"),
    "esquinocturno": ("Pradollano", "Esquí nocturno"),
    "circuitoesquifondo": ("Borreguiles", "Circuito de esquí de fondo"),
}

TIPOS_REMONTE = [("Tc.", "TC"), ("Ts.", "TS"), ("Tq.", "TQ"), ("Alfombra", "ALF")]


def _t(v):
    return ("" if v is None else str(v)).strip()


def _abierto(v):
    return _t(v).lower() in ("true", "prevision")


def _num(v):
    s = _t(v).replace(",", ".")
    out = ""
    for ch in s:
        if ch.isdigit() or (ch == "." and "." not in out):
            out += ch
        elif out:
            break
    try:
        return float(out) if out else 0.0
    except ValueError:
        return 0.0


def _fmt(n):
    return str(int(n)) if float(n).is_integer() else str(round(n, 1)).replace(".", ",")


def _intervalo(valores, union, final=""):
    """['3', '7'] -> '3°C a 7°C'. Ordena de menor a mayor; si son iguales o solo hay uno, un único valor."""
    nums = []
    for v in valores:
        try:
            nums.append(float(v.replace(",", ".")))
        except ValueError:
            pass
    unicos = sorted(set(nums))
    return (union.join(_fmt(n) for n in ([unicos[0], unicos[-1]] if len(unicos) > 1 else unicos)) + final) if unicos else "—"


def _uv(indice):
    i = _num(indice)
    if i <= 2:
        return "Bajo"
    if i <= 5:
        return "Moderado"
    if i <= 7:
        return "Alto"
    if i <= 10:
        return "Muy alto"
    return "Extremo"


def campos(texto_json, modo="hoy", observacion_extra=""):
    data = json.loads(texto_json) if isinstance(texto_json, str) else texto_json
    partes = data.get("Partes") or []
    hoy = next((p for p in partes if p.get("Name") == "Hoy"), partes[0])
    prev = next((p for p in partes if p.get("Name") != "Hoy"), hoy)
    elegido = prev if modo == "prevision" else hoy
    if modo == "hoy":
        # Por la mañana el parte del día sale antes en el bloque "Previsión" (es el que
        # enseña la web); "Hoy" no se actualiza hasta que abre la estación. Si "Hoy" aún
        # es de ayer y "Previsión" es de esta mañana, se usa "Previsión".
        fecha_hoy = datetime.now(ZoneInfo("Europe/Madrid")).strftime("%d/%m/%Y")
        g_hoy = hoy["Parte"]["partenieve"].get("general", {})
        g_prev = prev["Parte"]["partenieve"].get("general", {})
        hora_prev = _t(g_prev.get("hora")).split(":")[0]
        if (_t(g_hoy.get("fecha")) != fecha_hoy and _t(g_prev.get("fecha")) == fecha_hoy
                and hora_prev.isdigit() and int(hora_prev) < 14):
            elegido = prev
    pn = elegido["Parte"]["partenieve"]
    # En el bloque "Hoy", los remontes y pistas en "Prevision" todavía NO están abiertos (24/12/2026: 2 abiertos
    # y 8 en previsión salían como 10 remontes). En el bloque "Previsión" sí cuentan.
    real = elegido is hoy

    def abierto(v):
        return _t(v).lower() != "prevision" and _abierto(v) if real else _abierto(v)

    g_hoy_aviso = hoy["Parte"]["partenieve"].get("general", {})
    g_prev_aviso = prev["Parte"]["partenieve"].get("general", {})

    gen = pn.get("general", {})
    nieve = pn.get("nieve", {})
    pistas = pn.get("pistas", {})
    rem = pn.get("remontes", {})
    meteo = (pn.get("meteorologia", {}).get("paginas", {}).get("pagina") or [{}])[0]

    # --- Fecha (en modo previsión, el parte es para el día siguiente)
    fecha = datetime.strptime(_t(gen.get("fecha")), "%d/%m/%Y")
    if modo == "prevision":
        fecha += timedelta(days=1)

    # --- Pistas, km y remontes (real si hay; si no, previsto)
    sufijo = "prevision" if modo == "prevision" else ""
    n_pistas = _num(pistas.get("@totalpistasprevision" if sufijo else "@totalpistasabiertas"))
    km = _num(pistas.get("@kilometrosesquiablesprevision" if sufijo else "@kilometrosesquiables"))
    if km == 0:
        km = _num(nieve.get("longitud"))
    km_unidad = "Km"
    if "km" not in _t(pistas.get("@kilometrosesquiables")).lower() and km >= 100:
        km, km_unidad = km / 1000, "Km"  # viene en metros

    abiertos = [v["@nombre"] for v in rem.values() if isinstance(v, dict) and abierto(v.get("#text"))]
    cuenta = {}
    for nombre in abiertos:
        for prefijo, sigla in TIPOS_REMONTE:
            if nombre.startswith(prefijo):
                cuenta[sigla] = cuenta.get(sigla, 0) + 1
                break
    desglose = " - ".join(f"{cuenta[s]} {s}" for _, s in TIPOS_REMONTE if s in cuenta)
    n_remontes = len(abiertos)
    oficial = _t(rem.get("@totalremontesabiertos"))
    if real and oficial.isdigit() and int(oficial) != n_remontes:
        # Manda el total oficial (22/12/2026: total 0 con un telesilla suelto a True). Sin desglose, que no cuadraría.
        n_remontes, desglose = int(oficial), ""

    # --- Zonas con alguna pista abierta
    zonas = []
    for pag in pistas.get("paginas", {}).get("pagina", []):
        for z in pag.get("zona", []):
            if any(isinstance(v, dict) and (abierto(v.get("@estado")) or _t(v.get("@estado")).lower() == "parcial") for v in z.values()):
                zonas.append(z.get("@nombre", ""))

    # --- Actividades abiertas agrupadas por zona
    por_zona = {}
    for clave, v in pn.get("actividades", {}).items():
        if isinstance(v, dict) and abierto(v.get("#text")):
            zona, texto = ACTIVIDADES.get(clave, ("Otras", _t(v.get("@nombre"))))
            por_zona.setdefault(zona, []).append(texto)

    # --- Observaciones: frases del texto de apertura + la que añada la escuela
    obs = [f.strip() for f in _t(gen.get("textoprevisionapertura")).split(".") if f.strip()]
    if _t(observacion_extra):
        obs.append(_t(observacion_extra))

    # Temperatura: mínima la de Veleta (arriba) y máxima la prevista en Borreguiles. Viento: de la zona con menos
    # a la zona con más, entre Borreguiles y Veleta. Pradollano no cuenta: es el pueblo, no las pistas.
    temperatura = _intervalo([_t(meteo.get("temperaturaveleta")) or _t(meteo.get("mintemperaturaprevistaborreguiles")),
                              _t(meteo.get("maxtemperaturaprevistaborreguiles")) or _t(meteo.get("temperaturaborreguiles"))],
                             "°C a ", "°C")
    viento = _intervalo([_t(meteo.get("vientoborreguiles")), _t(meteo.get("vientoveleta"))], "-")

    return {
        # clave: una story por día y modo (para no publicar dos veces)
        "clave": f"{_t(gen.get('fecha'))} {modo}",
        # fechaParte: día en que Sierra Nevada actualizó el parte (DD/MM/YYYY)
        "fechaParte": _t(gen.get("fecha")),
        "horaParte": _t(gen.get("hora")),
        "estadoEstacion": _t(pn.get("estadoestacion")),
        "hayPistas": n_pistas > 0,
        "dia": str(fecha.day),
        "mes": MESES[fecha.month - 1],
        "anio": str(fecha.year)[-2:],
        "diaSemana": DIAS[fecha.weekday()],
        "pistas": _fmt(n_pistas),
        "km": _fmt(km),
        "kmUnidad": km_unidad,
        "desnivel": _fmt(_num(nieve.get("desnivel"))),
        "remontes": str(n_remontes),
        "remontesDesglose": desglose,
        "zonas": ", ".join(zonas).replace("Rio ", "Río ").replace("Jardin ", "Jardín "),
        "calidadNieve": _t(nieve.get("calidadnieve") or nieve.get("calidadborreguiles")),
        "espesor": f"{_t(nieve.get('espesorminimo'))}-{_t(nieve.get('espesormaximo'))}",
        "temperatura": temperatura,
        "viento": viento,
        "estadoCielo": _t(meteo.get("estadocieloborreguiles")),
        "visibilidad": _t(meteo.get("visibilidadborreguiles")),
        "uv": _uv(nieve.get("indiceuv")),
        "textoPrevision": _t(meteo.get("textoprevision0dia")),
        "actividadesPradollano": ", ".join(por_zona.get("Pradollano", [])),
        "actividadesBorreguiles": ", ".join(por_zona.get("Borreguiles", [])),
        "actividadesOtras": ", ".join(por_zona.get("Otras", [])),
        "observaciones": "\n".join(f"• {o}" for o in obs),
        # Avisos de la estación, enteros (para la story de cierre y para historial.json)
        "bloque": "Previsión" if elegido is prev and prev is not hoy else "Hoy",
        "avisoHoy": " ".join(_t(g_hoy_aviso.get("textoprevisionapertura")).split()),
        "fechaHoy": _t(g_hoy_aviso.get("fecha")),
        "avisoPrevision": " ".join(_t(g_prev_aviso.get("textoprevisionapertura")).split()),
        "fechaPrevision": _t(g_prev_aviso.get("fecha")),
    }


if __name__ == "__main__":
    import sys

    texto = open(sys.argv[1], encoding="utf-8").read()
    modo = sys.argv[2] if len(sys.argv) > 2 else "hoy"
    print(json.dumps(campos(texto, modo), ensure_ascii=False, indent=2))
