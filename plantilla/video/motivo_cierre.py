"""Elige el texto de la caja "Motivo del cierre" sin inventarse nunca la causa.

Fuente: el aviso que la estación escribe a mano en su parte. En sierranevada.es sale como "Avisos:" en
la página del parte de nieve, y en el JSON (umb.sierranevada.es/umbraco/api/parte/previsiones?culture=es)
es Partes[...].Parte.partenieve.general.textoprevisionapertura del bloque "Hoy" (y del de "Previsión").

Orden de prioridad:
  1. nota.txt de la escuela, si tiene texto (Nacho puede escribir el motivo que la estación solo ha contado en redes).
  2. El aviso oficial, tal cual, si explica la causa (viento, temporal, visibilidad, aludes, falta de nieve...).
  3. Un texto neutro que no dice por qué.
"""
import re

TEXTO_NEUTRO = "**Sierra Nevada permanece cerrada hoy.** Te avisamos en cuanto vuelva a abrir."

# Palabras que indican que el aviso explica el motivo (se buscan sin tildes y en minúsculas)
CAUSAS = [
    "viento", "racha", "meteorolog", "temporal", "tormenta", "ventisca", "visibilidad", "niebla",
    "alud", "avalancha", "falta de nieve", "escasez de nieve", "nieve insuficiente", "seguridad",
    "lluvia", "precipitac", "hielo", "averia", "incidencia", "electric", "corte de", "obras",
]


def _plano(s):
    s = (s or "").lower()
    for a, b in zip("áéíóúüñ", "aeiouun"):
        s = s.replace(a, b)
    return s


def explica_causa(aviso):
    p = _plano(aviso)
    return any(c in p for c in CAUSAS)


def limpiar(aviso):
    """Quita espacios dobles y frases que no van en la caja (aforo, esquí de montaña, la previsión
    de apertura de otro día, no salirse de las pistas balizadas, felicitaciones...)."""
    # Sierra Nevada a veces no deja espacio tras el punto ("...remontes).Devoluciones..."); las webs no se parten
    frases = [f.strip() for f in re.split(r"(?<=\.)\s*(?=[A-ZÁÉÍÓÚÑ¿¡])", " ".join((aviso or "").split())) if f.strip()]
    fuera = ("aforo", "esqui de montana", "forfait", "venta", "prevision de apertura", "devolucion", "mirlo",
             "balizad", "les desea", "felices", "feliz")
    frases = [f for f in frases if not any(x in _plano(f) for x in fuera)]
    texto = " ".join(frases).strip()
    if texto and not texto.endswith("."):
        texto += "."
    return texto


def elegir_motivo(aviso_hoy: str, nota: str = "") -> str:
    if (nota or "").strip():
        return nota.strip()
    # La causa se busca en el texto que de verdad va a salir en la caja: así no cuenta como causa
    # el "por motivos de seguridad" de la frase del esquí de montaña, que limpiar() quita.
    texto = limpiar(aviso_hoy)
    if explica_causa(texto):
        return texto
    return TEXTO_NEUTRO


if __name__ == "__main__":
    pruebas = [
        ("Remontes y pistas  cerrados", ""),
        ("Estación cerrada por fuertes rachas de viento. Aforo limitado.", ""),
        ("Cerrado por condiciones meteorológicas adversas", ""),
        ("Remontes y pistas cerrados. Por motivos de seguridad no se permite el esquí de montaña en las pistas innivadas.", ""),
        ("Previsión de apertura para el dia 20 de diciembre, si las condiciones meteorológicas lo permiten. Aforo limitado.", ""),
        ("Remontes y pistas cerrados", "Por la previsión de mal tiempo, **Sierra Nevada permanece cerrada hoy.**"),
    ]
    for aviso, nota in pruebas:
        print(f"{aviso!r} + nota={bool(nota)} -> {elegir_motivo(aviso, nota)!r}")
