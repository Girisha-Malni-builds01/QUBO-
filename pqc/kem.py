"""ML-KEM key generation, encapsulation and decapsulation via liboqs."""
from .oqs_support import require_oqs

KEM_ALGORITHM = "ML-KEM-768"


def generate_keypair():
    oqs = require_oqs()
    with oqs.KeyEncapsulation(KEM_ALGORITHM) as kem:
        public_key = kem.generate_keypair()
        secret_key = kem.export_secret_key()
    return bytes(public_key), bytes(secret_key)


def encapsulate(public_key: bytes):
    oqs = require_oqs()
    with oqs.KeyEncapsulation(KEM_ALGORITHM) as kem:
        ciphertext, shared_secret = kem.encap_secret(bytes(public_key))
    return bytes(ciphertext), bytes(shared_secret)


def decapsulate(ciphertext: bytes, secret_key: bytes):
    oqs = require_oqs()
    with oqs.KeyEncapsulation(KEM_ALGORITHM, secret_key=bytes(secret_key)) as kem:
        shared_secret = kem.decap_secret(bytes(ciphertext))
    return bytes(shared_secret)
