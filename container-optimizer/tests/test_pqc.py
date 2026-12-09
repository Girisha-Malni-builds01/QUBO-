"""Tests for experimental liboqs post-quantum cryptography module."""

from security.pqc import check_pqc_availability, run_pqc_workflow


def test_pqc_workflow_and_tamper_detection() -> None:
    avail = check_pqc_availability()
    payload = {
        "algorithm": "Hybrid QUBO",
        "loaded_count": 18,
        "loaded_volume": 16.42,
        "is_feasible": True,
    }
    report = run_pqc_workflow(payload)

    if avail.available:
        assert report.available
        assert report.shared_secrets_match
        assert report.decryption_verified
        assert report.signature_valid_original
        assert not report.signature_valid_tampered
        assert report.tamper_detected
    else:
        assert not report.available
