from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import json


CONFIG_PATH = (
    Path(__file__).resolve()
    .parents[2]
    / "config"
    / "config.json"
)


@dataclass(slots=True)
class Config:

    model: str

    language: str

    output: Path

    formats: list[str]

    beam_size: int

    vad_filter: bool

    compute_type: str

    # Vacío = prompt automático en español; otro texto lo sobrescribe.
    initial_prompt: str = ""

    # 0 = secuencial (predeterminado). >0 = lotes con VAD: ~1.5× más rápido
    # en CPU, pero cada trozo de ~30 s se decodifica una sola vez y, si el
    # modelo termina antes, el final de ese trozo se pierde sin aviso.
    batch_size: int = 0

    # Carpeta local del modelo (USB o models/<nombre>). Vacío = buscar solo.
    model_path: str = ""

    # auto = GPU de Apple (MPS) o NVIDIA (CUDA) si existe, si no CPU.
    # También: mps · cuda · cpu.
    device: str = "auto"

    # Cada ventana de 30 s ve el texto anterior: conserva la puntuación.
    # Solo con VAD; sin VAD (canciones) siempre va apagado. False si se ven
    # líneas repetidas en bucle.
    condition_on_previous_text: bool = True


def load_config() -> Config:

    with open(CONFIG_PATH, encoding="utf8") as f:

        try:

            data = json.load(f)

        except json.JSONDecodeError as exc:

            raise SystemExit(
                f"config.json inválido ({CONFIG_PATH}): {exc}\n"
                "En Windows, en \"output\" usa barras / "
                '(ej. "C:/Users/.../Transcripciones") '
                "o dobles \\\\ ; una sola \\ rompe el JSON."
            ) from exc

    data.setdefault("initial_prompt", "")

    data.setdefault("batch_size", 0)

    data.setdefault("model_path", "")

    data.setdefault("device", "auto")

    data.setdefault("condition_on_previous_text", True)

    data["output"] = Path(data["output"]).expanduser()

    return Config(**data)


def save_config(config: Config):

    data = asdict(config)

    # Barras normales: en Windows una sola \ rompe el JSON.
    data["output"] = str(data["output"]).replace("\\", "/")

    with open(CONFIG_PATH, "w", encoding="utf8") as f:

        json.dump(
            data,
            f,
            indent=4,
            ensure_ascii=False,
        )
