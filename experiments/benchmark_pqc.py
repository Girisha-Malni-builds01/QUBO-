"""Comprehensive performance, memory, key/signature size, and communication overhead study.

Run:
    python -m experiments.benchmark_pqc --trials 30 --warmup 3

Produces:
    - results/experimental_setup.json
    - results/pqc_benchmark.csv
    - results/pqc_manifest_scaling.csv
    - results/pqc_client_server_benchmark.csv
"""
import argparse
import base64
import csv
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import time
import tracemalloc
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version as pkg_version
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

import pqc  # noqa: F401 - ensures OQS_INSTALL_PATH fallback is configured
import oqs

from pqc.client import run_client_session
from pqc.encryption import decrypt, encrypt
from pqc.kem import KEM_ALGORITHM
from pqc.manifest import (
    FORMAT_VERSION,
    canonical_json_bytes,
    create_manifest,
    open_manifest_with_details,
    seal_manifest_with_details,
)
from pqc.server import running_server
from pqc.signatures import SIG_ALGORITHM
from src.classical.ffd import first_fit_decreasing
from src.models import Container, Package


def _pkg_ver(name: str) -> str:
    try:
        return pkg_version(name)
    except PackageNotFoundError:
        return "not-installed"


def _sysctl(key: str) -> str | None:
    try:
        out = subprocess.check_output(["sysctl", "-n", key], text=True, stderr=subprocess.DEVNULL)
        return out.strip()
    except Exception:
        return None


def collect_experimental_setup(trials: int, warmup: int) -> dict:
    cpu_brand = _sysctl("machdep.cpu.brand_string") or platform.processor() or "unknown"
    mem_bytes_str = _sysctl("hw.memsize")
    ram_gb = round(int(mem_bytes_str) / (1024 ** 3), 2) if mem_bytes_str and mem_bytes_str.isdigit() else None
    physical_cores = _sysctl("hw.physicalcpu")
    logical_cores = os.cpu_count()

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "trials": trials,
        "warmup": warmup,
        "os": platform.platform(),
        "machine": platform.machine(),
        "cpu_model": cpu_brand,
        "physical_cores": int(physical_cores) if physical_cores and physical_cores.isdigit() else None,
        "logical_cores": logical_cores,
        "ram_gb": ram_gb,
        "python_version": sys.version.split()[0],
        "python_implementation": platform.python_implementation(),
        "liboqs_version": oqs.oqs_version(),
        "liboqs_python_version": oqs.oqs_python_version(),
        "cryptography_version": _pkg_ver("cryptography"),
        "dimod_version": _pkg_ver("dimod"),
        "dwave_neal_version": _pkg_ver("dwave-neal"),
        "numpy_version": _pkg_ver("numpy"),
        "kem_algorithm": KEM_ALGORITHM,
        "sig_algorithm": SIG_ALGORITHM,
        "classical_baseline": "X25519 + Ed25519 + HKDF-SHA256 + AES-256-GCM",
    }


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def measure_op(fn, trials: int, warmup: int) -> dict:
    for _ in range(warmup):
        fn()

    values = []
    for _ in range(trials):
        start = time.perf_counter_ns()
        fn()
        values.append((time.perf_counter_ns() - start) / 1e6)

    # Measure Python heap peak allocation cleanly on one dedicated call.
    tracemalloc.start()
    fn()
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    ordered = sorted(values)
    rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports ru_maxrss in bytes; Linux reports in KB.
    rss_mb = rss_kb / (1024 * 1024) if sys.platform == "darwin" else rss_kb / 1024.0

    return {
        "mean_ms": round(statistics.mean(values), 4),
        "stdev_ms": round(statistics.stdev(values), 4) if len(values) > 1 else 0.0,
        "median_ms": round(statistics.median(values), 4),
        "p95_ms": round(_percentile(ordered, 95.0), 4),
        "min_ms": round(min(values), 4),
        "max_ms": round(max(values), 4),
        "peak_python_alloc_kb": round(peak_bytes / 1024.0, 2),
        "process_max_rss_mb": round(rss_mb, 2),
    }


def benchmark_primitives(trials: int, warmup: int) -> list[dict]:
    with oqs.KeyEncapsulation(KEM_ALGORITHM) as kem:
        kem_pk = bytes(kem.generate_keypair())
        kem_sk = bytes(kem.export_secret_key())
        kem_ct, _ = kem.encap_secret(kem_pk)
        kem_ct = bytes(kem_ct)

    with oqs.Signature(SIG_ALGORITHM) as sig:
        sig_pk = bytes(sig.generate_keypair())
        sig_sk = bytes(sig.export_secret_key())
        sample_msg = b"CargoOpt3D PQC benchmark message (canonical 1.2KB check)" * 20
        mldsa_sig = bytes(sig.sign(sample_msg))

    # Classical baselines (X25519 + Ed25519 + AES-256-GCM)
    x_sk = x25519.X25519PrivateKey.generate()
    x_pk = x_sk.public_key()
    x_peer_sk = x25519.X25519PrivateKey.generate()
    x_peer_pk = x_peer_sk.public_key()

    ed_sk = ed25519.Ed25519PrivateKey.generate()
    ed_pk = ed_sk.public_key()
    ed_sig = ed_sk.sign(sample_msg)

    aes_secret = b"k" * 32
    aes_sealed = encrypt(sample_msg, aes_secret, b"aad")

    specs = [
        (
            "ML-KEM-768 keygen",
            "PQC-KEM",
            len(kem_pk),
            len(kem_sk),
            0,
            lambda: _kem_keygen(),
        ),
        (
            "ML-KEM-768 encapsulation",
            "PQC-KEM",
            len(kem_pk),
            0,
            len(kem_ct),
            lambda: _kem_encaps(kem_pk),
        ),
        (
            "ML-KEM-768 decapsulation",
            "PQC-KEM",
            0,
            len(kem_sk),
            len(kem_ct),
            lambda: _kem_decaps(kem_ct, kem_sk),
        ),
        (
            "ML-DSA-65 keygen",
            "PQC-SIG",
            len(sig_pk),
            len(sig_sk),
            0,
            lambda: _sig_keygen(),
        ),
        (
            "ML-DSA-65 signing",
            "PQC-SIG",
            0,
            len(sig_sk),
            len(mldsa_sig),
            lambda: _sig_sign(sample_msg, sig_sk),
        ),
        (
            "ML-DSA-65 verification",
            "PQC-SIG",
            len(sig_pk),
            0,
            len(mldsa_sig),
            lambda: _sig_verify(sample_msg, mldsa_sig, sig_pk),
        ),
        (
            "X25519 keygen",
            "Classical-KEX",
            32,
            32,
            0,
            lambda: x25519.X25519PrivateKey.generate(),
        ),
        (
            "X25519 ECDH exchange",
            "Classical-KEX",
            32,
            32,
            32,
            lambda: x_sk.exchange(x_peer_pk),
        ),
        (
            "Ed25519 keygen",
            "Classical-SIG",
            32,
            32,
            0,
            lambda: ed25519.Ed25519PrivateKey.generate(),
        ),
        (
            "Ed25519 signing",
            "Classical-SIG",
            0,
            32,
            len(ed_sig),
            lambda: ed_sk.sign(sample_msg),
        ),
        (
            "Ed25519 verification",
            "Classical-SIG",
            32,
            0,
            len(ed_sig),
            lambda: ed_pk.verify(ed_sig, sample_msg),
        ),
        (
            "AES-256-GCM + HKDF encrypt (1.1KB)",
            "Symmetric-AEAD",
            0,
            32,
            len(aes_sealed["ciphertext"]),
            lambda: encrypt(sample_msg, aes_secret, b"aad"),
        ),
        (
            "AES-256-GCM + HKDF decrypt (1.1KB)",
            "Symmetric-AEAD",
            0,
            32,
            len(aes_sealed["ciphertext"]),
            lambda: decrypt(aes_sealed["ciphertext"], aes_secret, aes_sealed["kdf_salt"], aes_sealed["nonce"], b"aad"),
        ),
    ]

    rows = []
    for name, family, pk_b, sk_b, art_b, fn in specs:
        stats = measure_op(fn, trials=trials, warmup=warmup)
        rows.append({
            "operation": name,
            "family": family,
            "trials": trials,
            "public_key_bytes": pk_b,
            "secret_key_bytes": sk_b,
            "artifact_bytes": art_b,
            **stats,
        })
    return rows


def _kem_keygen():
    with oqs.KeyEncapsulation(KEM_ALGORITHM) as obj:
        obj.generate_keypair()


def _kem_encaps(pk: bytes):
    with oqs.KeyEncapsulation(KEM_ALGORITHM) as obj:
        obj.encap_secret(pk)


def _kem_decaps(ct: bytes, sk: bytes):
    with oqs.KeyEncapsulation(KEM_ALGORITHM, secret_key=sk) as obj:
        obj.decap_secret(ct)


def _sig_keygen():
    with oqs.Signature(SIG_ALGORITHM) as obj:
        obj.generate_keypair()


def _sig_sign(msg: bytes, sk: bytes):
    with oqs.Signature(SIG_ALGORITHM, secret_key=sk) as obj:
        obj.sign(msg)


def _sig_verify(msg: bytes, sig: bytes, pk: bytes):
    with oqs.Signature(SIG_ALGORITHM) as obj:
        obj.verify(msg, sig, pk)


def _seal_classical_envelope(manifest: dict, recipient_x_pk, sender_ed_sk) -> dict:
    plaintext = canonical_json_bytes(manifest)
    eph_sk = x25519.X25519PrivateKey.generate()
    eph_pk_bytes = eph_sk.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    shared = eph_sk.exchange(recipient_x_pk)
    salt = os.urandom(16)
    nonce = os.urandom(12)
    aes_key = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=b"CargoOpt3D manifest v1").derive(shared)
    aad = b"CargoOpt3D manifest envelope v1"
    ct = AESGCM(aes_key).encrypt(nonce, plaintext, aad)
    envelope = {
        "format_version": FORMAT_VERSION,
        "kem_algorithm": "X25519",
        "signature_algorithm": "Ed25519",
        "kdf": "HKDF-SHA256",
        "aead": "AES-256-GCM",
        "aad": base64.b64encode(aad).decode("ascii"),
        "kem_ciphertext": base64.b64encode(eph_pk_bytes).decode("ascii"),
        "kdf_salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ct).decode("ascii"),
    }
    signed_bytes = canonical_json_bytes({k: envelope[k] for k in envelope})
    envelope["signature"] = base64.b64encode(sender_ed_sk.sign(signed_bytes)).decode("ascii")
    return envelope


def _open_classical_envelope(envelope: dict, recipient_x_sk, sender_ed_pk) -> dict:
    sig_bytes = base64.b64decode(envelope["signature"])
    fields = {k: envelope[k] for k in (
        "format_version", "kem_algorithm", "signature_algorithm",
        "kdf", "aead", "aad", "kem_ciphertext", "kdf_salt", "nonce", "ciphertext",
    )}
    sender_ed_pk.verify(sig_bytes, canonical_json_bytes(fields))
    eph_pk = x25519.X25519PublicKey.from_public_bytes(base64.b64decode(envelope["kem_ciphertext"]))
    shared = recipient_x_sk.exchange(eph_pk)
    salt = base64.b64decode(envelope["kdf_salt"])
    nonce = base64.b64decode(envelope["nonce"])
    aad = base64.b64decode(envelope["aad"])
    ct = base64.b64decode(envelope["ciphertext"])
    aes_key = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=b"CargoOpt3D manifest v1").derive(shared)
    plaintext = AESGCM(aes_key).decrypt(nonce, ct, aad)
    return json.loads(plaintext.decode("utf-8"))


def _build_manifest_of_size(package_count: int) -> dict:
    container = Container("C40_SCALE", 12030, 2350, 2390, 50000.0)
    packages = [
        Package(f"P{i:04d}", 600 + (i % 5) * 100, 400 + (i % 4) * 50, 350 + (i % 3) * 50, 25.0 + (i % 10) * 5.0, True)
        for i in range(1, package_count + 1)
    ]
    placements, unplaced = first_fit_decreasing(container, packages)
    # Include all package entries in manifest metadata if unplaced so manifest scales reliably.
    return create_manifest(
        container.__dict__,
        [p.__dict__ for p in placements] + [
            {"package_id": pid, "x": 0, "y": 0, "z": 0, "length": 0, "width": 0, "height": 0, "status": "unplaced"}
            for pid in unplaced
        ],
        {"package_count": package_count, "method": "Classical FFD"},
    )


def benchmark_manifest_scaling(package_counts: list[int], trials: int, warmup: int) -> list[dict]:
    with oqs.KeyEncapsulation(KEM_ALGORITHM) as kem:
        kem_pk = bytes(kem.generate_keypair())
        kem_sk = bytes(kem.export_secret_key())
    with oqs.Signature(SIG_ALGORITHM) as sig:
        sig_pk = bytes(sig.generate_keypair())
        sig_sk = bytes(sig.export_secret_key())

    x_sk = x25519.X25519PrivateKey.generate()
    x_pk = x_sk.public_key()
    ed_sk = ed25519.Ed25519PrivateKey.generate()
    ed_pk = ed_sk.public_key()

    rows = []
    for n_pkgs in package_counts:
        manifest = _build_manifest_of_size(n_pkgs)
        plaintext_bytes = len(canonical_json_bytes(manifest))

        pqc_env, pqc_details = seal_manifest_with_details(manifest, kem_pk, sig_sk)
        cl_env = _seal_classical_envelope(manifest, x_pk, ed_sk)
        cl_json_bytes = len(canonical_json_bytes(cl_env))

        pqc_seal_stats = measure_op(
            lambda m=manifest: seal_manifest_with_details(m, kem_pk, sig_sk),
            trials=trials, warmup=warmup,
        )
        pqc_open_stats = measure_op(
            lambda e=pqc_env: open_manifest_with_details(e, kem_sk, sig_pk),
            trials=trials, warmup=warmup,
        )
        cl_seal_stats = measure_op(
            lambda m=manifest: _seal_classical_envelope(m, x_pk, ed_sk),
            trials=trials, warmup=warmup,
        )
        cl_open_stats = measure_op(
            lambda e=cl_env: _open_classical_envelope(e, x_sk, ed_pk),
            trials=trials, warmup=warmup,
        )

        # Raw binary wire size (without base64/JSON field-name framing):
        # KEM_ct (1088) + salt (16) + nonce (12) + AAD (31) + AEAD_ct + ML-DSA_sig (3309)
        pqc_raw_wire_bytes = (
            pqc_details["kem_ciphertext_bytes"]
            + 16
            + 12
            + 31
            + pqc_details["aead_ciphertext_bytes"]
            + pqc_details["signature_bytes"]
        )
        pqc_json_bytes = pqc_details["envelope_json_bytes"]

        rows.append({
            "package_count": n_pkgs,
            "plaintext_bytes": plaintext_bytes,
            "pqc_kem_ct_bytes": pqc_details["kem_ciphertext_bytes"],
            "pqc_signature_bytes": pqc_details["signature_bytes"],
            "pqc_aead_ct_bytes": pqc_details["aead_ciphertext_bytes"],
            "pqc_raw_wire_bytes": pqc_raw_wire_bytes,
            "pqc_envelope_json_bytes": pqc_json_bytes,
            "pqc_overhead_bytes": pqc_json_bytes - plaintext_bytes,
            "pqc_expansion_ratio": round(pqc_json_bytes / plaintext_bytes, 4),
            "classical_envelope_json_bytes": cl_json_bytes,
            "classical_overhead_bytes": cl_json_bytes - plaintext_bytes,
            "classical_expansion_ratio": round(cl_json_bytes / plaintext_bytes, 4),
            "pqc_vs_classical_extra_bytes": pqc_json_bytes - cl_json_bytes,
            "pqc_seal_mean_ms": pqc_seal_stats["mean_ms"],
            "pqc_seal_stdev_ms": pqc_seal_stats["stdev_ms"],
            "pqc_seal_peak_alloc_kb": pqc_seal_stats["peak_python_alloc_kb"],
            "pqc_open_mean_ms": pqc_open_stats["mean_ms"],
            "pqc_open_stdev_ms": pqc_open_stats["stdev_ms"],
            "pqc_open_peak_alloc_kb": pqc_open_stats["peak_python_alloc_kb"],
            "classical_seal_mean_ms": cl_seal_stats["mean_ms"],
            "classical_open_mean_ms": cl_open_stats["mean_ms"],
        })
    return rows


def benchmark_client_server(package_counts: list[int], trials: int, warmup: int) -> list[dict]:
    with oqs.KeyEncapsulation(KEM_ALGORITHM) as kem:
        kem_pk = bytes(kem.generate_keypair())
        kem_sk = bytes(kem.export_secret_key())
    with oqs.Signature(SIG_ALGORITHM) as sig:
        sig_pk = bytes(sig.generate_keypair())
        sig_sk = bytes(sig.export_secret_key())

    rows = []
    with running_server({"cargoopt3d-dispatcher": sig_pk}, (kem_pk, kem_sk)) as (_, url):
        for n_pkgs in package_counts:
            manifest = _build_manifest_of_size(n_pkgs)
            for _ in range(warmup):
                run_client_session(url, manifest, sig_sk)

            fetch_times, seal_times, rtt_times, server_times, e2e_times = [], [], [], [], []
            wire_bytes = 0
            plaintext_bytes = 0
            for _ in range(trials):
                t0 = time.perf_counter_ns()
                res = run_client_session(url, manifest, sig_sk)
                e2e_ms = (time.perf_counter_ns() - t0) / 1e6
                assert res["accepted"] and res["shared_secret_match"]
                fetch_times.append(res["fetch_pk_ms"])
                seal_times.append(res["seal_details"]["total_seal_ms"])
                rtt_times.append(res["submit_rtt_ms"])
                server_times.append(res["server_response"]["server_total_ms"])
                e2e_times.append(e2e_ms)
                wire_bytes = res["server_response"]["envelope_wire_bytes"]
                plaintext_bytes = res["seal_details"]["plaintext_bytes"]

            ordered_e2e = sorted(e2e_times)
            rows.append({
                "package_count": n_pkgs,
                "trials": trials,
                "plaintext_bytes": plaintext_bytes,
                "wire_request_bytes": wire_bytes,
                "fetch_pk_mean_ms": round(statistics.mean(fetch_times), 4),
                "client_seal_mean_ms": round(statistics.mean(seal_times), 4),
                "http_submit_rtt_mean_ms": round(statistics.mean(rtt_times), 4),
                "server_open_mean_ms": round(statistics.mean(server_times), 4),
                "end_to_end_mean_ms": round(statistics.mean(e2e_times), 4),
                "end_to_end_stdev_ms": round(statistics.stdev(e2e_times), 4) if len(e2e_times) > 1 else 0.0,
                "end_to_end_p95_ms": round(_percentile(ordered_e2e, 95.0), 4),
            })
    return rows


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description="CargoOpt3D PQC performance & overhead study")
    parser.add_argument("--trials", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--out-dir", default="results")
    args = parser.parse_args()
    if args.trials < 2:
        parser.error("Use at least 2 trials")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    setup = collect_experimental_setup(args.trials, args.warmup)
    (out_dir / "experimental_setup.json").write_text(json.dumps(setup, indent=2), encoding="utf-8")

    prim_rows = benchmark_primitives(args.trials, args.warmup)
    _write_csv(out_dir / "pqc_benchmark.csv", prim_rows)

    scaling_rows = benchmark_manifest_scaling([5, 12, 25, 50, 100, 250], args.trials, args.warmup)
    _write_csv(out_dir / "pqc_manifest_scaling.csv", scaling_rows)

    cs_rows = benchmark_client_server([12, 50, 250], trials=min(args.trials, 20), warmup=args.warmup)
    _write_csv(out_dir / "pqc_client_server_benchmark.csv", cs_rows)

    print(f"Saved experimental setup to {out_dir / 'experimental_setup.json'}")
    print(f"Saved primitive benchmark to {out_dir / 'pqc_benchmark.csv'}")
    print(f"Saved manifest scaling study to {out_dir / 'pqc_manifest_scaling.csv'}")
    print(f"Saved client-server benchmark to {out_dir / 'pqc_client_server_benchmark.csv'}")
    print("\n--- Primitive Summary ---")
    for r in prim_rows:
        print(
            f"{r['operation']:34s} | {r['mean_ms']:7.3f} ± {r['stdev_ms']:6.3f} ms | "
            f"pk={r['public_key_bytes']}B sk={r['secret_key_bytes']}B art={r['artifact_bytes']}B | "
            f"mem={r['peak_python_alloc_kb']:.1f} KB"
        )
    print("\n--- Manifest Scaling Summary ---")
    for r in scaling_rows:
        print(
            f"pkgs={r['package_count']:3d} | plain={r['plaintext_bytes']:6d}B | "
            f"PQC={r['pqc_envelope_json_bytes']:6d}B ({r['pqc_expansion_ratio']:.2f}x) | "
            f"Classical={r['classical_envelope_json_bytes']:6d}B ({r['classical_expansion_ratio']:.2f}x) | "
            f"seal={r['pqc_seal_mean_ms']:.3f}ms open={r['pqc_open_mean_ms']:.3f}ms"
        )


if __name__ == "__main__":
    main()
