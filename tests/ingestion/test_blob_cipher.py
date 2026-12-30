"""Encryption at rest for upload blobs: AES-GCM, bound to the content hash."""

import base64
import hashlib

import pytest
from cryptography.exceptions import InvalidTag

from substantiate.ingestion.blob_cipher import BlobError, load_key, open_sealed, seal

KEY = bytes(range(32))
PLAINTEXT = b"sensitive account statement 1234\n"
DIGEST = hashlib.sha256(PLAINTEXT).hexdigest()


def test_a_sealed_blob_opens_to_the_same_bytes() -> None:
    assert open_sealed(KEY, seal(KEY, PLAINTEXT, DIGEST), DIGEST) == PLAINTEXT


def test_the_stored_form_hides_the_plaintext() -> None:
    assert PLAINTEXT not in seal(KEY, PLAINTEXT, DIGEST)


def test_each_seal_uses_a_new_nonce() -> None:
    assert seal(KEY, PLAINTEXT, DIGEST) != seal(KEY, PLAINTEXT, DIGEST)


def test_a_blob_moved_to_another_hash_is_refused() -> None:
    other = hashlib.sha256(b"other").hexdigest()
    with pytest.raises(BlobError):
        open_sealed(KEY, seal(KEY, PLAINTEXT, DIGEST), other)


def test_a_tampered_blob_is_refused() -> None:
    sealed = bytearray(seal(KEY, PLAINTEXT, DIGEST))
    sealed[-1] ^= 0x01
    with pytest.raises(BlobError):
        open_sealed(KEY, bytes(sealed), DIGEST)


def test_a_wrong_key_is_refused() -> None:
    with pytest.raises(BlobError):
        open_sealed(bytes(32), seal(KEY, PLAINTEXT, DIGEST), DIGEST)


def test_a_truncated_blob_is_refused() -> None:
    with pytest.raises(BlobError):
        open_sealed(KEY, b"short", DIGEST)


def test_load_key_accepts_base64_of_32_bytes() -> None:
    encoded = base64.urlsafe_b64encode(KEY).decode()
    assert load_key(encoded) == KEY


@pytest.mark.parametrize(
    "value", ["", "not base64!!", base64.b64encode(b"x" * 16).decode()]
)
def test_load_key_refuses_bad_keys(value: str) -> None:
    with pytest.raises(ValueError):
        load_key(value)


def test_invalid_tag_is_not_leaked_as_is() -> None:
    # The cryptography exception never reaches callers; BlobError replaces it.
    with pytest.raises(BlobError) as raised:
        open_sealed(KEY, bytes(28), DIGEST)
    assert not isinstance(raised.value, InvalidTag)
