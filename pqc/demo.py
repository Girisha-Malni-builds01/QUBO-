"""End-to-end client-server PQC manifest demonstration with tamper testing."""
import argparse
import json
from pathlib import Path

from src.classical.ffd import first_fit_decreasing
from src.io_utils import load_container, load_packages
from .client import run_client_session
from .encryption import decrypt, encrypt
from .kem import generate_keypair as kem_keygen
from .manifest import create_manifest
from .server import running_server
from .signatures import generate_keypair as sig_keygen


def run_demo(base_dir: str | Path = ".") -> dict:
    root = Path(base_dir)
    container = load_container(root / "data" / "sample_container.json")
    packages = load_packages(root / "data" / "sample_packages.json")
    placements, unplaced = first_fit_decreasing(container, packages)
    manifest = create_manifest(
        container.__dict__,
        [p.__dict__ for p in placements],
        {"method": "Classical FFD", "unplaced": unplaced},
    )

    sender_pk, sender_sk = sig_keygen()
    recipient_pk, recipient_sk = kem_keygen()

    results = {}
    with running_server(
        trusted_senders={"cargoopt3d-dispatcher": sender_pk},
        kem_keypair=(recipient_pk, recipient_sk),
    ) as (_, url):
        results["server_url"] = url
        results["authentic"] = run_client_session(url, manifest, sender_sk)

        tamper_results = {}
        for mode in ["ciphertext", "signature", "kem_ciphertext", "aad", "nonce", "untrusted_signer"]:
            tamper_results[mode] = run_client_session(url, manifest, sender_sk, tamper_mode=mode)
        results["tamper_tests"] = tamper_results

    # Also verify isolated AES-256-GCM AEAD authentication failure when ciphertext is corrupted.
    sealed = encrypt(b"CargoOpt3D direct AEAD check", b"k" * 32, b"aad")
    corrupted = bytearray(sealed["ciphertext"])
    corrupted[0] ^= 0x01
    aead_rejected = False
    try:
        decrypt(bytes(corrupted), b"k" * 32, sealed["kdf_salt"], sealed["nonce"], b"aad")
    except Exception:
        aead_rejected = True
    results["isolated_aes_gcm_tamper_rejected"] = aead_rejected
    return results


def main():
    parser = argparse.ArgumentParser(description="Run ML-KEM-768 + AES-256-GCM + ML-DSA-65 client-server demo")
    parser.add_argument("--json-out", default=None, help="Optional path to save JSON demonstration transcript")
    args = parser.parse_args()

    res = run_demo()
    auth = res["authentic"]
    sd = auth["seal_details"]

    print("=== CargoOpt3D PQC Client-Server Demonstration ===")
    print(f"Server URL: {res['server_url']}")
    print(f"Server ML-KEM-768 PK size: {auth['server_kem_pk_bytes']} bytes (sha256: {auth['server_kem_fingerprint'][:16]}...)")
    print(f"Shared secret match: {auth['shared_secret_match']} (sha256: {auth['client_shared_secret_sha256'][:16]}...)")
    print(
        f"Manifest plaintext: {sd['plaintext_bytes']} B | Envelope JSON: {sd['envelope_json_bytes']} B | "
        f"KEM ct: {sd['kem_ciphertext_bytes']} B | ML-DSA sig: {sd['signature_bytes']} B"
    )
    print(f"Authentic transfer: HTTP {auth['http_status']} | accepted={auth['accepted']} | stage={auth['stage']}")
    print("\n--- Tamper Verification Tests ---")
    for mode, tr in res["tamper_tests"].items():
        print(f"Tamper [{mode:16s}] -> HTTP {tr['http_status']} | accepted={tr['accepted']} | stage={tr['stage']} | {tr['error']}")
    print(f"Isolated AES-256-GCM ciphertext tamper rejected: {res['isolated_aes_gcm_tamper_rejected']}")

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # Strip full envelope bytes from summary JSON to keep it compact
        summary = {
            "authentic": {k: v for k, v in auth.items() if k != "envelope"},
            "tamper_tests": {
                m: {k: v for k, v in tr.items() if k != "envelope"}
                for m, tr in res["tamper_tests"].items()
            },
            "isolated_aes_gcm_tamper_rejected": res["isolated_aes_gcm_tamper_rejected"],
        }
        out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"Saved demo transcript to {out_path}")


if __name__ == "__main__":
    main()
