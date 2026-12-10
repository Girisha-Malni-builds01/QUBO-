import pytest

oqs = pytest.importorskip("oqs", reason="liboqs-python is required for PQC client-server tests")

from pqc.client import run_client_session
from pqc.demo import run_demo
from pqc.kem import generate_keypair as kem_keygen
from pqc.manifest import create_manifest
from pqc.server import running_server
from pqc.signatures import generate_keypair as sig_keygen


def test_client_server_ml_kem_aes_gcm_and_mldsa_round_trip():
    sender_pk, sender_sk = sig_keygen()
    recipient_pk, recipient_sk = kem_keygen()
    manifest = create_manifest(
        {"container_id": "C1", "length": 5900, "width": 2350, "height": 2390, "max_payload_weight": 22000},
        [{"package_id": "P01", "x": 0, "y": 0, "z": 0, "length": 1200, "width": 800, "height": 700}],
        {"method": "Classical FFD"},
    )
    with running_server({"cargoopt3d-dispatcher": sender_pk}, (recipient_pk, recipient_sk)) as (_, url):
        result = run_client_session(url, manifest, sender_sk)

    assert result["http_status"] == 200
    assert result["accepted"] is True
    assert result["stage"] == "verified_and_decrypted"
    assert result["shared_secret_match"] is True
    assert result["server_response"]["manifest"] == manifest


@pytest.mark.parametrize(
    "tamper_mode",
    ["ciphertext", "signature", "kem_ciphertext", "aad", "nonce", "untrusted_signer"],
)
def test_client_server_rejects_all_tamper_vectors(tamper_mode):
    sender_pk, sender_sk = sig_keygen()
    manifest = create_manifest(
        {"container_id": "C1", "length": 5900, "width": 2350, "height": 2390, "max_payload_weight": 22000},
        [{"package_id": "P01", "x": 0, "y": 0, "z": 0, "length": 1200, "width": 800, "height": 700}],
    )
    with running_server({"cargoopt3d-dispatcher": sender_pk}) as (_, url):
        result = run_client_session(url, manifest, sender_sk, tamper_mode=tamper_mode)

    assert result["http_status"] == 403
    assert result["accepted"] is False
    assert result["stage"] == "mldsa_verify"
    assert result["shared_secret_match"] is False


def test_client_server_rejects_unknown_sender_id():
    sender_pk, sender_sk = sig_keygen()
    manifest = create_manifest({"container_id": "C1"}, [])
    with running_server({"cargoopt3d-dispatcher": sender_pk}) as (_, url):
        result = run_client_session(url, manifest, sender_sk, sender_id="rogue-node")

    assert result["http_status"] == 403
    assert result["accepted"] is False
    assert result["stage"] == "sender_lookup"


def test_end_to_end_demo_runner():
    res = run_demo(".")
    assert res["authentic"]["accepted"] is True
    assert res["authentic"]["shared_secret_match"] is True
    assert res["isolated_aes_gcm_tamper_rejected"] is True
    for mode, tr in res["tamper_tests"].items():
        assert tr["accepted"] is False, f"{mode} should be rejected"
