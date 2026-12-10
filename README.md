# CargoOpt3D + PQC Secure Manifest System

A research-engineering proof of concept combining (1) classical/hybrid 3D container-loading optimisation and (2) a post-quantum cryptography (PQC) security layer for exported loading manifests.

## What is included

### CargoOpt3D optimisation
- CSV/JSON package input and configurable container dimensions/payload.
- Classical First-Fit Decreasing (FFD) placement heuristic.
- Reduced candidate-placement generation, QUBO selection with `dimod`, classical simulated annealing with `dwave-neal`, and classical repair.
- Independent boundary, overlap and payload validation; interactive Plotly 3D view.
- This simulated-annealing solver runs on a classical computer. It is not quantum hardware, PQC, or evidence of quantum advantage.

### PQC security workflow (Work 2–5)
- **ML-KEM-768 (NIST FIPS 203):** recipient key generation, sender encapsulation and recipient decapsulation.
- **HKDF-SHA256 + AES-256-GCM:** derive a symmetric key and encrypt/authenticate the manifest.
- **ML-DSA-65 (NIST FIPS 204):** sender signs the encrypted envelope; receiver verifies before decryption.
- CLI commands to generate keys, convert a CargoOpt3D packing export into a manifest, seal it, and verify/decrypt it.
- Tests for KEM round-trip, signature validity/tampering, authenticated-encryption tampering and full envelope flow.
- Repeatable microbenchmark for KEM/signature operation latency and key/ciphertext/signature sizes.
- Research report template with methodology and limitations.

## Requirements

Python 3.11+ is recommended. The OQS Python binding requires a C compiler, CMake, Git and a supported `liboqs` build. On macOS with Homebrew:

```bash
brew install cmake ninja openssl@3 git
```

## Installation (macOS/Linux)

From the project root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
pip install -r requirements.txt

# Install the maintained Open Quantum Safe Python binding.
# Version 0.16.0.2 includes a security fix; do not use earlier 0.16.0.x builds.
pip install -r requirements-pqc.txt
```

If the binding cannot find or build `liboqs`, follow the official build instructions at:
https://github.com/open-quantum-safe/liboqs-python

Verify the required algorithms are enabled:

```bash
python - <<'PY'
import oqs
print('liboqs:', oqs.oqs_version())
print('liboqs-python:', oqs.oqs_python_version())
print('ML-KEM-768 enabled:', 'ML-KEM-768' in oqs.get_enabled_kem_mechanisms())
print('ML-DSA-65 enabled:', 'ML-DSA-65' in oqs.get_enabled_sig_mechanisms())
PY
```

The app can still be launched without `dimod` installed; the classical baseline works independently. Install all requirements to use the QUBO workflow.

## Run the optimisation dashboard

```bash
streamlit run app.py
```

Upload a package CSV/JSON or use `data/sample_packages.json`. Run the FFD baseline and/or hybrid QUBO solver. Export a packing arrangement as JSON from the dashboard.

## Run the PQC client-server demo (Work 2 & 3)

Run an automated localhost client-server handshake (ML-KEM-768 key establishment + HKDF-SHA256 + AES-256-GCM encryption + ML-DSA-65 signing) and 6-vector tamper verification demonstration:

```bash
python -m pqc.demo --json-out results/pqc_demo_transcript.json
```

Or launch the receiver server and run CLI commands separately:

```bash
python -m pqc.server --host 127.0.0.1 --port 8765 --keys pqc_keys
```

## Run the PQC workflow (single-machine CLI)

Run these commands from the project root with `.venv` activated.

### 1. Generate demo recipient and sender keys

```bash
python -m pqc.cli keygen --out pqc_keys
```

This creates:
- `recipient_kem_public.b64` and `recipient_kem_secret.b64`
- `sender_mldsa_public.b64` and `sender_mldsa_secret.b64`

The private keys are written with restrictive local file permissions where supported. They are **not encrypted at rest**. These are demonstration keys only. Never commit or share the `pqc_keys/` directory.

### 2. Convert a CargoOpt3D export to a manifest

Assuming you exported `results/classical_packing.json` from the dashboard:

```bash
python -m pqc.cli make-manifest \
  --packing results/classical_packing.json \
  --out results/manifest.json
```

The same command works with a hybrid packing export. The manifest contains the container, placements and metadata.

### 3. Encrypt and sign the manifest

```bash
python -m pqc.cli seal \
  --manifest results/manifest.json \
  --keys pqc_keys \
  --out results/secure_manifest.json
```

### 4. Verify and decrypt at the receiver

```bash
python -m pqc.cli open \
  --envelope results/secure_manifest.json \
  --keys pqc_keys \
  --out results/verified_manifest.json
```

The receiver verifies the ML-DSA signature before attempting KEM decapsulation and AES-GCM decryption. In this single-machine demonstration, both parties' key files are in one directory for convenience. In a real deployment, the sender must obtain an authenticated recipient KEM public key, and the receiver must obtain an authenticated sender signing public key through a trusted channel (e.g. a managed PKI or pinned key fingerprint).

## Tests

```bash
python -m pytest -q
```

Tests requiring `liboqs-python` are skipped if `oqs` is unavailable. AES-GCM tests still run if `cryptography` is installed. For full PQC coverage, install and verify OQS first.

## Performance evaluation (Work 1 & 4)

Run the multi-scenario CargoOpt3D optimiser and reproducibility benchmark:

```bash
python -m src.evaluation.benchmark --seeds 11 22 33 44 55 --reads 50 --out results/cargoopt3d_benchmark.csv
```

Run the PQC primitive, memory, manifest-scaling, and localhost client-server overhead study:

```bash
python -m experiments.benchmark_pqc --trials 30 --warmup 3 --out-dir results
```

This generates `results/experimental_setup.json`, `results/pqc_benchmark.csv`, `results/pqc_manifest_scaling.csv`, and `results/pqc_client_server_benchmark.csv`.

## Research report & limitations (Work 5)

- Full research report with measured results: `reports/RESEARCH_REPORT.md`
- CargoOpt3D modeling assumptions & limitations: `docs/CARGOOPT3D_LIMITATIONS.md`

## Cryptographic design

1. Recipient generates an ML-KEM-768 key pair and shares its public key over an authenticated channel.
2. Sender encapsulates to that public key, obtaining a KEM ciphertext and shared secret.
3. HKDF-SHA256 derives a 256-bit AES key from the shared secret and fresh salt.
4. AES-256-GCM encrypts and authenticates the canonical JSON manifest.
5. Sender signs the envelope fields with ML-DSA-65.
6. Receiver verifies the signature using a trusted sender public key, decapsulates the KEM ciphertext, derives the AES key and decrypts.

The KEM is for key establishment, not bulk data encryption. AES-GCM provides confidentiality and ciphertext integrity. ML-DSA provides a digital signature. The signature's authenticity depends on authentic distribution of the sender's public key.

## Important limitations and responsible interpretation

- Uses standardised algorithms through an external library; it is not a new cryptographic construction or independent implementation.
- No formal security proof, independent audit, certification or production-readiness claim.
- Demo private keys are not encrypted at rest. Production systems need a secure keystore/HSM, access control, rotation, backup and revocation procedures.
- No replay protection, certificate validation, sender identity lifecycle, network protocol, TLS integration or key rotation is implemented.
- Public keys in this demo must be authenticated out of band. Embedding a public key in an envelope does not establish trust.
- Timing measurements depend on hardware, compiler, library build and environment. They do not establish constant-time behavior.
- CargoOpt3D only models axis-aligned cuboids, geometry and payload. It is not certified for real cargo operations and omits stability, load-bearing, centre-of-gravity, lashing and hazardous-material constraints.
- The simulated annealing solver is classical; no quantum hardware or quantum advantage is claimed.

## Suggested research questions

1. What is the computational and communication overhead of ML-KEM-768 and ML-DSA-65 for manifests of different sizes?
2. How does manifest size affect end-to-end seal/open latency?
3. What is the overhead relative to an equivalent classical cryptographic baseline, with equivalent security functions and clearly stated assumptions?
4. How should key authentication, replay protection and key lifecycle management be incorporated into a deployable protocol?
