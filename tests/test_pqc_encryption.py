from pqc.encryption import encrypt, decrypt


def test_aes_gcm_round_trip():
    secret = b"s" * 32
    message = b"test cargo manifest"
    sealed = encrypt(message, secret, b"associated-data")
    recovered = decrypt(sealed["ciphertext"], secret, sealed["kdf_salt"],
                        sealed["nonce"], b"associated-data")
    assert recovered == message


def test_aes_gcm_rejects_tampering():
    import pytest
    from cryptography.exceptions import InvalidTag
    secret = b"s" * 32
    sealed = encrypt(b"manifest", secret)
    corrupted = bytearray(sealed["ciphertext"])
    corrupted[-1] ^= 1
    with pytest.raises(InvalidTag):
        decrypt(bytes(corrupted), secret, sealed["kdf_salt"], sealed["nonce"])
