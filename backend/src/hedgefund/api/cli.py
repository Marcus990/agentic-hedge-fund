"""Commands to run on the Mac: `python -m hedgefund.api.cli pair`.

Pairing starts here because access to the Mac is what proves who is asking, and
revoking works here because a lost phone may be the only paired device.
"""

import argparse
import sys
from collections.abc import Sequence
from contextlib import closing
from uuid import UUID

from hedgefund.approvals.pairing import PairingService
from hedgefund.approvals.refusals import RefusedError
from hedgefund.clock import Clock, SystemClock
from hedgefund.config import Settings
from hedgefund.db.connection import connect
from hedgefund.db.migrate import migrate


def main(arguments: Sequence[str], settings: Settings, clock: Clock) -> int:
    parser = argparse.ArgumentParser(prog="hedgefund.api.cli")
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


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:], Settings(), SystemClock()))
