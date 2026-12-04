"""
Quita de la plantilla de diseño los huecos de los datos (rayitas grises, fecha y temporada)
y la pasa a los colores del logo (fondo marrón, logo y cabecera en dorado).
Guarda el resultado como plantilla/assets/fondo.png. Los datos se pintan encima con story.html.

Solo hay que volver a ejecutarlo si cambia el diseño:
    .venv/bin/python plantilla/limpiar_fondo.py
Si el nuevo diseño mueve las cajas, hay que ajustar las coordenadas de ZONAS y de story.html.
"""

from pathlib import Path

import numpy as np
from PIL import Image

AQUI = Path(__file__).resolve().parent
ORIGEN = AQUI / "original" / "plantilla.webp"
DESTINO = AQUI / "assets" / "fondo.png"

# Colores del logo (plantilla/original/logo.jpg)
MARRON = np.array([140, 116, 104], float)   # #8C7468
DORADO = np.array([242, 222, 163], float)   # #F2DEA3
CREMA = np.array([252, 248, 240], float)    # el blanco de los textos, algo más cálido
OSCURO = np.array([18, 20, 24], float)      # fondo de la plantilla original
CABECERA = (70, 140, 530, 250)              # logo + nombre de la escuela: en dorado

# (x0, y0, x1, y1) de lo que se borra, y (dx, dy) de dónde se copia fondo limpio
ZONAS = [
    ((892, 200, 1004, 238), (0, 44)),      # temporada "26/27"
    ((804, 540, 1002, 646), (-200, 0)),    # día "04"
    ((770, 662, 1002, 692), (0, 36)),      # "DIC 26 · VIERNES"
    ((80, 889, 210, 907), (0, -40)),       # pistas
    ((332, 889, 466, 907), (0, -40)),      # km
    ((560, 889, 694, 907), (0, -40)),      # desnivel
    ((788, 889, 922, 907), (0, -40)),      # remontes
    ((338, 1041, 380, 1052), (300, 0)),    # zonas abiertas
    ((80, 1204, 164, 1218), (0, -40)),     # espesor
    ((410, 1204, 496, 1218), (0, -40)),    # temperatura
    ((714, 1204, 798, 1218), (0, -40)),    # viento
    ((80, 1414, 164, 1428), (0, -40)),     # cielo
    ((410, 1414, 496, 1428), (0, -40)),    # visibilidad
    ((714, 1414, 798, 1428), (0, -40)),    # índice UV
    ((84, 1614, 126, 1628), (0, 50)),      # nota del coach
    ((76, 1546, 290, 1576), (0, 70)),      # título "NOTA DEL COACH" (ya no se usa)
]


def media_borde(a, x0, y0, x1, y1, g=6):
    marco = np.concatenate([
        a[y0 - g:y0, x0:x1].reshape(-1, 3), a[y1:y1 + g, x0:x1].reshape(-1, 3),
        a[y0:y1, x0 - g:x0].reshape(-1, 3), a[y0:y1, x1:x1 + g].reshape(-1, 3),
    ])
    return marco.mean(axis=0)


def a_colores_del_logo(a):
    """Cambia el fondo oscuro por el marrón del logo manteniendo textos, líneas y grano.

    Cada píxel se ve como "tinta" (texto o línea) sobre el fondo oscuro con cierta opacidad.
    Se calcula esa opacidad y se vuelve a pintar la misma tinta sobre el marrón.
    """
    opac = ((a - OSCURO) / (255 - OSCURO)).max(axis=2).clip(0, 1)
    tinta = (OSCURO + (a - OSCURO) / np.maximum(opac, 1e-3)[..., None]).clip(0, 255)
    # lo que era blanco/gris pasa a crema; lo dorado conserva su tono
    saturacion = (tinta.max(axis=2) - tinta.min(axis=2)) / 255
    es_blanco = (saturacion < 0.12)[..., None]
    tinta = np.where(es_blanco, CREMA, tinta)
    x0, y0, x1, y1 = CABECERA
    tinta[y0:y1, x0:x1] = DORADO
    # textos grises un poco más opacos: sobre marrón hace falta más contraste
    suave = np.clip((opac - 0.1) / 0.3, 0, 1)
    opac = np.clip(opac + 0.35 * opac * suave, 0, 1)
    return MARRON * (1 - opac[..., None]) + tinta * opac[..., None]


def main():
    a = np.asarray(Image.open(ORIGEN).convert("RGB")).astype(float)
    b = a.copy()
    for (x0, y0, x1, y1), (dx, dy) in ZONAS:
        parche = a[y0 + dy:y1 + dy, x0 + dx:x1 + dx].copy()
        # corrige el tono para que el parche no se note (el fondo es un degradado)
        parche += media_borde(a, x0, y0, x1, y1) - media_borde(a, x0 + dx, y0 + dy, x1 + dx, y1 + dy)
        b[y0:y1, x0:x1] = parche
    b = a_colores_del_logo(b)
    DESTINO.parent.mkdir(exist_ok=True)
    Image.fromarray(b.clip(0, 255).astype("uint8")).save(DESTINO)
    print(f"Fondo limpio: {DESTINO.relative_to(AQUI.parent)}")


if __name__ == "__main__":
    main()
