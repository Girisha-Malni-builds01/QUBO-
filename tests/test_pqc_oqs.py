import pytest

oqs = pytest.importorskip("oqs", reason="liboqs-python is required for PQC integration tests")

from pqc.kem import generate_keypair as kem_keygen, encapsulate, decapsulate
from pqc.signatures import generate_keypair as sig_keygen, sign, verify
from pqc.manifest import seal_manifest, open_manifest


def test_ml_kem_round_trip():
    public, secret = kem_keygen()
    ciphertext, sender_secret = encapsulate(public)
    receiver_secret = decapsulate(ciphertext, secret)
    assert sender_secret == receiver_secret


def test_mldsa_sign_verify():
    public, secret = sig_keygen()
    message = b"research test"
    signature = sign(message, secret)
    assert verify(message, signature, public)
    assert not verify(message + b"!", signature, public)


def test_full_manifest_envelope_and_tamper_detection():
    kem_public, kem_secret = kem_keygen()
    sig_public, sig_secret = sig_keygen()
    manifest = {"schema": "cargoopt3d.manifest.v1", "placements": [{"id": "P1"}]}
    envelope = seal_manifest(manifest, kem_public, sig_secret)
    assert open_manifest(envelope, kem_secret, sig_public) == manifest
    envelope["ciphertext"] = envelope["ciphertext"][:-4] + "AAAA"
    with pytest.raises(ValueError, match="signature verification failed"):
        open_manifest(envelope, kem_secret, sig_public)
