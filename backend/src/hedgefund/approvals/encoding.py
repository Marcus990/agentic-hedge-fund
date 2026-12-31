"""The exact text encodings shared with the phone. See docs/API.md."""

import base64

from cryptography.hazmat.primitives.asymmetric import ec

_PUBLIC_KEY_BYTES = 65
_UNCOMPRESSED_POINT = 0x04


def encode_base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def decode_base64url(text: str, *, length: int) -> bytes:
    """Decode unpadded base64url of a known length.

    Python's decoder forgives stray characters and spare bits. Encoding the
    result again and comparing leaves each value exactly one accepted spelling.
    """
    try:
        data = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except ValueError:
        data = b""
    if len(data) != length or encode_base64url(data) != text:
        raise ValueError(f"must be unpadded base64url of exactly {length} bytes")
    return data


def decode_public_key(text: str) -> ec.EllipticCurvePublicKey:
    """Read a P-256 key sent as an uncompressed SEC1 point."""
    point = decode_base64url(text, length=_PUBLIC_KEY_BYTES)
    if point[0] != _UNCOMPRESSED_POINT:
        raise ValueError("must be an uncompressed SEC1 point")
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
    except ValueError as error:
        raise ValueError("must be a point on P-256") from error
