from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from stt.segment import Segment


DEFAULT_MOST_RATED_COMMENTS = 10

# Entre un video y el siguiente. YouTube responde 429 si las peticiones van pegadas.
BATCH_PAUSE_SECONDS = 5.0

# Tras "too many requests": esperar y reintentar. Si insiste, se detiene la tanda.
THROTTLE_BACKOFF_SECONDS = (30, 60, 120)


class YouTubeThrottled(Exception):
    """YouTube pidió parar: demasiadas peticiones seguidas."""


def is_rate_limited(exc: BaseException) -> bool:
    """True si el fallo es un 429 o un bloqueo por exceso de peticiones."""

    if isinstance(exc, YouTubeThrottled):

        return True

    if type(exc).__name__ in {"RequestBlocked", "IpBlocked"}:

        return True

    text = " ".join(str(exc).lower().split())

    return (
        "too many requests" in text
        or "http error 429" in text
        or "status code is 429" in text
        or "rate limit" in text
    )


def _is_ip_block(exc: BaseException) -> bool:
    """Bloqueo de IP: reintentar enseguida lo empeora."""

    if type(exc).__name__ in {"RequestBlocked", "IpBlocked"}:

        return True

    return "blocking requests from your ip" in str(exc).lower()


def pause_between_youtube_requests() -> None:
    """Deja pasar unos segundos entre videos o URLs de la misma tanda."""

    import random
    import time

    from stt.formatter import console

    delay = BATCH_PAUSE_SECONDS + random.uniform(0, 2)

    console.print(
        f"[dim]Pausa de {round(delay)}s para no saturar YouTube…[/dim]"
    )

    time.sleep(delay)


def call_youtube(action, what: str):
    """Ejecuta ``action``. Ante un 429 espera y reintenta; si insiste, para.

    Un bloqueo de IP no se reintenta: más peticiones lo alargan.
    """

    import time

    from stt.formatter import warn

    last: BaseException | None = None

    attempts = len(THROTTLE_BACKOFF_SECONDS) + 1

    for attempt in range(attempts):

        if attempt:

            wait = THROTTLE_BACKOFF_SECONDS[attempt - 1]

            warn(
                f"YouTube respondió demasiadas peticiones al {what}. "
                f"Espero {wait}s y reintento ({attempt}/{attempts - 1})…"
            )

            time.sleep(wait)

        try:

            return action()

        except YouTubeThrottled:

            raise

        except Exception as exc:

            if not is_rate_limited(exc):

                raise

            if _is_ip_block(exc):

                raise YouTubeThrottled(
                    "YouTube está bloqueando las peticiones desde esta red. "
                    "Paro aquí para no empeorarlo. Espera unos minutos y reintenta."
                ) from exc

            last = exc

    raise YouTubeThrottled(
        "YouTube sigue respondiendo demasiadas peticiones. "
        "Paro la tanda. Espera unos minutos antes de continuar."
    ) from last


@dataclass(slots=True)
class VideoRef:
    """Referencia mínima a un video de YouTube."""

    id: str

    title: str

    url: str


@dataclass(slots=True)
class ParsedUrl:
    """Resultado de analizar una URL de YouTube."""

    video_id: str | None

    playlist_id: str | None


@dataclass(slots=True)
class Comment:
    """Comentario de YouTube con su conteo de likes."""

    id: str

    author: str

    text: str

    like_count: int


def parse_youtube_url(url: str) -> ParsedUrl:
    """Extrae video_id y/o playlist_id de una URL de YouTube."""

    u = urlparse(url)

    qs = parse_qs(u.query)

    video_id = qs.get("v", [None])[0]

    playlist_id = qs.get("list", [None])[0]

    host = u.netloc.lower()

    if host.endswith("youtu.be"):

        video_id = u.path.lstrip("/") or video_id

    # En URLs de tipo /playlist solo importa la lista.
    if u.path.startswith("/playlist"):

        video_id = None

    return ParsedUrl(video_id=video_id, playlist_id=playlist_id)


def watch_url(video_id: str) -> str:

    return f"https://www.youtube.com/watch?v={video_id}"


def parse_cookies_from_browser(spec: str) -> tuple:
    """Convierte ``chrome`` / ``safari`` / ``chrome:Default`` al tuple de yt-dlp."""

    import re

    from yt_dlp.cookies import SUPPORTED_BROWSERS

    text = (spec or "").strip()

    if not text:

        raise ValueError("Navegador vacío para --cookies-from-browser")

    mobj = re.fullmatch(
        r"""(?x)
            (?P<name>[^+:]+)
            (?:\s*\+\s*(?P<keyring>[^:]+))?
            (?:\s*:\s*(?!:)(?P<profile>.+?))?
            (?:\s*::\s*(?P<container>.+))?
        """,
        text,
    )

    if mobj is None:

        raise ValueError(
            f"Valor inválido para --cookies-from-browser: {spec!r} "
            "(ej. chrome, safari, firefox, chrome:Default)"
        )

    browser_name, keyring, profile, container = mobj.group(
        "name", "keyring", "profile", "container"
    )

    browser_name = browser_name.lower()

    if browser_name not in SUPPORTED_BROWSERS:

        supported = ", ".join(sorted(SUPPORTED_BROWSERS))

        raise ValueError(
            f"Navegador no soportado: {browser_name!r}. Usa: {supported}"
        )

    if keyring is not None:

        keyring = keyring.upper()

    return (browser_name, profile, keyring, container)


def _cookie_opts(
    cookies_from_browser: str | None = None,
    cookies_file: str | Path | None = None,
) -> dict:
    """Opciones yt-dlp para autenticar con cookies del navegador o archivo."""

    opts: dict = {}

    if cookies_file:

        opts["cookiefile"] = str(Path(cookies_file).expanduser())

    if cookies_from_browser:

        opts["cookiesfrombrowser"] = parse_cookies_from_browser(
            cookies_from_browser
        )

    return opts


def get_video_info(url_or_id: str) -> VideoRef:
    """Obtiene id y título de un solo video (metadata, sin descarga)."""

    from yt_dlp import YoutubeDL

    url = url_or_id

    if "://" not in url_or_id:

        url = watch_url(url_or_id)

    opts = {"quiet": True, "no_warnings": True, "skip_download": True}

    def _read() -> VideoRef:

        with YoutubeDL(opts) as ydl:

            info = ydl.extract_info(url, download=False)

        return VideoRef(
            id=info["id"],
            title=info.get("title", info["id"]),
            url=watch_url(info["id"]),
        )

    return call_youtube(_read, "leer el video")


def list_playlist(playlist_id: str) -> tuple[str, list[VideoRef]]:
    """Enumera los videos de una playlist (rápido, sin descargar).

    Devuelve el título de la lista y los videos, en el orden de YouTube.
    """

    from yt_dlp import YoutubeDL

    url = f"https://www.youtube.com/playlist?list={playlist_id}"

    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
    }

    def _read():

        with YoutubeDL(opts) as ydl:

            return ydl.extract_info(url, download=False)

    info = call_youtube(_read, "leer la playlist")

    videos: list[VideoRef] = []

    for entry in info.get("entries") or []:

        if not entry:

            continue

        vid = entry.get("id")

        if not vid:

            continue

        videos.append(
            VideoRef(
                id=vid,
                title=entry.get("title") or vid,
                url=watch_url(vid),
            )
        )

    title = (info.get("title") or "").strip() or playlist_id

    return title, videos


def _read_captions(
    video_id: str,
    languages: list[str],
) -> tuple[list[Segment], str, bool] | None:
    """Una lectura de captions. El 429 se propaga para que se reintente arriba."""

    from youtube_transcript_api import (
        YouTubeTranscriptApi,
        YouTubeTranscriptApiException,
    )
    from youtube_transcript_api import NoTranscriptFound

    api = YouTubeTranscriptApi()

    try:

        listing = api.list(video_id)

    except YouTubeTranscriptApiException as exc:

        if is_rate_limited(exc):

            raise

        return None

    try:

        transcript = listing.find_transcript(languages)

    except NoTranscriptFound:

        transcript = next(iter(listing), None)

        if transcript is None:

            return None

    try:

        raw = transcript.fetch().to_raw_data()

    except YouTubeTranscriptApiException as exc:

        if is_rate_limited(exc):

            raise

        return None

    segments = [
        Segment(
            start=float(d["start"]),
            end=float(d["start"]) + float(d.get("duration", 0.0)),
            text=d["text"],
        )
        for d in raw
    ]

    return segments, transcript.language_code, transcript.is_generated


def fetch_captions(
    video_id: str,
    languages: list[str],
) -> tuple[list[Segment], str, bool] | None:
    """Extrae los captions ya existentes del video (el botón "Mostrar transcripción").

    Devuelve (segmentos, idioma, es_autogenerado) o None si no hay captions.
    Si YouTube pide espera, reintenta y, si insiste, lanza ``YouTubeThrottled``.
    """

    return call_youtube(
        lambda: _read_captions(video_id, languages),
        "leer los captions",
    )


class DownloadCancelled(Exception):
    """El usuario canceló la descarga de audio de YouTube."""


def download_audio(
    url: str,
    out_dir: Path,
    *,
    on_progress=None,
    should_cancel=None,
    cookies_from_browser: str | None = None,
    cookies_file: str | Path | None = None,
) -> Path:
    """Descarga el mejor audio del video y lo extrae a WAV con ffmpeg.

    Se usa como respaldo cuando el video no tiene captions y se
    transcribirá con faster-whisper (paso 2).

    ``on_progress`` recibe el dict del progress hook de yt-dlp.
    ``should_cancel`` se consulta tras metadata y en cada hook; si
    devuelve True se lanza ``DownloadCancelled``.

    ``cookies_from_browser`` / ``cookies_file`` mitigan el anti-bot
    de YouTube (``Sign in to confirm you're not a bot``).
    """

    from yt_dlp import YoutubeDL

    out_dir.mkdir(parents=True, exist_ok=True)

    def _check_cancel() -> None:

        if should_cancel is not None and should_cancel():

            raise DownloadCancelled("Descarga cancelada por el usuario.")

    def _hook(d: dict) -> None:

        _check_cancel()

        if on_progress is not None:

            on_progress(d)

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        # Preferir contenedores de audio estables; el CDN a veces
        # corta conexiones y conviene reintentar con más paciencia.
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
        "socket_timeout": 60,
        "retries": 15,
        "fragment_retries": 15,
        "file_access_retries": 5,
        "extractor_retries": 5,
        # node/bun suelen estar en el PATH; deno es el default de yt-dlp.
        "js_runtimes": {"node": {}, "bun": {}, "deno": {}},
        # android_vr (default actual) suele devolver URLs que caen en 403;
        # android/tv_embedded suelen funcionar sin cookies/PO token.
        "extractor_args": {
            "youtube": {
                "player_client": ["android", "tv_embedded"],
            }
        },
        "progress_hooks": [_hook],
        "retry_sleep_functions": {
            "http": lambda n: min(2 ** n, 30),
            "fragment": lambda n: min(2 ** n, 30),
            "extractor": lambda n: min(2 ** n, 20),
        },
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "wav",
            }
        ],
    }

    opts.update(
        _cookie_opts(
            cookies_from_browser=cookies_from_browser,
            cookies_file=cookies_file,
        )
    )

    with YoutubeDL(opts) as ydl:

        # Metadata primero: permite abortar con "x" antes del CDN.
        info = ydl.extract_info(url, download=False)

        _check_cancel()

        ydl.process_ie_result(info, download=True)

    return out_dir / f"{info['id']}.wav"


def fetch_top_comments(
    video_id: str,
    n: int = DEFAULT_MOST_RATED_COMMENTS,
) -> list[Comment]:
    """Obtiene los n comentarios raíz con más likes del video.

    Usa la ordenación «top» de YouTube vía yt-dlp y reordena por
    ``like_count``. Devuelve lista vacía si no hay comentarios o fallan.
    """

    if n <= 0:

        return []

    from yt_dlp import YoutubeDL

    # Pedimos un lote mayor que n: el «top» de YouTube no es solo likes.
    fetch_limit = max(n * 5, 50)

    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "getcomments": True,
        "extractor_args": {
            "youtube": {
                # max_comments, max_parents, max_replies
                "max_comments": [str(fetch_limit), str(fetch_limit), "0"],
                "comment_sort": ["top"],
            }
        },
    }

    def _read():

        with YoutubeDL(opts) as ydl:

            return ydl.extract_info(watch_url(video_id), download=False)

    try:

        info = call_youtube(_read, "leer los comentarios")

    except YouTubeThrottled:

        raise

    except Exception:  # noqa: BLE001

        return []

    comments: list[Comment] = []

    for raw in info.get("comments") or []:

        if not raw:

            continue

        parent = raw.get("parent")

        if parent not in (None, "root"):

            continue

        text = (raw.get("text") or "").strip()

        if not text:

            continue

        try:

            likes = int(raw.get("like_count") or 0)

        except (TypeError, ValueError):

            likes = 0

        comments.append(
            Comment(
                id=str(raw.get("id") or ""),
                author=(raw.get("author") or "Anónimo").strip() or "Anónimo",
                text=text,
                like_count=max(likes, 0),
            )
        )

    comments.sort(key=lambda c: c.like_count, reverse=True)

    return comments[:n]


def write_comments(
    comments: list[Comment],
    out_dir: Path,
    stem: str,
    title: str,
) -> Path:
    """Escribe los comentarios más votados en Markdown junto a la transcripción."""

    out_dir.mkdir(parents=True, exist_ok=True)

    path = out_dir / f"{stem}-comments.md"

    lines = [f"# Comentarios más votados — {title}", ""]

    if not comments:

        lines.append("_No se encontraron comentarios._")

        lines.append("")

    else:

        for i, comment in enumerate(comments, start=1):

            lines.append(
                f"## {i}. {comment.author} ({comment.like_count} likes)"
            )

            lines.append("")

            lines.append(comment.text)

            lines.append("")

    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf8")

    return path
