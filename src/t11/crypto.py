"""The two column-encryption schemes compared in T11.

- RandomCipher: AES-256-GCM, random 96-bit nonce per value (IND-CPA).
- DeterministicCipher: AES-256-SIV, no nonce: equal plaintexts -> equal ciphertexts.
"""

import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM, AESSIV

from t11.config import KEY_BYTES_SIV

GCM_NONCE_BYTES = 12


class RandomCipher:
    def __init__(self, key: bytes) -> None:
        self._aead = AESGCM(key)

    def encrypt(self, plaintext: str) -> bytes:
        nonce = os.urandom(GCM_NONCE_BYTES)
        return nonce + self._aead.encrypt(nonce, plaintext.encode(), None)

    def decrypt(self, blob: bytes) -> str:
        nonce, ct = blob[:GCM_NONCE_BYTES], blob[GCM_NONCE_BYTES:]
        return self._aead.decrypt(nonce, ct, None).decode()


class DeterministicCipher:
    def __init__(self, key: bytes) -> None:
        self._aead = AESSIV(key)

    def encrypt(self, plaintext: str) -> bytes:
        return self._aead.encrypt(plaintext.encode(), None)

    def decrypt(self, blob: bytes) -> str:
        return self._aead.decrypt(blob, None).decode()


def ciphers_from_master(master: bytes) -> tuple[RandomCipher, DeterministicCipher]:
    """Split one master key into independent keys for each scheme."""
    siv_key, gcm_key = master[:KEY_BYTES_SIV], master[KEY_BYTES_SIV:]
    return RandomCipher(gcm_key), DeterministicCipher(siv_key)
