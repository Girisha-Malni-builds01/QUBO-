"""Small compatibility helpers for the liboqs-python API."""
import os
from pathlib import Path


def _configure_oqs_path() -> None:
    if "OQS_INSTALL_PATH" in os.environ:
        return
    repo_oqs = Path(__file__).resolve().parent.parent / ".venv" / "oqs"
    home_oqs = Path.home() / "_oqs"
    try:
        home_ok = (home_oqs / "lib").exists() or (home_oqs / "lib64").exists()
    except OSError:
        home_ok = False
    if not home_ok and repo_oqs.exists():
        os.environ["OQS_INSTALL_PATH"] = str(repo_oqs)


def require_oqs():
    _configure_oqs_path()
    try:
        import oqs
    except ImportError as exc:
        raise RuntimeError(
            "The OQS Python binding is not installed. Follow the PQC setup "
            "instructions in README.md; the package may need to build liboqs."
        ) from exc
    return oqs


def supported(algorithm: str, kind: str) -> bool:
    oqs = require_oqs()
    if kind == "kem":
        return algorithm in oqs.get_enabled_kem_mechanisms()
    if kind == "sig":
        return algorithm in oqs.get_enabled_sig_mechanisms()
    raise ValueError("kind must be 'kem' or 'sig'")
