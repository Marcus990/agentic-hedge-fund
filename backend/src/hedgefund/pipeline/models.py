"""Opens any model by name: Claude, Codex or a model from the owner's catalog.

A Claude name uses an API key. With `plan:` before it, the owner's Claude plan is used.
"""

import sqlite3
from dataclasses import replace
from functools import cached_property

import anthropic
import httpx

from hedgefund.agents.anthropic_model import AnthropicModel, ModelProfile, create_client
from hedgefund.agents.catalog import load_catalog
from hedgefund.agents.chat_model import ChatModel
from hedgefund.agents.codex_model import NAME as CODEX_NAME
from hedgefund.agents.codex_model import CodexModel
from hedgefund.agents.model import LanguageModel, ModelSetupError
from hedgefund.agents.patience import PatientModel
from hedgefund.agents.plan_model import PREFIX, PlanModel
from hedgefund.agents.spending import ANTHROPIC_PRICES, NO_CHARGE, SpendingGuard
from hedgefund.clock import Clock
from hedgefund.config import Settings
from hedgefund.db.model_calls import ModelCallRepository


class ModelShelf:
    """Every model shares one budget."""

    def __init__(self, connection: sqlite3.Connection, settings: Settings, clock: Clock) -> None:
        self._settings = settings
        self._others = load_catalog(settings.models_file)
        self._plan = {f"{PREFIX}{name}": NO_CHARGE for name in ANTHROPIC_PRICES.prices}
        self._plan[CODEX_NAME] = NO_CHARGE
        clashes = sorted(self._others.keys() & (ANTHROPIC_PRICES.prices.keys() | self._plan.keys()))
        if clashes:
            raise ModelSetupError(
                f"the model file reuses a built-in model name: {', '.join(clashes)}"
            )
        prices = {
            **ANTHROPIC_PRICES.prices,
            **self._plan,
            **{name: entry.price for name, entry in self._others.items()},
        }
        self._guard = SpendingGuard(
            ModelCallRepository(connection),
            clock,
            daily_limit_usd=settings.model_daily_budget_usd,
            monthly_limit_usd=settings.model_monthly_budget_usd,
            prices=replace(
                ANTHROPIC_PRICES, prices={**ANTHROPIC_PRICES.prices, **self._plan, **prices}
            ),
        )

    def open(self, name: str) -> LanguageModel:
        if name in ANTHROPIC_PRICES.prices:
            return PatientModel(AnthropicModel(self._claude, self._guard, ModelProfile(name)))
        if name == CODEX_NAME:
            return PatientModel(
                CodexModel(
                    self._guard,
                    command=self._settings.codex_command,
                    timeout=self._settings.model_timeout_seconds,
                )
            )
        if name in self._plan:
            command, timeout = self._settings.claude_command, self._settings.model_timeout_seconds
            return PatientModel(PlanModel(self._guard, name=name, command=command, timeout=timeout))
        entry = self._others.get(name)
        if entry is None:
            known = ", ".join(sorted([*ANTHROPIC_PRICES.prices, *self._plan, *self._others]))
            raise ModelSetupError(f"unknown model {name!r}. Known models: {known}")
        key = None if entry.key is None else self._settings.model_api_keys.get(entry.key)
        if entry.key is not None and key is None:
            raise ModelSetupError(f"HEDGEFUND_MODEL_API_KEYS has no key named {entry.key!r}")
        model = ChatModel(self._http, self._guard, name=name, entry=entry, api_key=key)
        return PatientModel(model)

    @cached_property
    def _claude(self) -> anthropic.Anthropic:
        """Opened only when needed, so other models work without a Claude key."""
        return create_client(self._settings)

    @cached_property
    def _http(self) -> httpx.Client:
        return httpx.Client(timeout=self._settings.model_timeout_seconds)
