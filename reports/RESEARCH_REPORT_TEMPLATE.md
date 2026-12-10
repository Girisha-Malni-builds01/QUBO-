# Post-Quantum Secure Logistics Manifest System

## Abstract
Describe the prototype as a hybrid encryption and digital-signature integration for CargoOpt3D manifests. Do not claim new cryptographic primitives, formal security proofs, production readiness or quantum advantage.

## 1. Problem and motivation
- Logistics manifests contain operational data that require confidentiality and integrity.
- Long-lived confidentiality and future quantum-capable adversaries motivate evaluation of standardised post-quantum cryptography.
- Scope: prototype integration and performance characterisation, not a production deployment.

## 2. System architecture
- CargoOpt3D produces a JSON loading manifest.
- Recipient publishes an ML-KEM-768 public key.
- Sender encapsulates a shared secret.
- HKDF-SHA256 derives an AES-256-GCM key.
- Sender encrypts the manifest and signs the envelope with ML-DSA-65.
- Receiver verifies the signature using a pre-authenticated sender public key, decapsulates, derives the key and decrypts.

## 3. Cryptographic choices
Explain NIST FIPS 203 (ML-KEM), FIPS 204 (ML-DSA), HKDF-SHA256 and AES-256-GCM. Explain that the KEM provides key establishment, not direct bulk encryption. Public-key authentication and key distribution remain external trust responsibilities.

## 4. Implementation
Record operating system, CPU, Python version, liboqs version, OQS Python binding version, cryptography version and source commit. Describe key storage and threat model.

## 5. Experimental methodology
- At least 30 trials for each operation where practical.
- Report mean, standard deviation, minimum and maximum latency.
- Record public-key, secret-key, ciphertext and signature sizes.
- Separate cold-start/build time from steady-state cryptographic operation time.
- Record hardware and software configuration.
- Do not compare unlike operations or present one machine's measurements as universal.

## 6. Results
Insert measured values from `results/pqc_benchmark.csv`. Do not invent or estimate results. Include tables and plots with units.

## 7. Functional and tamper tests
Report ML-KEM shared-secret equality, ML-DSA valid/invalid signature tests, AES-GCM authentication failure on ciphertext modification, and full envelope verification/decryption tests.

## 8. Limitations and security considerations
- Uses established library implementations; this is not a novel cryptographic construction.
- No formal security proof or independent cryptographic audit.
- Demo private keys are stored as base64 files with restrictive local permissions, not encrypted at rest; do not use this key storage in production.
- Public-key authenticity must be established out of band (PKI, certificates, pinned fingerprints or another trusted mechanism).
- No replay protection, sender identity lifecycle, key rotation, revocation, HSM integration or secure backup.
- Timing measurements are environment-dependent and not constant-time audits.
- CargoOpt3D packing constraints are simplified and do not establish real cargo safety.

## 9. Conclusion and future work
Summarise measured integration overhead and propose authenticated key distribution, replay protection, secure key storage, protocol review and deployment testing.
