import pytest
from api_support import Phone
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from hedgefund.approvals.encoding import decode_base64url, decode_public_key, encode_base64url


@pytest.mark.parametrize(
    "text",
    ["", "AA", "AAE=", "AAEC", "AAF", "A+E", "A E", "AAE\n", "AAé"],
    ids=["empty", "short", "padded", "long", "spare-bits", "plain-base64", "space", "newline", "é"],
)
def test_only_one_spelling_of_the_right_length_is_accepted(text: str) -> None:
    assert decode_base64url("AAE", length=2) == b"\x00\x01"
    with pytest.raises(ValueError, match="base64url"):
        decode_base64url(text, length=2)


def test_public_key_round_trips() -> None:
    phone = Phone()
    assert decode_public_key(phone.public_key) == phone.key.public_key()


def test_other_key_forms_are_rejected() -> None:
    key = Phone().key.public_key()
    compressed = key.public_bytes(Encoding.X962, PublicFormat.CompressedPoint)
    point = key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    hybrid = bytes([6 + point[-1] % 2]) + point[1:]
    off_curve = point[:-1] + bytes([point[-1] ^ 1])
    p384 = ec.generate_private_key(ec.SECP384R1()).public_key()
    other_curve = p384.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    for data in (compressed, hybrid, off_curve, other_curve, b"\x04" + bytes(64)):
        with pytest.raises(ValueError, match="must be"):
            decode_public_key(encode_base64url(data))
