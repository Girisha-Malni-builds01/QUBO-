"""Hybrid encryption: ML-KEM shared secret + HKDF + AES-256-GCM."""
import os
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def derive_aes_key(shared_secret: bytes, salt: bytes, context: bytes = b"CargoOpt3D manifest v1") -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=context).derive(shared_secret)


def encrypt(plaintext: bytes, shared_secret: bytes, associated_data: bytes = b""):
    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = derive_aes_key(shared_secret, salt)
    ciphertext = AESGCM(key).encrypt(nonce, bytes(plaintext), associated_data or None)
    return {"kdf_salt": salt, "nonce": nonce, "ciphertext": ciphertext}


def decrypt(ciphertext: bytes, shared_secret: bytes, salt: bytes, nonce: bytes,
            associated_data: bytes = b"") -> bytes:
    key = derive_aes_key(shared_secret, salt)
    return AESGCM(key).decrypt(nonce, bytes(ciphertext), associated_data or None)
