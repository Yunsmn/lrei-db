"""TAG_b: the LREI-DB defense. Random encryption plus a short keyed tag for the index.

Each value v is stored as two columns:

- country_ct  = AES-256-GCM(k_enc, v) with a fresh nonce: equal values give unrelated
  ciphertexts, so this column leaks nothing (same as the random scheme).
- country_tag = the first b bits of HMAC-SHA256(k_tag, v), packed big-endian into
  ceil(b/8) bytes (bytea). This is the only signal the index can use.

With 2^b < number of distinct values, several values share a tag: the server (and the
attacker) only sees merged frequencies. A lookup fetches every row with the value's tag
through the index, then the client decrypts them and drops the false positives.
There are never false negatives: every row holding v carries tag(v).

Frozen interface (issue #7), version 1:
    TagCipher(master: bytes, bits: int)
    .encrypt(value) -> (ciphertext: bytes, tag: bytes)
    .decrypt(ciphertext) -> str
    .tag(value) -> bytes
    .search_tokens(value) -> list[bytes]   # tags to look up; one tag in the basic scheme
Keys are derived from the 96-byte master key with HKDF-SHA256, so TAG keys are independent of
the keys of the random and deterministic schemes.
"""

import hashlib
import hmac
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

INTERFACE_VERSION = 1
DEFAULT_BITS = 4  # used by make load; experiments sweep b
MIN_BITS = 1
MAX_BITS = 32
GCM_NONCE_BYTES = 12
KEY_BYTES = 32
INFO_ENC = b"lrei-db/tag/v1/enc"
INFO_TAG = b"lrei-db/tag/v1/tag"


def derive_key(master: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=KEY_BYTES, salt=None, info=info).derive(master)


def truncate_bits(digest: bytes, bits: int) -> bytes:
    """Keep the first `bits` bits of digest, packed big-endian into ceil(bits/8) bytes."""
    if not MIN_BITS <= bits <= MAX_BITS:
        raise ValueError(f"bits must be in {MIN_BITS}..{MAX_BITS}, got {bits}")
    n_bytes = (bits + 7) // 8
    value = int.from_bytes(digest[:n_bytes], "big") >> (8 * n_bytes - bits)
    return value.to_bytes(n_bytes, "big")


class TagCipher:
    def __init__(self, master: bytes, bits: int) -> None:
        truncate_bits(bytes(4), bits)  # validate bits before deriving keys
        self.bits = bits
        self._aead = AESGCM(derive_key(master, INFO_ENC))
        self._tag_key = derive_key(master, INFO_TAG)

    def tag(self, value: str) -> bytes:
        digest = hmac.new(self._tag_key, value.encode(), hashlib.sha256).digest()
        return truncate_bits(digest, self.bits)

    def encrypt(self, value: str) -> tuple[bytes, bytes]:
        nonce = os.urandom(GCM_NONCE_BYTES)
        return nonce + self._aead.encrypt(nonce, value.encode(), None), self.tag(value)

    def decrypt(self, ciphertext: bytes) -> str:
        nonce, body = ciphertext[:GCM_NONCE_BYTES], ciphertext[GCM_NONCE_BYTES:]
        return self._aead.decrypt(nonce, body, None).decode()

    def search_tokens(self, value: str) -> list[bytes]:
        return [self.tag(value)]
