"""Checks the test vectors that the mobile app also uses."""

import hashlib
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from hedgefund.approvals.encoding import encode_base64url
from hedgefund.approvals.signing import Purpose, SignedAction, signature_is_valid, signing_message
from hedgefund.domain.portfolio import OrderTicket

API_DOCS = Path(__file__).parents[3] / "docs" / "API.md"


def test_documented_vectors_match_the_code() -> None:
    block = API_DOCS.read_text(encoding="utf-8").split("```json test-vectors\n")[1]
    vectors = json.loads(block.split("```")[0])

    key = ec.derive_private_key(int(vectors["private_key_hex"], 16), ec.SECP256R1())
    point = key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    assert encode_base64url(point) == vectors["public_key"]

    ticket = OrderTicket.model_validate_json(vectors["canonical_order"])
    assert hashlib.sha256(vectors["canonical_order"].encode()).hexdigest() == ticket.digest()
    action = SignedAction(Purpose.ORDER_APPROVAL, str(ticket.id), ticket.digest(), "approve")
    message = signing_message(action, encode_base64url(bytes(range(32))))
    assert message.decode() == vectors["message"]
    assert hashlib.sha256(message).hexdigest() == vectors["message_sha256"]

    assert signature_is_valid(vectors["public_key"], message, vectors["valid_signature"])
    high_s = vectors["rejected_high_s_signature"]
    assert not signature_is_valid(vectors["public_key"], message, high_s)
