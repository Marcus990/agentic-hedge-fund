"""A link that opens the app with the pairing details filled in, drawn as a QR code.

The link only fills in the form. The owner still checks it and pairs with Face ID.
"""

import io
from urllib.parse import urlencode

import segno

APP_SCHEME = "paperfund"
"""The same as `scheme` in `mobile/app.json`."""

_WHITE_ON_BLACK = "\033[97;40m"
_RESET = "\033[0m"


def pairing_link(address: str, code: str) -> str:
    return f"{APP_SCHEME}://pair?{urlencode({'address': address, 'code': code})}"


def draw_qr(text: str) -> str:
    """Fixed colours keep it readable for a camera in light and dark terminals."""
    drawing = io.StringIO()
    segno.make_qr(text).terminal(out=drawing, compact=True)
    return "\n".join(f"{_WHITE_ON_BLACK}{line}{_RESET}" for line in drawing.getvalue().splitlines())
