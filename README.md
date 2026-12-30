# Parte de nieve automático · Ski Performance Academy

Cada mañana de temporada, sin que nadie haga nada:

1. Un "robot" gratuito de GitHub se pone en marcha de madrugada y mira cada minuto si Sierra Nevada ha subido el parte de hoy (suele salir hacia las 8:05).
2. Cuando la estación abre, coge los datos y rellena la plantilla (pistas, km, desnivel, remontes, zonas, espesor, temperatura, viento, cielo, calidad de nieve, UV y fecha). Cada día sale con un vídeo de fondo distinto. Si nieva o se espera nieve, sale nevando; y si hay nieve nueva, lo dice.
3. Publica la story en el Instagram de la escuela.
4. Se apunta que ese día ya está publicado, para no repetirlo.

**Coste: 0 €.** Así queda con los datos reales del 25/12/2026: [`ejemplo-story.jpg`](ejemplo-story.jpg)

---

## Lo que tenéis que hacer (una sola vez, unos 30-40 min)

Son 4 pasos. Solo el paso 2 es algo lioso; seguidlo tal cual.

### Paso 1 · Subir la carpeta a GitHub (10 min)

GitHub es donde vive el robot. Es gratis.

1. Cread una cuenta en **github.com** (mejor con el email de la escuela).
2. Arriba a la derecha, **+ › New repository**:
   - Nombre: `parte-nieve`
   - Marcad **Public**. Tiene que ser público porque Instagram descarga la imagen desde ahí. Dentro no hay ninguna contraseña.
   - Pulsad **Create repository**.
3. En la página que aparece, pulsad **uploading an existing file** y arrastrad **todo el contenido** de la carpeta `escuela-ski-parte`.
   ⚠️ La carpeta `.github` está oculta en el Mac: en el Finder pulsad `Cmd + Shift + .` para verla, y arrastradla también. Sin ella el robot no existe. No subáis la carpeta `.venv`.
4. Pulsad **Commit changes**.
5. Dentro del repositorio: **Settings › Actions › General**. Abajo del todo, en *Workflow permissions*, marcad **Read and write permissions** y pulsad **Save**.

### Paso 2 · Dar permiso para publicar en Instagram (20 min)

Necesitáis dos datos: una **llave** (token) y el **número de la cuenta** de Instagram.

Antes de empezar, comprobad que:
- el Instagram de la escuela es una **cuenta profesional** (Empresa o Creador), y
- está **conectado a la página de Facebook** de la escuela (en Instagram: Editar perfil › Página).

**A. Crear la "app" (es solo un formulario, no hay que programar nada)**
1. Entrad en **developers.facebook.com** con el Facebook que administra la página de la escuela.
2. **Mis apps › Crear app**. Tipo **Empresa** (u "Otro" › "Empresa"). Nombre: `Parte nieve`. Asociadla al portfolio comercial de la escuela.
3. Dentro de la app, añadid el producto **Instagram** (opción "API de Instagram con inicio de sesión de Facebook").

**B. Crear la llave que no caduca**
1. Entrad en **business.facebook.com › Configuración** (la rueda) **› Usuarios › Usuarios del sistema › Añadir**.
   Nombre: `robot-parte`. Rol: **Administrador**.
2. Con ese usuario seleccionado, pulsad **Asignar activos** y dadle control total sobre:
   la **página de Facebook**, la **cuenta de Instagram** y la **app** `Parte nieve`.
3. Pulsad **Generar token**. Elegid la app `Parte nieve`, caducidad **Nunca**, y marcad estos permisos:
   `instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`, `business_management`.
4. Copiad el token (un texto largo que empieza por `EAA…`) y guardadlo en un sitio seguro. **Es como una contraseña: no lo mandéis por WhatsApp ni lo publiquéis.**

**C. Sacar el número de la cuenta de Instagram**
1. Abrid **developers.facebook.com/tools/explorer**.
2. Pegad vuestro token en *Access Token*.
3. En la casilla de la consulta escribid `me/accounts?fields=name,instagram_business_account` y pulsad **Submit**.
4. Copiad el número que aparece en `"instagram_business_account": { "id": "17841…" }`.

No hace falta pasar la revisión de Meta: la app solo publica en vuestra propia cuenta.

### Paso 3 · Guardar la llave en GitHub (2 min)

En vuestro repositorio de GitHub: **Settings › Secrets and variables › Actions › New repository secret**. Cread dos:

| Name | Secret |
|---|---|
| `IG_USER_ID` | el número del paso 2.C |
| `IG_ACCESS_TOKEN` | el token del paso 2.B |

GitHub los guarda cifrados: nadie puede verlos, ni siquiera vosotros.

### Paso 4 · Probarlo (2 min)

En el repositorio: pestaña **Actions › Parte de nieve a Instagram › Run workflow › Run workflow**.

- Si hoy hay parte y aún no se ha publicado, en 1-2 minutos aparece la story en Instagram. ✅
- Si sale una ✔ verde pero no publica nada, es que hoy ya estaba publicado, que aún no ha salido el parte o que la estación está cerrada. Pinchad en la ejecución para ver el motivo.
- Si sale una ❌ roja, pinchad en ella y mandadme el texto del paso en rojo.

**A partir de aquí funciona solo.** No hay que tener ningún ordenador encendido.

---

## El día a día

### Escribir la "Nota del coach" (opcional)

- Si **no** escribís nada, la nota muestra las observaciones del parte de Sierra Nevada (por ejemplo, "Aforo limitado").
- Si queréis poner una nota propia ese día, **antes de que abra la estación**:
  1. En GitHub (también desde el móvil, en el navegador), abrid el archivo `nota.txt`.
  2. Pulsad el lápiz ✏️, escribid la nota y pulsad **Commit changes**.
- La nota se usa solo ese día; después de publicar se borra sola.
- Cabe hasta unas 3 líneas. Si es más larga, la letra se hace más pequeña.

### Cosas que conviene saber

- **Si algo falla** (por ejemplo, Sierra Nevada cambia su web), GitHub os manda un email y ese día no se publica nada raro.
- **Si la estación está cerrada oficialmente** (su parte marca "Cerrada" o su aviso lo dice), en plena temporada, se publica la story de **cierre** en lugar del parte, nunca antes de las 9:10 (se apaga con `"publicar_cierre": false`). Un parte con 0 pistas que no diga que está cerrada no cuenta: el robot sigue esperando. El motivo de la caja sale de `nota.txt` si tiene texto; si no, del aviso oficial de la estación cuando explica la causa; si no, un texto neutro. Antes de la apertura y al acabar la temporada no se publica nada.
- **Hora:** publica entre las 9:03 y las 9:15 un día normal (cuanto más completo salga el parte, antes). Nunca antes de las 9:00 (`hora_apertura` en `config.json`), aunque el parte ya diga "Abierta": espera al parte actualizado a partir de esa hora y a que las pistas dejen de cambiar (1 minuto si ya está abierto el 80 % de lo previsto, 3 si no). Bajo las pistas abiertas pone la previsión del día. Si la apertura se retrasa, espera. Si a las 12:00 (`esperar_hasta`) no ha abierto, ese día no publica el parte.
- **⚠️ En noviembre, al empezar la temporada:** GitHub apaga el robot si pasa 60 días sin actividad, y en verano no la hay. Entrad en **Actions**, pulsad *Parte de nieve a Instagram* y luego **Enable workflow**.
- Las stories publicadas así no llevan stickers, enlaces ni música.

### Story animada (vídeo) y opciones de `config.json`

- `"video": true` publica la story animada (`plantilla/video/`). Con `false`, o si algo del vídeo falla, se publica la misma story en imagen. Y si también falla eso, la imagen clásica de fondo topo. Nunca se publica dos veces.
- **Cómo llega el vídeo a Instagram:** el robot lo deja en la rama `video-del-dia` de este repositorio e Instagram se lo descarga de ahí, igual que hace con la imagen. Esa rama se sustituye entera cada día, así que no va ocupando sitio. Si esa forma falla, el robot le sube el vídeo directamente. Hace hasta cuatro intentos alternando las dos, y solo si fallan todos publica la imagen.
- `"publicar_cierre": true` publica la story de cierre los días que la estación no abre.
- `"vigilar_cierre_hasta": "13:00"` (por defecto `null`, apagado): después de publicar el parte, el robot sigue mirando el parte de Sierra Nevada hasta esa hora y, si la estación cierra, publica también la story de cierre (una vez).
- **Para ver los vídeos sin publicar nada:** **Actions › Parte de nieve a Instagram › Run workflow**, elegid `video-prueba` y pulsad **Run workflow**. En unos 10 minutos, dentro de esa ejecución, en *Artifacts*, aparece `video-prueba` con una story por cada fondo, una nevando y la de cierre, hechas con el parte de hoy.
- **Para saber si Instagram acepta los vídeos sin publicarlos:** lo mismo, eligiendo `subida-prueba`. Los sube, espera a que los procese y no los publica: no los ve nadie y caducan solos en 24 horas. El resultado sale en el paso *Subirlos a Instagram sin publicarlos*.

### Los vídeos de fondo y cómo rotan

El diseño es siempre el mismo (`plantilla/video/story_video.html`) y lo que cambia cada día es el vídeo de detrás. Los vídeos están en `plantilla/video/fondos/` y apuntados en `plantilla/video/fondos.json`:

| Vídeo | Qué se ve |
|---|---|
| `veleta` | la cumbre del Veleta a cámara muy lenta, por encima del título |
| `borreguiles` | Nacho bajando y la estación de Borreguiles al fondo |
| `panoramica` | el observatorio, a cámara muy lenta, por encima del título |
| `chaqueta-blanca` | los primeros giros, a cámara lenta |
| `nacho` | Nacho con los brazos en alto y arrancando (el primer vídeo que se usó) |

- Van **en el orden de `fondos.json`**, uno por story, haga el tiempo que haga, y nunca el mismo dos stories seguidas. El que ha salido cada día queda en `historial.json` (`fondos`).
- **Nieve cayendo:** sale sobre el vídeo que toque, sea el que sea, cuando el parte dice que está nevando o cuando la previsión oficial de ese día espera nieve en la estación (si solo dice que "no se descarta", no).
- **Etiqueta de nieve nueva:** con los centímetros, si el espesor ha subido desde el último parte; sin cifra, si está nevando o si nevó el día anterior. Sale aunque ya haga sol.
- **Para quitar un vídeo**, borrad su línea de `fondos.json`. **Para añadir uno**, hace falta una receta en `plantilla/video/preparar_fondo.py` (qué trozo se usa y cómo se encuadra), ejecutar ese programa con el vídeo original y añadir su línea. Uno nuevo sale en la siguiente story y luego sigue el turno.
- **Cómo grabarlos:** en vertical, a 4K, 15 segundos y moviendo el móvil despacio. Que lo más bonito (la cumbre, la estación) quede en la parte de arriba de la imagen, que es lo que no tapan los bloques, y el esquiador en el centro. Sin zoom del móvil: quita calidad. 

---

## Para cambiar el diseño (más adelante)

- El diseño de la story está en `plantilla/video/story_video.html` y el de los días de cierre en `plantilla/video/cierre_video.html`.
- Para ver cómo queda un fondo con datos de ejemplo, sin publicar nada: `python plantilla/video/grabar_video.py veleta` (añadid `nieve` al final para verlo nevando). Deja `prueba.mp4` en esa carpeta.
- Nada importante en la parte de abajo de la imagen: ahí va la barra de respuesta de Instagram.
- La imagen clásica de reserva está en `plantilla/story.html`, con el fondo de `plantilla/original/parte-nieve-2026-12-07.png`.

> `guia.html` es un plan antiguo (Make + Placid + Telegram) y ya no se usa.
