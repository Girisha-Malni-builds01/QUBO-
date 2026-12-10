"""Client for establishing an ML-KEM-768 shared secret, encrypting with AES-256-GCM, and signing with ML-DSA-65."""
import base64
import copy
import json
import time
import urllib.error
import urllib.request
from typing import Any

from .manifest import seal_manifest_with_details
from .signatures import generate_keypair as sig_keygen


def fetch_server_public_key(server_url: str, timeout: float = 5.0) -> tuple[bytes, dict[str, Any]]:
    req = urllib.request.Request(f"{server_url.rstrip('/')}/public-key", method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    kem_pk = base64.b64decode(payload["kem_public_key_b64"].encode("ascii"), validate=True)
    return kem_pk, payload


def _flip_b64_byte(b64_value: str) -> str:
    raw = bytearray(base64.b64decode(b64_value.encode("ascii"), validate=True))
    if not raw:
        raw.append(0x01)
    else:
        raw[0] ^= 0xFF
    return base64.b64encode(bytes(raw)).decode("ascii")


def tamper_envelope(envelope: dict, mode: str) -> dict:
    """Return a copy of the envelope with a targeted tamper vector applied."""
    corrupted = copy.deepcopy(envelope)
    if mode == "ciphertext":
        corrupted["ciphertext"] = _flip_b64_byte(corrupted["ciphertext"])
    elif mode == "signature":
        corrupted["signature"] = _flip_b64_byte(corrupted["signature"])
    elif mode == "kem_ciphertext":
        corrupted["kem_ciphertext"] = _flip_b64_byte(corrupted["kem_ciphertext"])
    elif mode == "aad":
        corrupted["aad"] = base64.b64encode(b"Tampered AAD context").decode("ascii")
    elif mode == "nonce":
        corrupted["nonce"] = _flip_b64_byte(corrupted["nonce"])
    else:
        raise ValueError(f"Unknown tamper mode: {mode}")
    return corrupted


def submit_envelope(server_url: str, envelope: dict, sender_id: str = "cargoopt3d-dispatcher",
                    timeout: float = 5.0) -> tuple[int, dict[str, Any], float]:
    body = json.dumps({"sender_id": sender_id, "envelope": envelope}).encode("utf-8")
    req = urllib.request.Request(
        f"{server_url.rstrip('/')}/submit-manifest",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter_ns()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.status
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        status = err.code
        data = json.loads(err.read().decode("utf-8"))
    rtt_ms = (time.perf_counter_ns() - t0) / 1e6
    return status, data, round(rtt_ms, 4)


def run_client_session(server_url: str, manifest: dict, sender_signing_secret_key: bytes,
                       sender_id: str = "cargoopt3d-dispatcher",
                       tamper_mode: str | None = None) -> dict[str, Any]:
    """Perform key fetch -> ML-KEM encaps -> AES-GCM encrypt -> ML-DSA sign -> HTTP submit."""
    t0 = time.perf_counter_ns()
    server_kem_pk, pk_meta = fetch_server_public_key(server_url)
    fetch_ms = (time.perf_counter_ns() - t0) / 1e6

    signing_key = sender_signing_secret_key
    if tamper_mode == "untrusted_signer":
        _, signing_key = sig_keygen()

    envelope, seal_details = seal_manifest_with_details(manifest, server_kem_pk, signing_key)

    if tamper_mode and tamper_mode != "untrusted_signer":
        envelope = tamper_envelope(envelope, tamper_mode)

    status, response, submit_rtt_ms = submit_envelope(
        server_url, envelope, sender_id=sender_id
    )

    server_secret_sha = response.get("details", {}).get("shared_secret_sha256")
    return {
        "tamper_mode": tamper_mode or "none",
        "http_status": status,
        "accepted": bool(response.get("accepted")),
        "stage": response.get("stage"),
        "error": response.get("error"),
        "server_kem_pk_bytes": len(server_kem_pk),
        "server_kem_fingerprint": pk_meta.get("kem_public_fingerprint"),
        "client_shared_secret_sha256": seal_details["shared_secret_sha256"],
        "server_shared_secret_sha256": server_secret_sha,
        "shared_secret_match": (
            server_secret_sha is not None
            and server_secret_sha == seal_details["shared_secret_sha256"]
        ),
        "fetch_pk_ms": round(fetch_ms, 4),
        "submit_rtt_ms": submit_rtt_ms,
        "seal_details": seal_details,
        "server_response": response,
        "envelope": envelope,
    }
