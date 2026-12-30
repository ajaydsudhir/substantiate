"""Encryption at rest for upload blobs (AES-GCM, ADR 0025).

A sealed blob is `nonce (12 bytes) || ciphertext || tag (16 bytes)`. The content hash
is the associated data, so a blob moved or renamed to another hash fails to open. A
fresh random nonce is used for every seal.

The key comes from `SUBSTANTIATE_DATA_KEY`: 32 random bytes, base64url-encoded. Losing
the key makes stored uploads unreadable; the key is never written to the repository or
to logs.
"""

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY_BYTES = 32
NONCE_BYTES = 12


class BlobError(Exception):
    """A sealed blob would not open: wrong key, wrong hash, or altered bytes."""


def load_key(encoded: str) -> bytes:
    """Decode the key. Raises ValueError unless it is 32 bytes of base64url."""
    try:
        key = base64.urlsafe_b64decode(encoded)
    except (binascii.Error, ValueError) as error:
        raise ValueError("SUBSTANTIATE_DATA_KEY is not valid base64url") from error
    if len(key) != KEY_BYTES:
        raise ValueError("SUBSTANTIATE_DATA_KEY must decode to 32 bytes")
    return key


def seal(key: bytes, plaintext: bytes, digest: str) -> bytes:
    nonce = os.urandom(NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, digest.encode())


def open_sealed(key: bytes, sealed: bytes, digest: str) -> bytes:
    if len(sealed) < NONCE_BYTES:
        raise BlobError("sealed blob is too short")
    nonce, body = sealed[:NONCE_BYTES], sealed[NONCE_BYTES:]
    try:
        return AESGCM(key).decrypt(nonce, body, digest.encode())
    except InvalidTag as error:
        raise BlobError("sealed blob did not authenticate") from error
