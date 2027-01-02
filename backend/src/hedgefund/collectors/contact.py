"""Who to write to about our requests. The SEC and Wikimedia ask automated clients to say."""

import re

from hedgefund.config import Settings

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class ContactError(RuntimeError):
    """No usable address is set."""


def user_agent(settings: Settings) -> str:
    """Names the owner's contact. Use it only for sources that ask for one."""
    email = settings.contact_email
    if email is None:
        raise ContactError(
            "set HEDGEFUND_CONTACT_EMAIL: the SEC and Wikimedia require automated clients "
            "to give a contact"
        )
    if not _EMAIL.fullmatch(email):
        raise ContactError("HEDGEFUND_CONTACT_EMAIL is not an email address")
    return f"hedgefund-research/1.0 ({email})"
