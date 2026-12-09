"""Experimental Post-Quantum Cryptography (PQC) workflow using liboqs-python.

Clearly separates:
1. Key Encapsulation Mechanism (ML-KEM-768) for shared-secret establishment.
2. Authenticated Encryption (HKDF-SHA256 + AES-256-GCM) for payload confidentiality & integrity.
3. Digital Signatures (ML-DSA-65) for authenticity and tamper detection.

Note: This module is strictly separate from the QUBO/simulated-annealing optimisation engine.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from config import PQC_KEM_ALGORITHM, PQC_SIG_ALGORITHM

try:
    import oqs  # type: ignore
    _OQS_IMPORT_ERROR: Optional[str] = None
except BaseException as exc:  # pragma: no cover - liboqs may call SystemExit if shared lib missing
    oqs = None  # type: ignore
    _OQS_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


@dataclass
class PQCAvailability:
    """Runtime availability of liboqs and target NIST PQC algorithms."""

    available: bool
    oqs_version: Optional[str]
    kem_algorithm: str
    sig_algorithm: str
    kem_supported: bool
    sig_supported: bool
    message: str


@dataclass
class PQCDemoReport:
    """Structured results from the ML-KEM-768 + AES-256-GCM + ML-DSA-65 demonstration."""

    available: bool
    oqs_version: Optional[str]
    kem_algorithm: str
    sig_algorithm: str
    aead_algorithm: str
    kem_public_key_bytes: int
    kem_ciphertext_bytes: int
    shared_secret_bytes: int
    shared_secrets_match: bool
    encrypted_payload_bytes: int
    decryption_verified: bool
    sig_public_key_bytes: int
    signature_bytes: int
    signature_valid_original: bool
    signature_valid_tampered: bool
    tamper_detected: bool
    payload_preview: str
    tampered_payload_preview: str
    status_message: str


def check_pqc_availability(
    kem_alg: str = PQC_KEM_ALGORITHM,
    sig_alg: str = PQC_SIG_ALGORITHM,
) -> PQCAvailability:
    """Inspect runtime liboqs availability and enabled KEM/signature mechanisms."""
    if oqs is None:
        return PQCAvailability(
            available=False,
            oqs_version=None,
            kem_algorithm=kem_alg,
            sig_algorithm=sig_alg,
            kem_supported=False,
            sig_supported=False,
            message=f"liboqs-python is unavailable ({_OQS_IMPORT_ERROR}).",
        )

    enabled_kems = set(oqs.get_enabled_kem_mechanisms())
    enabled_sigs = set(oqs.get_enabled_sig_mechanisms())
    kem_ok = kem_alg in enabled_kems
    sig_ok = sig_alg in enabled_sigs
    version = oqs.oqs_version()

    if kem_ok and sig_ok:
        msg = f"liboqs {version} active: {kem_alg} and {sig_alg} supported."
    else:
        msg = (
            f"liboqs {version} loaded, but required algorithms missing "
            f"(KEM={kem_ok}, SIG={sig_ok})."
        )

    return PQCAvailability(
        available=kem_ok and sig_ok,
        oqs_version=version,
        kem_algorithm=kem_alg,
        sig_algorithm=sig_alg,
        kem_supported=kem_ok,
        sig_supported=sig_ok,
        message=msg,
    )


def _derive_aes_key(shared_secret: bytes) -> bytes:
    """Derive a 256-bit symmetric key from a KEM shared secret using HKDF-SHA256."""
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=b"container-optimizer-pqc-demo-v1",
    )
    return hkdf.derive(shared_secret)


def run_pqc_workflow(
    payload_dict: Dict[str, Any],
    kem_alg: str = PQC_KEM_ALGORITHM,
    sig_alg: str = PQC_SIG_ALGORITHM,
) -> PQCDemoReport:
    """Run an end-to-end ML-KEM-768 + AES-256-GCM + ML-DSA-65 experimental security demo."""
    avail = check_pqc_availability(kem_alg=kem_alg, sig_alg=sig_alg)
    canonical_json = json.dumps(payload_dict, sort_keys=True, separators=(",", ":"))
    payload_bytes = canonical_json.encode("utf-8")

    tampered_dict = dict(payload_dict)
    tampered_dict["tampered_flag"] = True
    if "loaded_volume" in tampered_dict and isinstance(tampered_dict["loaded_volume"], (int, float)):
        tampered_dict["loaded_volume"] = round(float(tampered_dict["loaded_volume"]) + 9.99, 4)
    tampered_json = json.dumps(tampered_dict, sort_keys=True, separators=(",", ":"))
    tampered_bytes = tampered_json.encode("utf-8")

    if not avail.available or oqs is None:
        return PQCDemoReport(
            available=False,
            oqs_version=avail.oqs_version,
            kem_algorithm=kem_alg,
            sig_algorithm=sig_alg,
            aead_algorithm="AES-256-GCM (HKDF-SHA256)",
            kem_public_key_bytes=0,
            kem_ciphertext_bytes=0,
            shared_secret_bytes=0,
            shared_secrets_match=False,
            encrypted_payload_bytes=0,
            decryption_verified=False,
            sig_public_key_bytes=0,
            signature_bytes=0,
            signature_valid_original=False,
            signature_valid_tampered=False,
            tamper_detected=False,
            payload_preview=canonical_json[:280],
            tampered_payload_preview=tampered_json[:280],
            status_message=avail.message,
        )

    # 1. Key Encapsulation (ML-KEM-768)
    with oqs.KeyEncapsulation(kem_alg) as receiver_kem, oqs.KeyEncapsulation(kem_alg) as sender_kem:
        kem_pk = receiver_kem.generate_keypair()
        kem_ct, shared_secret_sender = sender_kem.encap_secret(kem_pk)
        shared_secret_receiver = receiver_kem.decap_secret(kem_ct)

    secrets_match = shared_secret_sender == shared_secret_receiver

    # 2. Authenticated Encryption (HKDF-SHA256 -> AES-256-GCM)
    sender_key = _derive_aes_key(shared_secret_sender)
    receiver_key = _derive_aes_key(shared_secret_receiver)
    nonce = os.urandom(12)
    aad = b"qubo-container-loading-metadata"
    ciphertext = AESGCM(sender_key).encrypt(nonce, payload_bytes, aad)
    decrypted = AESGCM(receiver_key).decrypt(nonce, ciphertext, aad)
    decryption_ok = decrypted == payload_bytes

    # 3. Digital Signature & Tamper Detection (ML-DSA-65)
    with oqs.Signature(sig_alg) as signer, oqs.Signature(sig_alg) as verifier:
        sig_pk = signer.generate_keypair()
        signature = signer.sign(payload_bytes)
        valid_original = verifier.verify(payload_bytes, signature, sig_pk)
        valid_tampered = verifier.verify(tampered_bytes, signature, sig_pk)

    return PQCDemoReport(
        available=True,
        oqs_version=avail.oqs_version,
        kem_algorithm=kem_alg,
        sig_algorithm=sig_alg,
        aead_algorithm="AES-256-GCM (HKDF-SHA256)",
        kem_public_key_bytes=len(kem_pk),
        kem_ciphertext_bytes=len(kem_ct),
        shared_secret_bytes=len(shared_secret_sender),
        shared_secrets_match=secrets_match,
        encrypted_payload_bytes=len(ciphertext),
        decryption_verified=decryption_ok,
        sig_public_key_bytes=len(sig_pk),
        signature_bytes=len(signature),
        signature_valid_original=valid_original,
        signature_valid_tampered=valid_tampered,
        tamper_detected=(valid_original and not valid_tampered),
        payload_preview=canonical_json[:280],
        tampered_payload_preview=tampered_json[:280],
        status_message=(
            "Experimental PQC workflow succeeded: ML-KEM-768 key exchange, "
            "AES-256-GCM authenticated encryption, and ML-DSA-65 signature & tamper check verified."
        ),
    )
