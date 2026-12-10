"""Local demo key storage. Private keys are raw and NOT encrypted at rest."""
import base64
import json
import os
from pathlib import Path

from .kem import generate_keypair as generate_kem_keypair, KEM_ALGORITHM
from .signatures import generate_keypair as generate_sig_keypair, SIG_ALGORITHM


def _write_private(path: Path, data: bytes):
    path.write_text(base64.b64encode(data).decode("ascii"), encoding="ascii")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def generate_and_save_keys(directory: str | Path):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    kem_public, kem_secret = generate_kem_keypair()
    sig_public, sig_secret = generate_sig_keypair()
    _write_private(directory / "recipient_kem_secret.b64", kem_secret)
    _write_private(directory / "sender_mldsa_secret.b64", sig_secret)
    (directory / "recipient_kem_public.b64").write_text(base64.b64encode(kem_public).decode("ascii"), encoding="ascii")
    (directory / "sender_mldsa_public.b64").write_text(base64.b64encode(sig_public).decode("ascii"), encoding="ascii")
    (directory / "algorithms.json").write_text(json.dumps({"kem": KEM_ALGORITHM, "signature": SIG_ALGORITHM}, indent=2), encoding="utf-8")
    return directory


def load_key(directory: str | Path, filename: str) -> bytes:
    path = Path(directory) / filename
    return base64.b64decode(path.read_text(encoding="ascii"), validate=True)
