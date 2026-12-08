"""
Quita de la plantilla de diseño los huecos de los datos (rayitas grises, fecha, día y temporada)
y el título de la caja que ha cambiado (Visibilidad -> Calidad de nieve),
y guarda el resultado como plantilla/assets/fondo.png. Los datos se pintan encima con story.html.

La plantilla (plantilla/original/parte-nieve-2026-12-07.png) ya viene con los colores de la escuela
(fondo marrón, logo dorado, textos en crema), así que aquí solo se borran los huecos.

Solo hay que volver a ejecutarlo si cambia el diseño:
    python plantilla/limpiar_fondo.py
Si el nuevo diseño mueve las cajas, hay que ajustar las coordenadas de ZONAS y de story.html.
"""

from pathlib import Path

import numpy as np
from PIL import Image

AQUI = Path(__file__).resolve().parent
ORIGEN = AQUI / "original" / "parte-nieve-2026-12-07.png"
DESTINO = AQUI / "assets" / "fondo.png"

# (x0, y0, x1, y1) de lo que se borra, y (dx, dy) de dónde se copia fondo limpio
ZONAS = [
    ((888, 199, 1006, 240), (0, 46)),      # temporada "26/27"
    ((798, 618, 1006, 732), (-200, 0)),    # día "07"
    ((790, 747, 1006, 782), (0, 38)),      # "DIC 26 · LUNES"
    ((72, 946, 234, 977), (0, -40)),       # pistas
    ((326, 946, 488, 977), (0, -40)),      # km
    ((555, 946, 716, 977), (0, -40)),      # desnivel
    ((782, 946, 944, 977), (0, -40)),      # remontes
    ((333, 1116, 387, 1138), (300, 0)),    # zonas abiertas
    ((72, 1298, 179, 1324), (0, -40)),     # espesor
    ((402, 1298, 509, 1324), (0, -40)),    # temperatura
    ((706, 1298, 813, 1324), (0, -40)),    # viento
    ((72, 1530, 179, 1556), (0, -40)),     # cielo
    ((402, 1530, 509, 1556), (0, -40)),    # visibilidad
    ((706, 1530, 813, 1556), (0, -40)),    # índice UV
    ((406, 1437, 562, 1464), (0, 36)),     # título "VISIBILIDAD" (ahora es "CALIDAD DE NIEVE", lo pone story.html)
    # Fila 1: los títulos se escriben centrados desde story.html
    ((76, 872, 170, 897), (0, 36)),        # "PISTAS"
    ((330, 872, 524, 897), (0, 36)),       # "KM ESQUIABLES"
    ((558, 872, 681, 897), (0, 36)),       # "DESNIVEL"
    ((786, 872, 921, 897), (0, 36)),       # "REMONTES"
    ((309, 836, 317, 1071), (-16, 0)),     # línea entre Pistas y Km (se mueve a x = 274)
]

# Líneas que se mueven: (x0, y0, x1, y1) de la línea original, x nueva
MOVER = [
    ((312, 839, 314, 1071), 274),          # Pistas más estrecha, Km esquiables más ancha
]


def media_borde(a, x0, y0, x1, y1, g=6):
    marco = np.concatenate([
        a[y0 - g:y0, x0:x1].reshape(-1, 3), a[y1:y1 + g, x0:x1].reshape(-1, 3),
        a[y0:y1, x0 - g:x0].reshape(-1, 3), a[y0:y1, x1:x1 + g].reshape(-1, 3),
    ])
    return marco.mean(axis=0)


def main():
    a = np.asarray(Image.open(ORIGEN).convert("RGB")).astype(float)
    b = a.copy()
    for (x0, y0, x1, y1), (dx, dy) in ZONAS:
        parche = a[y0 + dy:y1 + dy, x0 + dx:x1 + dx].copy()
        # corrige el tono para que el parche no se note (el fondo es un degradado)
        parche += media_borde(a, x0, y0, x1, y1) - media_borde(a, x0 + dx, y0 + dy, x1 + dx, y1 + dy)
        b[y0:y1, x0:x1] = parche
    for (x0, y0, x1, y1), nueva in MOVER:
        linea = a[y0:y1, x0:x1] - media_borde(a, x0, y0 + 2, x1, y1 - 2) + media_borde(b, nueva, y0 + 2, nueva + x1 - x0, y1 - 2)
        b[y0:y1, nueva:nueva + x1 - x0] = linea
    DESTINO.parent.mkdir(exist_ok=True)
    Image.fromarray(b.clip(0, 255).astype("uint8")).save(DESTINO, optimize=True)
    print(f"Fondo limpio: {DESTINO.relative_to(AQUI.parent)}")


if __name__ == "__main__":
    main()
