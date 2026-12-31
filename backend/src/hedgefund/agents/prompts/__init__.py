"""Versioned instructions for each agent.

Never edit a version that has been used. Add a new file, so past answers can
still be traced to the exact instructions behind them.
"""

from dataclasses import dataclass
from importlib.resources import files


@dataclass(frozen=True)
class Prompt:
    parts: tuple[str, ...]
    """File names without `.md`, in reading order."""

    @property
    def name(self) -> str:
        return "+".join(self.parts)

    @property
    def text(self) -> str:
        folder = files(__name__)
        return "\n\n".join(
            (folder / f"{part}.md").read_text(encoding="utf-8").strip() for part in self.parts
        )
