# stt — Speech To Text

Transcribe audios y videos en la propia computadora con [faster-whisper](https://github.com/SYSTRAN/faster-whisper). El idioma se detecta solo. Mientras avanza se ven la barra y unas líneas del texto. El archivo queda en **Descargas**, en Markdown o en Word.

También descarga captions de YouTube y genera podcasts de audio a partir de guiones Markdown.

## Así se ve

La primera vez comprueba y descarga el modelo oficial. Después transcribe y muestra el texto en vivo. Al terminar, guarda el archivo.

![Descarga del modelo y transcripción en curso](docs/images/transcripcion-en-curso.png)

![Avance de la transcripción, con el texto que se está generando](docs/images/transcripcion-avance.png)

![Transcripción terminada. El archivo quedó en Descargas](docs/images/transcripcion-lista.png)

Las capturas son de macOS. En Windows la ventana hace lo mismo: barra, texto en vivo y archivo en Descargas.

## Lo mismo en macOS y en Windows

| | macOS | Windows |
|---|---|---|
| Transcribir audio o video local | Sí | Sí |
| Idioma automático | Sí | Sí |
| Texto en vivo y barra de avance | Sí | Sí |
| Word (`.docx`) | Sí, con `-f docx` o en la configuración | Sí. El instalador lo deja así |
| Elegir carpeta de salida | Sí: `-o` o `stt configurar` | Sí: icono **Configurar-transcripcion** |
| Carpeta por defecto | Descargas (`~/Downloads`) | Descargas |
| Formato por defecto | Markdown (`.md`) | Word (`.docx`) |
| Arrastrar el audio a un icono | No. Se usa la terminal | Sí: icono **Transcribir** |
| Separar quién habla | Si la memoria alcanza | Si la memoria alcanza |
| Acelerar con la tarjeta gráfica | Sí, en Apple Silicon (MPS), solo | Sí, con NVIDIA (CUDA), solo; si no hay, CPU |
| Actualizar librerías | `stt actualizar` | Sí: icono **Actualizar-transcripcion** |
| Podcast con voz del sistema (`say`) | Sí | No. En Windows el podcast usa voces en línea (`edge`) |

## macOS

Requisitos: Python 3.12 o más reciente, y ffmpeg (`brew install ffmpeg`).

```bash
cd ruta/al/proyecto
pip install -e .
stt ~/Downloads/entrevista.mp3
```

Word y otra carpeta, solo en esa corrida:

```bash
stt ~/Downloads/entrevista.mp3 -f docx -o ~/Downloads
```

Para dejarlo fijo: `stt` → opción 4 (configuración), o `stt configurar`. Ahí se eligen carpeta y formato. Enter en la carpeta usa Descargas.

### Mantenerlo al día (macOS)

Homebrew no ve el entorno de Python de `stt` (pyenv o venv): las librerías se actualizan desde el propio programa.

```bash
cd ruta/al/proyecto && git pull     # código nuevo, si lo hay
stt actualizar                      # faster-whisper, CTranslate2, yt-dlp…
brew upgrade ffmpeg                 # ffmpeg sí es de Homebrew
```

`stt actualizar` usa el mismo Python donde está instalado `stt` (pip, o `uv pip` si ese entorno no trae pip). Respeta los límites de `pyproject.toml` (p. ej. `av<19`), muestra qué versiones cambiaron y comprueba que las librerías abren. Conviene correrlo una vez al mes, o en cuanto YouTube deje de bajar (yt-dlp se atrasa rápido).

## Windows

Instrucciones para abrir sin Markdown: [INSTALACION-WINDOWS.txt](INSTALACION-WINDOWS.txt) (Bloc de notas) y [INSTALACION-WINDOWS.docx](INSTALACION-WINDOWS.docx) (Word).

1. Descargue el ZIP de la versión [v0.2.0](https://github.com/pathros/stt/archive/refs/tags/v0.2.0.zip). No use la rama `main`.
2. Huella SHA-256 de ese ZIP: `edb1fe2c2e9d5bd9406269ba46134ec531f6d2a293e1ac41ff689f7ebf074b3c`.
3. Extraiga y doble clic en **`Instalar.bat`**. Si Python o uv ya están, no los vuelve a instalar.
4. En el Escritorio, arrastre el audio encima de **Transcribir**.

El Word queda en Descargas. Para otra carpeta o para pasar a Markdown: doble clic en **Configurar-transcripcion**.

Para tener las librerías al día: doble clic en **Actualizar-transcripcion** (Escritorio) o en `Actualizar.bat` (carpeta del programa). Hace lo mismo que `stt actualizar` en macOS. Las instalaciones de v0.1.0 no traen ese icono: primero hay que instalar la versión nueva (ver [INSTALACION-WINDOWS.md](INSTALACION-WINDOWS.md), sección 11).

La instalación descarga el modelo de **Systran** en una revisión fijada y comprueba la huella de cada archivo. `model.bin` tiene que ser CTranslate2, no un programa ejecutable. Si no coincide, no se abre.

## Cómo transcribir

### Menú interactivo

Sin argumentos abre el menú guiado:

```bash
stt
```

Opciones: archivo local · YouTube · podcast · configuración · salir.

### Archivo local

```bash
stt ~/Audio/entrevista.m4a
stt ~/Audio/entrevista.m4a -f md,srt -t
stt demo.wav --minutes 2          # solo los primeros 2 minutos
```

Varios archivos en una sola corrida (un archivo de salida por cada audio; mismos flags para todos):

```bash
stt audio1.wav audio2.wav audio3.wav
stt path/to/a.wav path/to/b.m4a -l uk --no-vad -f md
stt reunion1.m4a reunion2.m4a --speakers 2 --names "Ana,Luis"
```

Extensiones reconocidas: `.mp3`, `.m4a`, `.opus`, `.wav`, `.flac`, `.aac`, `.ogg`, `.mp4`, `.mkv`, `.webm`.

Idioma desconocido: deja `-l auto` (default) o omítelo; Whisper lo detecta.  
Si ya sabes el código ISO: `-l es`, `-l uk`, `-l en`, etc.

### VAD (Voice Activity Detection)

**VAD** = detector de actividad de voz. Recorta silencios y tramos que no parecen habla, para acelerar y evitar basura.

| Tipo de audio | ¿Usar VAD? | Ejemplo |
|---------------|------------|---------|
| Reuniones (Zoom, Meet), entrevistas, podcasts hablados | **Sí** (default) | `stt reunion.m4a` |
| Canciones, música con letra, karaoke | **No** (`--no-vad`) | `stt cancion.wav -l uk --no-vad` |

En música el VAD suele tirar casi todo el audio (solo quedan 1–2 líneas). Con `--no-vad` también se evita condicionar en el texto previo, que en canciones produce alucinaciones típicas (“субтитры…”, “thanks for watching”, etc.).

## Separar voces (opcional)

faster-whisper no distingue quién habla. Para una entrevista o un podcast se puede añadir, aparte, el modelo local `pyannote/speaker-diarization-community-1`. Marca turnos (`Hablante 1`, `Hablante 2`). No adivina el nombre real.

No viene instalado. Ocupa unos **6 GB** de disco (PyTorch de CPU y el modelo) y hace falta una computadora con **al menos 12 GB** de memoria. La transcripción y la separación corren una después de la otra.

Al instalar (`Instalar.bat` o `stt configurar`) el programa escribe un dictamen: si **este** equipo puede instalarlo o no. Si no puede, la transcripción normal no cambia.

```bash
stt voces                         # dictamen y, si cabe, instalación
stt entrevista.m4a --speakers 2
stt entrevista.m4a --speakers 2 --names "Ana,Luis"
stt entrevista.m4a --speakers     # estima cuántas personas hay
```

`--names` sigue el orden en que empiezan a hablar. En el menú (`stt` → archivo local) también pregunta; la respuesta por defecto es no. Arrastrar el audio al icono **Transcribir** no separa voces.

La primera descarga del modelo pide una cuenta de Hugging Face, aceptar las condiciones en [speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) y un token de lectura. Se guarda en `config/hf_token` (no se sube a git). Después el audio no sale de la computadora.

En Markdown y Word cada turno queda como `**Ana:** texto`. En JSON, el segmento trae `speaker`. Si una frase junta a dos personas, se asigna a quien más tiempo ocupó ese tramo.

```bash
# Reunión / podcast hablado (VAD activado)
stt ~/Downloads/zoom-call.m4a -l es -f md

# Canción en cualquier idioma
stt ~/Music/track.wav -l auto --no-vad
stt ~/Music/track.wav -l uk --no-vad -f txt,srt -t
```

### YouTube (video, varias URLs o playlist)

Primero intenta captions del video; si no hay, usa Whisper.

```bash
stt "https://www.youtube.com/watch?v=…"
stt youtube "https://youtu.be/…" -f txt,srt
stt "https://youtu.be/…" "https://youtu.be/…" "https://youtu.be/…"
stt "https://…" --whisper           # fuerza Whisper (ignora captions)
stt "https://…" --with-most-rated-comments      # top 10 comentarios (default)
stt "https://…" --with-most-rated-comments 25   # top N configurable
stt "https://…" --cookies-from-browser chrome   # anti-bot (playlist larga)
stt "https://…" --cookies-from-browser safari
stt "https://youtu.be/…" "https://youtu.be/…" --separate
```

Varias URLs, o una playlist, se guardan en **un mismo archivo**: cada video va en su apartado, con su título. `--separate` deja un archivo por video, como antes. En el menú, con más de un video, pregunta y el default es el archivo único.

Entre un video y el siguiente hay una pausa de unos 5 segundos, para no disparar el *too many requests* de YouTube. Si aun así responde eso, espera (30s, luego 60s, luego 120s) y reintenta esa lectura. Si insiste, o si bloquea la IP, detiene la tanda y guarda lo que ya iba. Un video suelto no espera.

Si el enlace trae video y playlist, el menú pregunta qué procesar.  
Con `--with-most-rated-comments`, los comentarios top siguen en un archivo por video (`*-comments.md`), aunque la transcripción vaya junta.

En el archivo combinado, Markdown, texto y Word conservan las marcas de tiempo de cada video. SRT y VTT los ponen uno detrás de otro (cada video empieza con un cue de su título) para que no se pisen. El JSON trae `title` y `videos`, no la lista plana de un solo video.

Si tras varios videos YouTube responde *Sign in to confirm you're not a bot*, usa `--cookies-from-browser` (sesión abierta en ese navegador) o `--cookies archivo.txt`.

## Formatos de salida

| Formato | Descripción |
|---------|-------------|
| `txt`   | Texto plano en párrafos (apto para Word: sin salto por cada frase) |
| `md`    | Markdown con párrafos por pausas |
| `docx`  | Documento Microsoft Word (abre directo en Word) |
| `srt`   | Subtítulos SubRip |
| `vtt`   | WebVTT |
| `json`  | Segmentos con `start` / `end` / `text` |

Varios a la vez: `-f md,srt,json` o `-f docx`.  
`-t` / `--timestamps` añade marcas de tiempo donde aplique; `--no-timestamps` las omite.

En macOS el archivo por defecto es Markdown. En Windows, el instalador deja Word. En los dos se cambia con `-f docx`, `-f md` o `stt configurar`.

Salida por defecto en los dos sistemas: la carpeta Descargas (`~/Downloads`).

### Rendimiento y puntuación

Los valores por defecto (`medium`, `beam_size` 2, secuencial, `device` auto, `condition_on_previous_text` true) salen de comparar modelos y opciones en dos audios en español: 5 min de un monólogo grabado y 10 min de una reunión de Zoom con varias voces.

| Opción (5 min de monólogo) | GPU Apple M3 Max | CPU (8 hilos) | Palabras | Signos de puntuación |
|---|---|---|---|---|
| **`medium`, beam 2 (por defecto)** | **16 s** | **~45 s** | 601 | 55 |
| `medium`, beam 1 | 13 s | 36 s | 600 | 56 |
| `large-v3`, beam 5 (sin condicionar, el modo anterior) | 25 s | 86 s | 603 | 16 |

Lo que se encontró:

- **`large-v3` no es mejor aquí.** Sin condicionar en el texto previo se salta tramos enteros en reuniones (en el Zoom, 4 de 20 ventanas de 30 s quedaron casi vacías) y apenas puntúa. Condicionado, repitió una frase en bucle. `medium` no tuvo ninguno de los dos problemas y tarda menos de la mitad.
- **Sin prompt, Whisper casi no puntúa** (0 signos en 5 min). Por eso, con `language: auto`, `stt` detecta el idioma primero y, si es español, le da a Whisper la guía de puntuación.
- **`condition_on_previous_text`** hace que cada ventana conserve la puntuación de la anterior (de 29 a 55 signos en el monólogo). Si alguna vez ve líneas repetidas en bucle, póngalo en `false`.
- **Lotes (`batch_size` > 0):** más rápidos, pero pierden finales de frase sin aviso. Ver Configuración.

En CPU (p. ej. i5 + 16 GB) un audio de ~2 h con `medium` puede tardar **cerca de la duración del audio** (a veces más): es esperado. Con GPU (Apple o NVIDIA) va varias veces más rápido.

| Ajuste | Efecto |
|--------|--------|
| `model`: `small` | Más rápido, algo menos calidad/puntuación (el instalador lo elige con menos de 12 GB de memoria) |
| `model`: `medium` | Predeterminado: el mejor equilibrio medido |
| `model`: `large-v3` | Más lento; en reuniones puede saltarse tramos |
| `beam_size`: `1` | ~20 % más rápido que 2, casi igual calidad |
| `beam_size`: `2` | Predeterminado |
| `beam_size`: `5` | Más lento, sin mejora medible con `medium` |
| `batch_size`: `0` | Predeterminado: secuencial, no se salta frases |
| `batch_size`: `8` | Lotes (habla + VAD): ~1.5× más rápido, pero puede perder finales de frase (más con `language: es`) |
| `device`: `auto` | GPU de Apple (MPS) o NVIDIA (CUDA) si existe, si no CPU; en un M3 Max, ~3× más rápido |
| `condition_on_previous_text`: `true` | Predeterminado: mejor puntuación; `false` si aparecen bucles |
| `language`: `es` | Igual de rápido que `auto`; útil si el audio mezcla idiomas |
| `vad_filter`: `true` | Salta silencios (recomendado en habla) |
| `--no-vad` | Canciones/música; sin lotes ni condicionar en lo previo |

## Podcast (texto → audio)

Genera un archivo de audio a partir de un guion `.md` con front matter YAML.

```bash
stt podcast guion.md
stt podcast guion.md -f m4a --rate 180
```

Formatos de audio: `m4a` (default), `mp3`, `wav`.

### Ejemplo de guion

```markdown
---
title: Mi episodio
language: es-MX
engine: say          # say (macOS) o edge (voces neuronales en línea)
pause: 0.4
voices:
  ANA: Paulina
  LUIS: Reed
---

**ANA:** Hola, bienvenidos al episodio de hoy.

**LUIS:** Gracias Ana. Empezamos con las noticias.
```

También acepta monólogo (`voice: Paulina`), `speakers:` / `speaker:` en el front matter, y etiquetas `[ANA]`, `ANA:` o `**ANA:**`.  
`[pausa]` / `[pause]` y encabezados cierran el turno actual.

| Motor   | Notas |
|---------|--------|
| `say`   | Voces de macOS. Por defecto: Paulina, Reed (variante del idioma del guion). |
| `edge`  | [edge-tts](https://github.com/rany2/edge-tts), requiere internet. Por defecto: `es-MX-DaliaNeural`, `es-MX-JorgeNeural`. |

## Flags globales

| Flag | Descripción |
|------|-------------|
| `-f`, `--format` | Formato(s) de salida (coma para varios) |
| `-t`, `--timestamps` | Incluir marcas de tiempo |
| `--no-timestamps` | Sin marcas de tiempo |
| `-m`, `--model` | Modelo Whisper (`tiny`, `medium`, `large-v3`, …) |
| `-l`, `--language` | Idioma (`es`, `en`, …) o `auto` |
| `-o`, `--output` | Carpeta de salida |
| `--minutes N` | Vista previa: solo los primeros N minutos (local) |
| `--whisper` | YouTube: forzar Whisper |
| `--with-most-rated-comments [N]` | YouTube: top N comentarios por likes (default 10; un archivo por video) |
| `--separate` | YouTube: un archivo por video. Sin esto, varias URLs o una playlist van en un mismo archivo |
| `--cookies-from-browser BROWSER` | YouTube: cookies del navegador (anti-bot) |
| `--cookies FILE` | YouTube: archivo Netscape de cookies |
| `--no-vad` | Desactiva VAD (mejor para canciones/música) |
| `--speakers [N]` | Separa quién habla (opcional). `N` = personas; sin `N`, lo estima |
| `--names "Ana,Luis"` | Nombres en el orden en que hablan. Solo con `--speakers` |
| `--rate N` | Podcast: palabras por minuto |

## Configuración

Archivo: `config/config.json`

```json
{
    "model": "medium",
    "language": "auto",
    "output": "~/Downloads",
    "formats": ["md"],
    "beam_size": 2,
    "vad_filter": true,
    "compute_type": "int8",
    "initial_prompt": "",
    "batch_size": 0,
    "device": "auto",
    "condition_on_previous_text": true
}
```

Las claves nuevas (`batch_size`, `device`, `condition_on_previous_text`) pueden faltar: toman los valores de arriba, así que un `config.json` viejo sigue sirviendo. Lo que sí conserva es su `model` y su `beam_size`; para pasar a los valores medidos, cámbielos a `medium` y `2`.

`initial_prompt` vacío: si el idioma es `es` (fijado, o detectado con `auto`), se usa una guía breve de puntuación. Sin ella Whisper casi no puntúa.  
`batch_size` 0 (predeterminado) transcribe en secuencial. Con > 0 usa lotes con VAD: va más rápido, pero cada trozo de ~30 s se decodifica una sola vez y, si el modelo termina antes, ese final se pierde sin aviso. En una prueba de 5 min se perdió ~10 % del texto con `language: es` y ~4 % con `auto`. Con `--no-vad` (canciones) siempre va en secuencial.  
`device`: `auto` (GPU de Apple o NVIDIA si existe, si no CPU), `mps`, `cuda` o `cpu`. MPS es experimental en CTranslate2 y CUDA necesita sus DLL en Windows; si la GPU falla al abrir el modelo o al empezar, `stt` repite en CPU.  
`condition_on_previous_text`: `true` conserva la puntuación entre ventanas de 30 s; `false` si aparecen líneas repetidas en bucle. Sin VAD siempre va apagado.

Editable también desde el menú (`stt` → opción 4). Los flags de CLI sobrescriben la sesión actual sin guardar.
