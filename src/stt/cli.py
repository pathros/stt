from __future__ import annotations

from pathlib import Path

from rich.prompt import Prompt

from stt.config import Config, save_config
from stt.utils import detect_audio, expand_path, safe_filename, human_duration
from stt.segment import (
    SUPPORTED_FORMATS,
    Segment,
    TranscriptPart,
    write_many,
    write_many_parts,
)
from stt.youtube import (
    parse_youtube_url,
    get_video_info,
    list_playlist,
    fetch_captions,
    fetch_top_comments,
    write_comments,
    download_audio,
    is_rate_limited,
    pause_between_youtube_requests,
    DownloadCancelled,
    YouTubeThrottled,
    VideoRef,
)
from stt.formatter import (
    banner,
    main_menu,
    section,
    show_config,
    console,
    info,
    warn,
    error,
)


def _ask_formats(cfg: Config) -> list[str]:
    """Pregunta formato(s) de salida mostrando las opciones posibles."""

    available = ", ".join(SUPPORTED_FORMATS)

    chosen = Prompt.ask(
        f"Formato(s) de salida ({available})",
        default=", ".join(cfg.formats),
    )

    return [f.strip() for f in chosen.split(",") if f.strip()]


def _parse_names(raw: str | None) -> list[str]:

    from stt.diarize import parse_names

    return parse_names(raw)


def _ask_speaker_count() -> tuple[int, list[str]] | None:
    """Pregunta cuántas personas y, si quiere, sus nombres."""

    raw = Prompt.ask(
        "¿Cuántas personas hablan? Enter para estimarlo (en una entrevista, 2)",
        default="",
    ).strip()

    if not raw:

        count = 0

    elif raw.isdigit() and 1 <= int(raw) <= 20:

        count = int(raw)

    else:

        error("Escriba un número entre 1 y 20, o Enter para estimarlo.")

        return None

    names = Prompt.ask(
        "Nombres en el orden en que empiezan a hablar, separados por coma. "
        "Enter deja Hablante 1, Hablante 2…",
        default="",
    )

    return count, _parse_names(names)


def _resolve_speakers(
    speakers: int | None,
    names: str | None,
    *,
    offer: bool,
) -> tuple[int | None, list[str]]:
    """None si esta corrida no separa voces."""

    import sys

    from stt.diarize import enable_speakers

    if speakers is None and offer:

        if Prompt.ask(
            "¿Separar quién habla? Es opcional y usa más memoria y disco",
            choices=["s", "n"],
            default="n",
        ) != "s":

            return None, []

        if not enable_speakers(interactive=True):

            warn("Se transcribe sin separar voces.")

            return None, []

        asked = _ask_speaker_count()

        if asked is None:

            warn("Se transcribe sin separar voces.")

            return None, []

        return asked

    if speakers is None:

        return None, []

    if speakers < 0 or speakers > 20:

        error("--speakers admite de 1 a 20, o sin número para estimarlo.")

        return None, []

    if not enable_speakers(interactive=sys.stdin.isatty()):

        warn("Se transcribe sin separar voces.")

        return None, []

    return speakers, _parse_names(names)


def _speaker_plan(count: int | None, names: list[str]):

    if count is None:

        return None

    from stt.diarize import DiarizePlan

    return DiarizePlan(
        num_speakers=None if count == 0 else count,
        names=names,
    )


def run_menu(cfg: Config, *, separate: bool = False) -> None:
    """Modo guiado: muestra el menú y despacha la opción elegida."""

    banner()

    while True:

        print()

        main_menu()

        print()

        choice = Prompt.ask(
            ">",
            choices=["1", "2", "3", "4", "5"],
            show_choices=False,
        )

        if choice == "1":

            handle_local(cfg)

        elif choice == "2":

            handle_youtube(cfg, separate=separate)

        elif choice == "3":

            handle_podcast(cfg)

        elif choice == "4":

            handle_config(cfg)

        elif choice == "5":

            console.print("[dim]Hasta luego.[/dim]")

            return


def handle_local(
    cfg: Config,
    path: str | None = None,
    formats: list[str] | None = None,
    timestamps: bool | None = None,
    minutes: float | None = None,
    speakers: int | None = None,
    names: str | None = None,
    paths: list[str] | None = None,
) -> None:
    """Transcribe uno o varios archivos locales con faster-whisper.

    Varias rutas → un archivo de salida por audio (mismo modelo y flags).
    """

    section("Archivo local")

    # Si ya llegaron rutas (comando o acceso directo), no se pregunta nada:
    # se usan la carpeta y el formato guardados en la configuración.
    from_shortcut = path is not None or paths is not None

    if paths is not None:

        raw_paths = list(paths)

    elif path is not None:

        raw_paths = [path]

    else:

        raw_paths = [Prompt.ask("Ruta del archivo").strip()]

    if formats is None:

        if from_shortcut:

            formats = list(cfg.formats) or ["docx"]

        else:

            formats = _ask_formats(cfg)

    if timestamps is None:

        if from_shortcut:

            timestamps = False

        else:

            timestamps = Prompt.ask(
                "¿Incluir marcas de tiempo?",
                choices=["s", "n"],
                default="n",
            ) == "s"

    invalid = [f for f in formats if f.lstrip(".").lower() not in SUPPORTED_FORMATS]

    if invalid:

        error(f"Formato(s) no soportado(s): {', '.join(invalid)}")

        return

    audios: list = []

    for raw in raw_paths:

        audio = expand_path(raw)

        if not audio.exists():

            error(f"El archivo no existe: {audio}")

            continue

        if not detect_audio(audio):

            warn(f"La extensión no parece de audio/vídeo soportado: {audio.name}")

        audios.append(audio)

    if not audios:

        return

    # Dispositivo y precisión los informa transcriber al cargar el modelo:
    # con device "auto" puede ser MPS (float16) o caer a CPU si la GPU falla.
    info(f"Modelo: {cfg.model} · idioma: {cfg.language}")

    if cfg.language == "auto":

        info("El idioma se detecta solo a partir del audio.")

    if cfg.vad_filter and int(getattr(cfg, "batch_size", 0) or 0) > 0:

        info(f"Aceleración por lotes: batch_size={cfg.batch_size}")

    if not cfg.vad_filter:

        info("VAD desactivado (mejor para canciones/música).")

    if minutes:

        warn(f"Vista previa: solo los primeros {minutes:g} min.")

    if len(audios) > 1:

        info(f"{len(audios)} archivo(s) a transcribir (salida separada por cada uno).")

    speaker_count, speaker_names = _resolve_speakers(
        speakers,
        names,
        offer=not from_shortcut and speakers is None,
    )

    plan = _speaker_plan(speaker_count, speaker_names)

    for i, audio in enumerate(audios, start=1):

        if len(audios) > 1:

            console.print(f"[cyan]▶[/cyan] [{i}/{len(audios)}] {audio.name}")

        else:

            info(f"Archivo: {audio}")

        try:

            _run_whisper(
                cfg,
                audio,
                formats,
                timestamps,
                stem=safe_filename(audio.stem),
                title=audio.stem,
                minutes=minutes,
                diarize_plan=plan,
            )

        except Exception as exc:  # noqa: BLE001

            error(f"Error con «{audio.name}»: {exc}")


def _run_whisper(
    cfg: Config,
    audio: Path,
    formats: list[str],
    timestamps: bool,
    stem: str,
    title: str,
    minutes: float | None = None,
    diarize_plan=None,
    write: bool = True,
) -> list[Segment] | None:
    """Transcribe un archivo de audio con faster-whisper y escribe la salida."""

    from stt.transcriber import transcribe
    from stt.progress import transcription_progress

    print()

    turns = None

    if diarize_plan is not None:

        from stt.diarize import DiarizeError, diarize_audio

        info(
            "Separando voces antes de transcribir. "
            "En una hora de audio puede tardar un buen rato."
        )

        try:

            turns = diarize_audio(
                audio,
                num_speakers=diarize_plan.num_speakers,
                minutes=minutes,
            )

        except DiarizeError as exc:

            warn(str(exc))

            warn("Se sigue con la transcripción, sin separar voces.")

            turns = None

        else:

            if not turns:

                warn("No se distinguieron cambios de voz. Se guarda el texto seguido.")

                turns = None

            else:

                info(f"Tramos de voz: {len(turns)}. Ahora se transcribe el texto.")

    try:

        with console.status(
            "[cyan]Cargando modelo y analizando audio… "
            "(la 1ª vez descarga el modelo)[/cyan]",
            spinner="dots",
        ):

            tinfo, seg_iter = transcribe(audio, cfg, minutes=minutes)

    except Exception as exc:  # noqa: BLE001

        error(f"No se pudo iniciar la transcripción: {exc}")

        return

    detected = getattr(tinfo, "language", None)

    total = getattr(tinfo, "duration", 0.0) or 0.0

    if minutes:

        total = min(total, float(minutes) * 60)

    console.print(
        f"[dim]Duración: {human_duration(total)} · "
        f"idioma detectado: {detected}[/dim]"
    )

    segments = []

    with transcription_progress(total) as update:

        for seg in seg_iter:

            segments.append(seg)

            update(seg.end, seg.text)

    if not segments:

        warn("No se obtuvo texto (¿audio en silencio o VAD muy agresivo?).")

        return

    if turns:

        from stt.diarize import apply_names, assign_speakers

        assign_speakers(segments, turns)

        labels, note = apply_names(segments, diarize_plan.names)

        if labels:

            info("Voces: " + ", ".join(labels))

        if note:

            warn(note)

    if write:

        paths = write_many(
            segments,
            cfg.output,
            stem,
            formats,
            timestamps=timestamps,
            title=title,
        )

        print()

        for p in paths:

            info(f"Guardado → {p}")

    return segments


def _caption_languages(cfg: Config) -> list[str]:
    """Orden de preferencia de idioma para los captions."""

    langs: list[str] = []

    if cfg.language and cfg.language != "auto":

        langs.append(cfg.language)

    for fallback in ("es", "es-MX", "es-419", "en"):

        if fallback not in langs:

            langs.append(fallback)

    return langs


def _resolve_url(url: str) -> tuple[list[VideoRef], str | None]:
    """Videos de una URL y, si es playlist, el título de la lista."""

    import sys

    parsed = parse_youtube_url(url)

    if parsed.playlist_id and parsed.video_id:

        if sys.stdin.isatty():

            choice = Prompt.ask(
                "El enlace tiene un video y una playlist. ¿Qué transcribo?",
                choices=["v", "p"],
                default="v",
            )

        else:

            choice = "v"

        if choice == "p":

            title, videos = list_playlist(parsed.playlist_id)

            return videos, title

        return [get_video_info(parsed.video_id)], None

    if parsed.playlist_id:

        title, videos = list_playlist(parsed.playlist_id)

        return videos, title

    if parsed.video_id:

        return [get_video_info(parsed.video_id)], None

    return [get_video_info(url)], None


def _gather_videos(urls: list[str]) -> tuple[list[VideoRef], str | None]:
    """Junta las URLs en orden, sin repetir un video.

    El título sugerido es el de la playlist cuando toda la tanda sale de
    una sola lista; si no, el primer video y cuántos más hay.
    """

    videos: list[VideoRef] = []

    seen: set[str] = set()

    playlist_title: str | None = None

    playlist_sources = 0

    loose_videos = 0

    for index, url in enumerate(urls):

        if index:

            pause_between_youtube_requests()

        try:

            batch, title = _resolve_url(url)

        except YouTubeThrottled as exc:

            error(str(exc))

            warn("No leo más enlaces. Sigo con los que ya se abrieron.")

            break

        except Exception as exc:  # noqa: BLE001

            error(f"No se pudo leer la URL: {exc}")

            continue

        if title:

            playlist_sources += 1

            playlist_title = title

        else:

            loose_videos += len(batch)

        for video in batch:

            if video.id in seen:

                continue

            seen.add(video.id)

            videos.append(video)

    if playlist_sources == 1 and loose_videos == 0 and playlist_title:

        suggested = playlist_title

    elif len(videos) > 1:

        suffix = f" y {len(videos) - 1} más"

        base = videos[0].title.strip() or "Transcripción"

        if len(base) + len(suffix) > 110:

            base = base[: 110 - len(suffix)].rstrip()

        suggested = base + suffix

    elif videos:

        suggested = videos[0].title

    else:

        suggested = None

    return videos, suggested


def _split_youtube_urls(text: str) -> list[str]:

    return [part for part in text.split() if part]


def _whisper_youtube(
    cfg: Config,
    video: VideoRef,
    formats: list[str],
    timestamps: bool,
    cookies_from_browser: str | None = None,
    cookies_file: str | None = None,
    diarize_plan=None,
    write: bool = True,
) -> list[Segment] | None:
    """Descarga el audio del video y lo transcribe con faster-whisper."""

    import shutil
    import tempfile

    from stt.progress import youtube_download_progress

    tmp = Path(tempfile.mkdtemp(prefix="stt_yt_"))

    try:

        try:

            with youtube_download_progress() as dl:

                audio = download_audio(
                    video.url,
                    tmp,
                    on_progress=dl.on_progress,
                    should_cancel=dl.should_cancel,
                    cookies_from_browser=cookies_from_browser,
                    cookies_file=cookies_file,
                )

        except DownloadCancelled:

            warn("Descarga cancelada.")

            return None

        except YouTubeThrottled:

            raise

        except Exception as exc:  # noqa: BLE001

            if is_rate_limited(exc):

                raise YouTubeThrottled(
                    "YouTube rechazó la descarga: demasiadas peticiones. "
                    "Paro la tanda. Espera unos minutos antes de continuar."
                ) from exc

            msg = str(exc)

            lower = msg.lower()

            if "not a bot" in lower or "sign in" in lower:

                error(
                    "YouTube pide autenticación (anti-bot). "
                    "Abre youtube.com en tu navegador (sesión iniciada) y "
                    "reintenta con --cookies-from-browser chrome "
                    "(o safari / firefox). Si el navegador está abierto y "
                    "falla al leer cookies, ciérralo un momento o usa "
                    "--cookies archivo.txt."
                )

            elif "403" in lower or "forbidden" in lower:

                error(
                    "YouTube rechazó la descarga del audio (HTTP 403). "
                    "Suele ser anti-bot del CDN; reintenta con "
                    "--cookies-from-browser, actualiza yt-dlp "
                    "(pip install -U yt-dlp) o prueba otra red/VPN."
                )

            elif "timed out" in lower or "timeout" in lower:

                error(
                    "Timeout al descargar el audio desde el CDN de YouTube "
                    "(googlevideo). Suele ser red/ISP o VPN; reintenta más "
                    "tarde o prueba otra red."
                )

            raise

        return _run_whisper(
            cfg,
            audio,
            formats,
            timestamps,
            stem=safe_filename(video.title),
            title=video.title,
            diarize_plan=diarize_plan,
            write=write,
        )

    finally:

        shutil.rmtree(tmp, ignore_errors=True)


def _save_top_comments(
    cfg: Config,
    video: VideoRef,
    n: int,
) -> None:
    """Descarga y guarda los n comentarios más votados del video."""

    with console.status(
        f"[cyan]Obteniendo los {n} comentarios más votados…[/cyan]",
        spinner="dots",
    ):

        comments = fetch_top_comments(video.id, n)

    path = write_comments(
        comments,
        cfg.output,
        safe_filename(video.title),
        video.title,
    )

    if comments:

        info(f"{len(comments)} comentario(s) más votados → {path}")

    else:

        warn(f"Sin comentarios disponibles → {path}")


def _process_video(
    cfg: Config,
    video: VideoRef,
    languages: list[str],
    formats: list[str],
    timestamps: bool,
    use_whisper: bool,
    most_rated_comments: int | None = None,
    cookies_from_browser: str | None = None,
    cookies_file: str | None = None,
    diarize_plan=None,
    write: bool = True,
) -> list[Segment] | None:
    """Transcribe un video: captions primero, Whisper como respaldo (o forzado).

    Con ``write=False`` no guarda el archivo de este video: devuelve el
    texto para unirlo con los demás.
    """

    console.print(f"[cyan]▶[/cyan] {video.title}")

    if diarize_plan is not None and not use_whisper:

        warn("Para separar voces se transcribe el audio. No se usan los captions.")

        use_whisper = True

    segments: list[Segment] | None = None

    if not use_whisper:

        result = fetch_captions(video.id, languages)

        if result is not None:

            segments, lang, generated = result

            origen = "auto-generados" if generated else "manuales"

            if write:

                paths = write_many(
                    segments,
                    cfg.output,
                    safe_filename(video.title),
                    formats,
                    timestamps=timestamps,
                    title=video.title,
                )

                for p in paths:

                    info(f"Captions {origen} ({lang}) → {p}")

            else:

                info(f"Captions {origen} ({lang})")

        else:

            warn("Sin captions disponibles; usando Whisper como respaldo…")

    if segments is None:

        segments = _whisper_youtube(
            cfg,
            video,
            formats,
            timestamps,
            cookies_from_browser=cookies_from_browser,
            cookies_file=cookies_file,
            diarize_plan=diarize_plan,
            write=write,
        )

    if most_rated_comments is not None:

        _save_top_comments(cfg, video, most_rated_comments)

    return segments


def handle_youtube(
    cfg: Config,
    url: str | list[str] | None = None,
    formats: list[str] | None = None,
    timestamps: bool | None = None,
    use_whisper: bool = False,
    most_rated_comments: int | None = None,
    cookies_from_browser: str | None = None,
    cookies_file: str | None = None,
    speakers: int | None = None,
    names: str | None = None,
    separate: bool = False,
) -> None:
    """Ingesta desde una o varias URLs de YouTube (video o playlist).

    Varios videos o una playlist se guardan en un mismo archivo, salvo
    que ``separate`` pida un archivo por video.
    """

    section("YouTube")

    from_menu = url is None

    if url is None:

        raw = Prompt.ask(
            "YouTube URL (varias separadas por espacio)"
        ).strip()

        urls = _split_youtube_urls(raw)

    elif isinstance(url, str):

        urls = _split_youtube_urls(url)

    else:

        urls = [item.strip() for item in url if item and item.strip()]

    if not urls:

        error("No se proporcionó una URL.")

        return

    videos, suggested_title = _gather_videos(urls)

    if not videos:

        error("No se encontraron videos en el enlace.")

        return

    if formats is None:

        formats = _ask_formats(cfg)

    if timestamps is None:

        timestamps = Prompt.ask(
            "¿Incluir marcas de tiempo?",
            choices=["s", "n"],
            default="n",
        ) == "s"

    invalid = [f for f in formats if f.lstrip(".").lower() not in SUPPORTED_FORMATS]

    if invalid:

        error(f"Formato(s) no soportado(s): {', '.join(invalid)}")

        return

    if most_rated_comments is not None and most_rated_comments <= 0:

        error("--with-most-rated-comments requiere un entero positivo.")

        return

    if cookies_from_browser and cookies_file:

        error("Usa solo una de: --cookies-from-browser o --cookies.")

        return

    info(f"{len(videos)} video(s) a procesar.")

    one_file = len(videos) > 1 and not separate

    if len(videos) > 1 and from_menu and not separate:

        one_file = Prompt.ask(
            "Varios videos. ¿Un mismo archivo o uno por video?",
            choices=["mismo", "separado"],
            default="mismo",
        ) == "mismo"

    if len(videos) > 1:

        if one_file:

            note = "Se guardarán en un mismo archivo."

            if not from_menu:

                note += " Para uno por video: --separate."

            info(note)

        else:

            info("Se guardará un archivo por video.")

    if use_whisper:

        warn("Modo Whisper forzado: se ignoran los captions de YouTube.")

    if cookies_from_browser:

        info(f"Cookies del navegador: {cookies_from_browser}")

    elif cookies_file:

        info(f"Cookies desde archivo: {cookies_file}")

    if most_rated_comments is not None:

        info(
            f"También se guardarán los {most_rated_comments} "
            "comentarios más votados de cada video."
        )

    languages = _caption_languages(cfg)

    speaker_count, speaker_names = _resolve_speakers(
        speakers,
        names,
        offer=from_menu and speakers is None,
    )

    plan = _speaker_plan(speaker_count, speaker_names)

    print()

    parts: list[TranscriptPart] = []

    for index, video in enumerate(videos):

        if index:

            pause_between_youtube_requests()

        try:

            segments = _process_video(
                cfg,
                video,
                languages,
                formats,
                timestamps,
                use_whisper,
                most_rated_comments=most_rated_comments,
                cookies_from_browser=cookies_from_browser,
                cookies_file=cookies_file,
                diarize_plan=plan,
                write=not one_file,
            )

        except YouTubeThrottled as exc:

            error(str(exc))

            warn(
                "No sigo con los videos que faltan. "
                "Lo que ya se transcribió se conserva."
            )

            break

        except Exception as exc:  # noqa: BLE001

            error(f"Error con «{video.title}»: {exc}")

            continue

        if not one_file or not segments:

            if one_file and not segments:

                warn(f"Sin texto para «{video.title}»; no entra en el archivo.")

            continue

        parts.append(
            TranscriptPart(
                title=f"{len(parts) + 1}. {video.title}",
                segments=segments,
                url=video.url,
            )
        )

    if not one_file:

        return

    if not parts:

        error("No quedó texto para guardar.")

        return

    title = suggested_title or "Transcripción"

    paths = write_many_parts(
        parts,
        cfg.output,
        safe_filename(title),
        formats,
        timestamps=bool(timestamps),
        title=title,
    )

    print()

    for path in paths:

        info(f"Guardado → {path}")


def _apply_voice(script, label: str, voice: str) -> None:
    """Fija la voz resuelta para una etiqueta en el guion y sus turnos."""

    script.voices[label] = voice

    for turn in script.turns:

        if turn.label == label:

            turn.voice = voice


def _resolve_say_voices(script) -> None:
    """Resuelve voces del motor say a su variante en el idioma del guion.

    Las voces multilingües (Reed, Eddy…) se leen en inglés si se pasan solo
    como "Reed"; hay que usar "Reed (Español (México))".
    """

    from stt.podcast import resolve_voice, DEFAULT_VOICES

    for label, voice in list(script.voices.items()):

        resolved = resolve_voice(voice, script.language)

        if resolved is None:

            resolved = resolve_voice(DEFAULT_VOICES[0], script.language) or DEFAULT_VOICES[0]

            warn(f"Voz «{voice}» no encontrada; uso «{resolved}» para {label}.")

        elif resolved != voice:

            warn(f"{label}: «{voice}» → «{resolved}» (variante en {script.language})")

        _apply_voice(script, label, resolved)


def _resolve_edge_voices(script) -> None:
    """Valida las voces neuronales de edge-tts (p. ej. es-MX-JorgeNeural)."""

    from stt.podcast import edge_voices, DEFAULT_EDGE_VOICES

    installed = edge_voices()

    default = DEFAULT_EDGE_VOICES[0]

    for label, voice in list(script.voices.items()):

        chosen = voice

        if installed and voice not in installed:

            warn(f"Voz edge «{voice}» no válida; uso «{default}» para {label}.")

            chosen = default

        _apply_voice(script, label, chosen)


def handle_podcast(
    cfg: Config,
    path: str | None = None,
    audio_format: str | None = None,
    rate: int | None = None,
) -> None:
    """Genera un podcast de audio a partir de un guion .md."""

    from stt.podcast import parse_script, synthesize, AUDIO_CODECS

    section("Podcast")

    if path is None:

        path = Prompt.ask("Ruta del guion (.md)").strip()

    script_path = expand_path(path)

    if not script_path.exists():

        error(f"El guion no existe: {script_path}")

        return

    try:

        script = parse_script(script_path)

    except Exception as exc:  # noqa: BLE001

        error(f"No se pudo leer el guion: {exc}")

        return

    if not script.turns:

        error(
            "El guion no tiene turnos de habla. Usa el formato "
            "'**ETIQUETA:** texto' y declara las voces en el front matter."
        )

        return

    fmt = (audio_format or "m4a").lower().lstrip(".")

    if fmt not in AUDIO_CODECS:

        error(f"Formato de audio no soportado: {fmt} (usa m4a, mp3 o wav)")

        return

    if script.engine == "edge":

        _resolve_edge_voices(script)

    else:

        _resolve_say_voices(script)

    info(f"Motor: {script.engine}")

    info(f"Título: {script.title}")

    info(f"Turnos: {len(script.turns)} · voces: " +
         ", ".join(f"{k}={v}" for k, v in script.voices.items()))

    print()

    try:

        with console.status(
            "[cyan]Sintetizando voces y uniendo el audio…[/cyan]",
            spinner="dots",
        ):

            out_path = synthesize(script, cfg.output, fmt=fmt, rate=rate)

    except Exception as exc:  # noqa: BLE001

        error(f"No se pudo generar el podcast: {exc}")

        return

    info(f"Podcast generado → {out_path}")


def handle_config(cfg: Config) -> None:
    """Muestra y permite editar la configuración."""

    section("Configuración")

    show_config(cfg)

    from stt.hardware import diarization_verdict, format_diarization_verdict

    print()

    print(format_diarization_verdict(diarization_verdict()))

    if Prompt.ask(
        "¿Editar configuración?",
        choices=["s", "n"],
        default="n",
    ) == "n":

        return

    cfg.model = Prompt.ask("Modelo", default=cfg.model)

    cfg.language = Prompt.ask("Idioma", default=cfg.language)

    cfg.output = expand_path(
        Prompt.ask("Carpeta de salida", default=str(cfg.output))
    )

    formats = Prompt.ask(
        f"Formatos ({', '.join(SUPPORTED_FORMATS)}; separados por coma)",
        default=", ".join(cfg.formats),
    )

    cfg.formats = [f.strip() for f in formats.split(",") if f.strip()]

    save_config(cfg)

    info("Configuración guardada.")


