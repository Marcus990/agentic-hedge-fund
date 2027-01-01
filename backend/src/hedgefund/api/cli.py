"""Phone commands, reached through `python -m hedgefund pair`.

Pairing starts here because access to the Mac is what proves who is asking, and
revoking works here because a lost phone may be the only paired device.
"""

import argparse
import sys
from collections.abc import Sequence
from contextlib import closing
from uuid import UUID

from hedgefund.api.pairing_link import draw_qr, pairing_link
from hedgefund.api.private_address import FindAddress, find_private_address
from hedgefund.approvals.pairing import PairingService
from hedgefund.approvals.refusals import RefusedError
from hedgefund.clock import Clock, SystemClock
from hedgefund.config import Settings
from hedgefund.db.connection import connect
from hedgefund.db.migrate import migrate


def main(
    arguments: Sequence[str],
    settings: Settings,
    clock: Clock,
    find_address: FindAddress = find_private_address,
) -> int:
    parser = argparse.ArgumentParser(prog="hedgefund")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pair", help="show a one-time code for a new phone")
    commands.add_parser("devices", help="list paired phones")
    commands.add_parser("revoke", help="block a phone").add_argument("device_id", type=UUID)
    options = parser.parse_args(arguments)

    with closing(connect(settings.database_path)) as connection:
        migrate(connection)
        pairing = PairingService(connection, clock)
        if options.command == "pair":
            created = pairing.create_code()
            print(f"Pairing code: {created.code}")
            print(f"Works once, until {created.expires_at:%H:%M:%S} UTC.")
            _show_link(find_address(), created.code)
        elif options.command == "devices":
            for device in pairing.devices():
                state = "active" if device.is_active else "revoked"
                print(f"{device.id}  {state:7}  {device.name}")
        else:
            try:
                pairing.revoke(options.device_id)
            except RefusedError as error:
                print(f"Not revoked: {error}", file=sys.stderr)
                return 1
            print("Revoked.")
    return 0


def _show_link(address: str | None, code: str) -> None:
    if address is None:
        print("No private Tailscale address was found, so enter the details in the app by hand.")
        return
    print(f"Address: {address}\n")
    print(draw_qr(pairing_link(address, code)))
    print("\nPoint the iPhone's camera at it, or enter the details in the app by hand.")


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:], Settings(), SystemClock()))
