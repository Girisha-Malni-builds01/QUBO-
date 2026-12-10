"""ML-DSA signing and verification via liboqs."""
from .oqs_support import require_oqs

SIG_ALGORITHM = "ML-DSA-65"


def generate_keypair():
    oqs = require_oqs()
    with oqs.Signature(SIG_ALGORITHM) as signer:
        public_key = signer.generate_keypair()
        secret_key = signer.export_secret_key()
    return bytes(public_key), bytes(secret_key)


def sign(message: bytes, secret_key: bytes) -> bytes:
    oqs = require_oqs()
    with oqs.Signature(SIG_ALGORITHM, secret_key=bytes(secret_key)) as signer:
        signature = signer.sign(bytes(message))
    return bytes(signature)


def verify(message: bytes, signature: bytes, public_key: bytes) -> bool:
    oqs = require_oqs()
    with oqs.Signature(SIG_ALGORITHM) as verifier:
        return bool(verifier.verify(bytes(message), bytes(signature), bytes(public_key)))
