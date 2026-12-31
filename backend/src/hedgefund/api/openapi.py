"""Prints the API schema, from which the mobile app generates its types.

Run `python -m hedgefund.api.openapi > ../docs/openapi.json` after changing a route.
"""

import json
from contextlib import nullcontext

from hedgefund.api.app import create_app
from hedgefund.api.dependencies import DependencyProvider


def render_schema() -> str:
    provider: DependencyProvider = nullcontext  # type: ignore[assignment]  # never opened
    return json.dumps(create_app(provider).openapi(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":  # pragma: no cover
    print(render_schema(), end="")
