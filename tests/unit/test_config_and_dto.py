"""Testes de configuracao, DTOs e clock do sistema."""

from __future__ import annotations

from datetime import UTC

import pytest
from pydantic import ValidationError

from payments_state_machine.application.dto import (
    AuthorizeCommand,
    CaptureCommand,
    CloseBoletoCommand,
    CreatePixCommand,
    IssueBoletoCommand,
    RefundCommand,
    VoidCommand,
)
from payments_state_machine.config import Settings
from payments_state_machine.infrastructure.clock import SystemClock


def test_settings_defaults() -> None:
    settings = Settings()
    assert settings.database_path == "payments.db"
    assert 1 <= settings.hold_ttl_hours <= 720
    assert 1 <= settings.pix_ttl_minutes <= 1440
    assert 1 <= settings.boleto_due_days <= 90


@pytest.mark.parametrize(
    ("field", "value"),
    [("hold_ttl_hours", 0), ("pix_ttl_minutes", 0), ("boleto_due_days", 0)],
)
def test_settings_reject_invalid_ttl(field: str, value: int) -> None:
    with pytest.raises(ValidationError):
        Settings(**{field: value})


def test_settings_reads_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOJA01_PAYMENTS_DATABASE_PATH", "custom.db")
    assert Settings().database_path == "custom.db"


def test_system_clock_is_timezone_aware() -> None:
    now = SystemClock().now()
    assert now.tzinfo is not None
    assert now.utcoffset() == UTC.utcoffset(now)


@pytest.mark.parametrize(
    "factory",
    [
        lambda: AuthorizeCommand("", "pay", 100),
        lambda: CreatePixCommand("k", "", 100),
        lambda: IssueBoletoCommand("k" * 121, "pay", 100),
        lambda: CaptureCommand("k", "", 100),
        lambda: RefundCommand("", "pay", 100),
        lambda: VoidCommand("", "pay"),
        lambda: CloseBoletoCommand("k", ""),
    ],
)
def test_commands_accept_valid_text(factory: object) -> None:
    with pytest.raises(ValueError):
        factory()  # type: ignore[operator]


def test_authorize_rejects_non_positive_hold() -> None:
    with pytest.raises(ValueError):
        AuthorizeCommand("k", "pay", 100, hold_hours=0)


def test_pix_rejects_non_positive_ttl() -> None:
    with pytest.raises(ValueError):
        CreatePixCommand("k", "pay", 100, ttl_minutes=0)


def test_boleto_rejects_non_positive_due_days() -> None:
    with pytest.raises(ValueError):
        IssueBoletoCommand("k", "pay", 100, due_days=0)
