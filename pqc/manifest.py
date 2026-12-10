"""Canonical manifest creation and signed/encrypted envelope handling."""
import base64
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .kem import KEM_ALGORITHM, encapsulate, decapsulate
from .signatures import SIG_ALGORITHM, sign, verify
from .encryption import encrypt, decrypt

FORMAT_VERSION = "1.0"


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def create_manifest(container: dict, placements: list[dict], metadata: dict | None = None) -> dict:
    return {
        "schema": "cargoopt3d.manifest.v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "container": container,
        "placements": placements,
        "metadata": metadata or {},
    }


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(data: str) -> bytes:
    return base64.b64decode(data.encode("ascii"), validate=True)


def _signed_bytes(envelope: dict) -> bytes:
    fields = {k: envelope[k] for k in (
        "format_version", "kem_algorithm", "signature_algorithm",
        "kdf", "aead", "aad", "kem_ciphertext", "kdf_salt", "nonce", "ciphertext"
    )}
    return canonical_json_bytes(fields)


def seal_manifest_with_details(manifest: dict, recipient_kem_public_key: bytes,
                               sender_signing_secret_key: bytes) -> tuple[dict, dict]:
    """Encrypt and sign a manifest, returning both the envelope and timing/size telemetry."""
    plaintext = canonical_json_bytes(manifest)

    t0 = time.perf_counter_ns()
    kem_ciphertext, shared_secret = encapsulate(recipient_kem_public_key)
    kem_ms = (time.perf_counter_ns() - t0) / 1e6

    aad = b"CargoOpt3D manifest envelope v1"
    t1 = time.perf_counter_ns()
    encrypted = encrypt(plaintext, shared_secret, aad)
    aead_ms = (time.perf_counter_ns() - t1) / 1e6

    envelope = {
        "format_version": FORMAT_VERSION,
        "kem_algorithm": KEM_ALGORITHM,
        "signature_algorithm": SIG_ALGORITHM,
        "kdf": "HKDF-SHA256",
        "aead": "AES-256-GCM",
        "aad": _b64(aad),
        "kem_ciphertext": _b64(kem_ciphertext),
        "kdf_salt": _b64(encrypted["kdf_salt"]),
        "nonce": _b64(encrypted["nonce"]),
        "ciphertext": _b64(encrypted["ciphertext"]),
    }

    t2 = time.perf_counter_ns()
    signature = sign(_signed_bytes(envelope), sender_signing_secret_key)
    sign_ms = (time.perf_counter_ns() - t2) / 1e6
    envelope["signature"] = _b64(signature)

    details = {
        "plaintext_bytes": len(plaintext),
        "kem_ciphertext_bytes": len(kem_ciphertext),
        "aead_ciphertext_bytes": len(encrypted["ciphertext"]),
        "signature_bytes": len(signature),
        "envelope_json_bytes": len(canonical_json_bytes(envelope)),
        "shared_secret_sha256": hashlib.sha256(shared_secret).hexdigest(),
        "kem_encaps_ms": round(kem_ms, 4),
        "aead_encrypt_ms": round(aead_ms, 4),
        "mldsa_sign_ms": round(sign_ms, 4),
        "total_seal_ms": round(kem_ms + aead_ms + sign_ms, 4),
    }
    return envelope, details


def seal_manifest(manifest: dict, recipient_kem_public_key: bytes,
                  sender_signing_secret_key: bytes) -> dict:
    """Encrypt for recipient and sign envelope with sender's ML-DSA key."""
    envelope, _ = seal_manifest_with_details(
        manifest, recipient_kem_public_key, sender_signing_secret_key
    )
    return envelope


def open_manifest_with_details(envelope: dict, recipient_kem_secret_key: bytes,
                               trusted_sender_signing_public_key: bytes) -> tuple[dict, dict]:
    """Verify sender signature first, then decrypt, returning manifest and telemetry."""
    if envelope.get("format_version") != FORMAT_VERSION:
        raise ValueError("Unsupported envelope format version")
    if envelope.get("kem_algorithm") != KEM_ALGORITHM or envelope.get("signature_algorithm") != SIG_ALGORITHM:
        raise ValueError("Unexpected cryptographic algorithm")

    signature = _unb64(envelope["signature"])
    t0 = time.perf_counter_ns()
    valid = verify(_signed_bytes(envelope), signature, trusted_sender_signing_public_key)
    verify_ms = (time.perf_counter_ns() - t0) / 1e6
    if not valid:
        raise ValueError("Manifest signature verification failed")

    t1 = time.perf_counter_ns()
    shared_secret = decapsulate(_unb64(envelope["kem_ciphertext"]), recipient_kem_secret_key)
    decaps_ms = (time.perf_counter_ns() - t1) / 1e6

    t2 = time.perf_counter_ns()
    plaintext = decrypt(
        _unb64(envelope["ciphertext"]),
        shared_secret,
        _unb64(envelope["kdf_salt"]),
        _unb64(envelope["nonce"]),
        _unb64(envelope["aad"]),
    )
    aead_ms = (time.perf_counter_ns() - t2) / 1e6

    manifest = json.loads(plaintext.decode("utf-8"))
    details = {
        "plaintext_bytes": len(plaintext),
        "shared_secret_sha256": hashlib.sha256(shared_secret).hexdigest(),
        "mldsa_verify_ms": round(verify_ms, 4),
        "kem_decaps_ms": round(decaps_ms, 4),
        "aead_decrypt_ms": round(aead_ms, 4),
        "total_open_ms": round(verify_ms + decaps_ms + aead_ms, 4),
    }
    return manifest, details


def open_manifest(envelope: dict, recipient_kem_secret_key: bytes,
                  trusted_sender_signing_public_key: bytes) -> dict:
    """Verify sender signature first, then decrypt and parse the manifest."""
    manifest, _ = open_manifest_with_details(
        envelope, recipient_kem_secret_key, trusted_sender_signing_public_key
    )
    return manifest


def write_json(path: str | Path, value: dict):
    Path(path).write_text(json.dumps(value, indent=2), encoding="utf-8")


def read_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
