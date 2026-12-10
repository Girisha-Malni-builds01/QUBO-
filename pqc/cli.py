"""Command-line tools for the CargoOpt3D PQC manifest demo."""
import argparse
import json
from pathlib import Path

from .key_store import generate_and_save_keys, load_key
from .manifest import seal_manifest, open_manifest, read_json, write_json, create_manifest


def main():
    parser = argparse.ArgumentParser(description="CargoOpt3D post-quantum manifest security demo")
    sub = parser.add_subparsers(dest="command", required=True)

    p_keygen = sub.add_parser("keygen", help="Generate ML-KEM and ML-DSA demo keys")
    p_keygen.add_argument("--out", default="pqc_keys")

    p_make = sub.add_parser("make-manifest", help="Create a manifest from a CargoOpt3D packing export")
    p_make.add_argument("--packing", required=True)
    p_make.add_argument("--out", default="results/manifest.json")

    p_seal = sub.add_parser("seal", help="Encrypt and sign a JSON manifest")
    p_seal.add_argument("--manifest", required=True)
    p_seal.add_argument("--keys", default="pqc_keys")
    p_seal.add_argument("--out", default="results/secure_manifest.json")

    p_open = sub.add_parser("open", help="Verify and decrypt a secure manifest")
    p_open.add_argument("--envelope", required=True)
    p_open.add_argument("--keys", default="pqc_keys")
    p_open.add_argument("--out", default="results/verified_manifest.json")

    args = parser.parse_args()
    if args.command == "keygen":
        directory = generate_and_save_keys(args.out)
        print(f"Demo keys generated in: {directory}")
        print("Keep *_secret.b64 files private; distribute public keys through a trusted channel.")
    elif args.command == "make-manifest":
        packing = read_json(args.packing)
        manifest = create_manifest(packing.get("container", {}), packing.get("placements", []),
                                   {"source": "CargoOpt3D packing export"})
        write_json(args.out, manifest)
        print(f"Manifest written to: {args.out}")
    elif args.command == "seal":
        manifest = read_json(args.manifest)
        kem_public = load_key(args.keys, "recipient_kem_public.b64")
        sig_secret = load_key(args.keys, "sender_mldsa_secret.b64")
        envelope = seal_manifest(manifest, kem_public, sig_secret)
        write_json(args.out, envelope)
        print(f"Encrypted and signed envelope written to: {args.out}")
    elif args.command == "open":
        envelope = read_json(args.envelope)
        kem_secret = load_key(args.keys, "recipient_kem_secret.b64")
        sig_public = load_key(args.keys, "sender_mldsa_public.b64")
        manifest = open_manifest(envelope, kem_secret, sig_public)
        write_json(args.out, manifest)
        print(f"Signature verified; manifest decrypted to: {args.out}")


if __name__ == "__main__":
    main()
