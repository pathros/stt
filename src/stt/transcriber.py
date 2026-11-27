from __future__ import annotations

import itertools
import os
from pathlib import Path
from typing import Iterator

from stt.segment import Segment


_MODEL_CACHE: dict[tuple[str, str, str, int], object] = {}

_DEVICE_LABEL = {"cpu": "CPU", "mps": "GPU de Apple (MPS)", "cuda": "GPU NVIDIA (CUDA)"}

# Marcas de agua / créditos que Whisper inventa con frecuencia en música.
_HALLUCINATION_PHRASES = (
    "субтитры сделал dimatorzok",
    "субтитры создавал dimatorzok",
    "субтитры сделал",
    "dimatorzok",
    "subtitles by",
    "thanks for watching",
    "thank you for watching",
    "please subscribe",
    "подписывайтесь",
)

_SAMPLE_RATE = 16_000


def _is_hallucination(text: str) -> bool:
    """Detecta frases típicas de alucinación de Whisper (créditos, outros)."""

    lowered = text.strip().lower()

    if not lowered:

        return True

    return any(phrase in lowered for phrase in _HALLUCINATION_PHRASES)


def _cpu_threads() -> int:
    """Hilos para CTranslate2.

    En CPUs híbridos (p. ej. i5-14500 con 20 lógicos) saturar todos suele
    ir peor que usar un tope razonable (~8).
    """

    n = os.cpu_count() or 4

    if n >= 12:

        return 8

    return max(4, n)


def _compat_audio_open() -> None:
    """PyAV 19 ya no acepta metadata_errors; faster-whisper 1.2.1 todavía lo manda."""

    import faster_whisper.audio as audio

    original = audio.av.open

    if getattr(original, "_stt_wrapped", False):

        return

    def open_compat(*args, **kwargs):

        kwargs.pop("metadata_errors", None)

        kwargs.pop("metadata_encoding", None)

        return original(*args, **kwargs)

    open_compat._stt_wrapped = True

    audio.av.open = open_compat


def _model_candidates(cfg) -> list[Path]:

    from stt.config import CONFIG_PATH

    found: list[Path] = []

    explicit = (getattr(cfg, "model_path", "") or "").strip()

    if explicit:

        found.append(Path(explicit).expanduser())

    env = os.environ.get("STT_MODEL_PATH", "").strip()

    if env:

        found.append(Path(env).expanduser())

    root = CONFIG_PATH.parents[1]

    found.append(root / "models" / cfg.model)

    return found


def _gpu_available(kind: str) -> bool:
    """True si CTranslate2 ve una GPU de ese tipo (``mps`` o ``cuda``)."""

    try:

        import ctranslate2

        count = getattr(ctranslate2, f"get_{kind}_device_count")

        return count() > 0

    except Exception:  # noqa: BLE001 — CTranslate2 viejo, sin driver o sin GPU

        return False


def _resolve_device(cfg) -> str:
    """Traduce ``device`` de config.json a lo que entiende CTranslate2.

    ``auto``: GPU de Apple (MPS) si existe, si no NVIDIA (CUDA), si no CPU.
    ``mps`` / ``cuda`` la piden explícita; ``cpu`` la evita.
    """

    wanted = (getattr(cfg, "device", "auto") or "auto").strip().lower()

    if wanted == "cpu":

        return "cpu"

    if wanted == "auto":

        for kind in ("mps", "cuda"):

            if _gpu_available(kind):

                return kind

        return "cpu"

    if wanted in ("mps", "cuda"):

        if _gpu_available(wanted):

            return wanted

        print(f"La {_DEVICE_LABEL[wanted]} no está disponible aquí; se usa CPU.")

        return "cpu"

    print(f'device "{wanted}" no se reconoce (use auto, mps, cuda o cpu); se usa CPU.')

    return "cpu"


def _compute_type_for(device: str, compute_type: str) -> str:
    """Precisión según el dispositivo, para ``compute_type`` int8 (el de CPU).

    MPS: CTranslate2 cambia int8 por float16 y lo avisa en cada carga;
    se pide float16 directo. CUDA: int8_float16, lo usual en GPU NVIDIA.
    """

    if compute_type.startswith("int8"):

        if device == "mps":

            return "float16"

        if device == "cuda":

            return "int8_float16"

    return compute_type


def _audited_model_dir(cfg) -> str:
    """Carpeta del modelo, comprobada contra los archivos de Systran."""

    from stt.model_audit import ensure_official_model

    _compat_audio_open()

    return str(ensure_official_model(cfg.model, _model_candidates(cfg)))


def _get_model(cfg, local: str, device: str | None = None):
    """Carga (y cachea) el modelo de faster-whisper ya auditado.

    ``device`` None = el de config.json (``auto`` → MPS o CUDA si hay
    GPU). Si la GPU no logra abrir el modelo, cae a CPU.
    Siempre con ``local_files_only``: no vuelve a bajar otra revisión.
    """

    from faster_whisper import WhisperModel

    threads = _cpu_threads()

    device = device or _resolve_device(cfg)

    compute_type = _compute_type_for(device, cfg.compute_type)

    key = (local, device, compute_type, threads)

    if key not in _MODEL_CACHE:

        try:

            _MODEL_CACHE[key] = WhisperModel(
                local,
                device=device,
                compute_type=compute_type,
                cpu_threads=threads,
                num_workers=1,
                local_files_only=True,
            )

        except Exception as exc:  # noqa: BLE001

            if device == "cpu":

                raise

            print(f"La {_DEVICE_LABEL[device]} no pudo abrir el modelo ({exc}); se usa CPU.")

            # Se guarda bajo la llave de la GPU para no reintentar en cada archivo.
            _MODEL_CACHE[key] = _get_model(cfg, local, device="cpu")

            return _MODEL_CACHE[key]

        print(f"Dispositivo: {_DEVICE_LABEL.get(device, device)} · {compute_type}")

    return _MODEL_CACHE[key]


def _peek(segments) -> Iterator:
    """Saca ya el primer segmento para que un fallo de la GPU salga aquí."""

    it = iter(segments)

    try:

        first = next(it)

    except StopIteration:

        return iter(())

    return itertools.chain([first], it)


def _initial_prompt(cfg, language: str | None) -> str | None:
    """Guía suave de estilo; vacío en config = default solo para español."""

    prompt = getattr(cfg, "initial_prompt", "") or None

    if prompt:

        return prompt

    if language == "es":

        return (
            "Transcripción en español con puntuación, comas y "
            "mayúsculas correctas."
        )

    return None


def _segment_generator(raw_segments) -> Iterator[Segment]:

    for s in raw_segments:

        text = (s.text or "").strip()

        if not text or _is_hallucination(text):

            continue

        yield Segment(start=s.start, end=s.end, text=s.text)


def transcribe(
    audio: Path,
    cfg,
    minutes: float | None = None,
):
    """Transcribe un archivo de audio con faster-whisper.

    Devuelve (info, generador_de_Segment). El generador se debe
    consumir para obtener los segmentos (permite mostrar progreso).

    `minutes`: si se indica, solo transcribe los primeros N minutos
    (vista previa).

    Por omisión (``batch_size`` 0) va en secuencial: si el modelo se
    detiene antes de acabar una ventana, sigue desde ahí y no pierde texto.
    Con VAD y ``batch_size`` > 0 usa lotes: más rápido, pero cada trozo se
    decodifica una sola vez y un corte temprano tira el final del trozo
    (peor con ``initial_prompt``, que en lotes se aplica a cada trozo).
    Con ``--no-vad`` (canciones) siempre es secuencial.

    Con ``language`` auto se detecta el idioma antes de transcribir, para
    poder darle a Whisper el prompt de ese idioma: sin prompt casi no
    puntúa (0 signos en 5 min de prueba en español, 55 con prompt).

    ``condition_on_previous_text`` (True por defecto, con VAD) hace que cada
    ventana de 30 s vea el texto anterior y conserve la puntuación. Sin VAD
    (canciones) va en False: ahí sí produce bucles.

    En GPU (MPS es experimental; CUDA puede no tener sus DLL), si falla
    antes del primer segmento se repite todo en CPU. Un fallo a media
    transcripción sí se propaga.
    """

    from faster_whisper import decode_audio

    local = _audited_model_dir(cfg)

    # Una sola decodificación: sirve para detectar el idioma y para transcribir.
    samples = decode_audio(str(audio), sampling_rate=_SAMPLE_RATE)

    fixed_language = None if cfg.language == "auto" else cfg.language

    batch_size = int(getattr(cfg, "batch_size", 0) or 0)

    # Lotes solo si se piden y hay VAD; si no, secuencial (completo).
    use_batch = bool(cfg.vad_filter and batch_size > 0)

    condition = bool(
        cfg.vad_filter and getattr(cfg, "condition_on_previous_text", True)
    )

    def start(model):

        language = fixed_language

        if language is None:

            language, _, _ = model.detect_language(
                audio=samples, vad_filter=cfg.vad_filter
            )

        prompt = _initial_prompt(cfg, language)

        if use_batch:

            from faster_whisper import BatchedInferencePipeline

            pipeline = BatchedInferencePipeline(model=model)

            # Vista previa: se recorta el audio. Con clip_timestamps el
            # pipeline no parte en trozos de 30 s y solo transcribe el primero.
            clip = samples[: int(float(minutes) * 60 * _SAMPLE_RATE)] if minutes else samples

            return pipeline.transcribe(
                clip,
                language=language,
                beam_size=cfg.beam_size,
                best_of=1,
                vad_filter=True,
                condition_on_previous_text=False,
                initial_prompt=prompt,
                batch_size=batch_size,
                without_timestamps=False,
            )

        clip = "0"

        if minutes:

            clip = f"0,{float(minutes) * 60:.3f}"

        return model.transcribe(
            samples,
            language=language,
            beam_size=cfg.beam_size,
            best_of=1,
            vad_filter=cfg.vad_filter,
            condition_on_previous_text=condition,
            clip_timestamps=clip,
            initial_prompt=prompt,
        )

    model = _get_model(cfg, local)

    if model.model.device == "cpu":

        raw_segments, info = start(model)

        return info, _segment_generator(raw_segments)

    try:

        raw_segments, info = start(model)

        raw_segments = _peek(raw_segments)

    except Exception as exc:  # noqa: BLE001

        label = _DEVICE_LABEL.get(model.model.device, model.model.device)

        print(f"La {label} falló al transcribir ({exc}); se repite en CPU.")

        raw_segments, info = start(_get_model(cfg, local, device="cpu"))

    return info, _segment_generator(raw_segments)
