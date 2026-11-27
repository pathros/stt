"""Actualiza las librerías de stt en el mismo Python donde corre.

Sirve igual en macOS (pyenv o venv, con pip) que en Windows (venv de uv,
que no trae pip). Respeta los límites de pyproject.toml, p. ej. ``av<19``.

No reinstala el paquete ``stt``: en Windows, ``stt.exe`` está abierto
mientras corre y no se puede reemplazar. El código nuevo llega aparte
(``git pull`` en macOS; el ZIP de la versión nueva en Windows).
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path


# Las que más cambian el resultado o dejan de funcionar si se atrasan.
_WATCH = (
    "faster-whisper",
    "ctranslate2",
    "yt-dlp",
    "av",
    "huggingface-hub",
    "onnxruntime",
)

# Comprobación en un proceso nuevo: aquí siguen cargadas las versiones viejas.
_IMPORT_CHECK = "import faster_whisper, ctranslate2, av, yt_dlp, docx, yaml"


def project_root() -> Path:

    return Path(__file__).resolve().parents[2]


def core_requirements() -> list[str]:
    """Dependencias de pyproject.toml con sus límites de versión."""

    path = project_root() / "pyproject.toml"

    data = tomllib.loads(path.read_text(encoding="utf8"))

    return list(data["project"]["dependencies"])


def find_uv() -> str | None:
    """uv del PATH o de donde lo deja su instalador (el .bat no hereda el PATH)."""

    candidates: list[Path] = []

    found = shutil.which("uv")

    if found:

        candidates.append(Path(found))

    exe = "uv.exe" if os.name == "nt" else "uv"

    candidates.append(Path.home() / ".local" / "bin" / exe)

    local = os.environ.get("LOCALAPPDATA")

    if local:

        candidates.append(Path(local) / "Microsoft" / "WinGet" / "Links" / "uv.exe")

    for path in candidates:

        if path.is_file():

            return str(path)

    return None


def install_command(packages: list[str], upgrade: bool = False) -> list[str]:
    """pip si este Python lo trae; si no (venv de uv), ``uv pip``."""

    if importlib.util.find_spec("pip") is not None:

        cmd = [sys.executable, "-m", "pip", "install"]

        if upgrade:

            # eager: también sube las dependencias de las dependencias
            # (ctranslate2, onnxruntime…), no solo los paquetes nombrados.
            cmd += ["--upgrade", "--upgrade-strategy", "eager"]

        return cmd + packages

    uv = find_uv()

    if uv is None:

        raise SystemExit(
            "No se encontró pip ni uv para instalar paquetes.\n"
            "En Windows, vuelva a correr Instalar.bat; en macOS, "
            f"{sys.executable} -m ensurepip"
        )

    cmd = [uv, "pip", "install", "--python", sys.executable]

    if upgrade:

        cmd.append("--upgrade")

    return cmd + packages


def _versions() -> dict[str, str]:

    from importlib.metadata import PackageNotFoundError, version

    importlib.invalidate_caches()

    found: dict[str, str] = {}

    for name in _WATCH:

        try:

            found[name] = version(name)

        except PackageNotFoundError:

            found[name] = "—"

    return found


def run_update() -> int:
    """Sube las librerías, muestra qué cambió y comprueba que abren."""

    print(f"Python: {sys.executable}")
    print("Actualizando librerías (respeta los límites de pyproject.toml)…")
    print()

    before = _versions()

    packages = core_requirements()

    if importlib.util.find_spec("pip") is not None:

        packages.append("pip")  # evita el aviso de «new release of pip» cada vez

    sys.stdout.flush()  # que estas líneas salgan antes que las de pip/uv

    code = subprocess.call(install_command(packages, upgrade=True))

    if code:

        print()
        print("La actualización no terminó. Revise la conexión y vuelva a intentarlo.")

        return code

    after = _versions()

    print()

    for name in _WATCH:

        old, new = before[name], after[name]

        mark = f"{old} → {new}" if old != new else f"{new} (sin cambio)"

        print(f"  {name:16} {mark}")

    print()

    if subprocess.call([sys.executable, "-c", _IMPORT_CHECK]):

        print("Algo quedó mal tras actualizar: una librería no abre.")

        return 1

    print("Listo. Las librerías están al día.")

    return 0
