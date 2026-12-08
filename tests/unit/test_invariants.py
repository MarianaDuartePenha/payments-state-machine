"""Invariantes de construcao, imutabilidade, fabricas e validacao de DTOs."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import pytest

from payments_state_machine.application.dto import (
    AuthorizeCommand,
    CaptureCommand,
    ChargebackCommand,
    CloseBoletoCommand,
    CreatePixCommand,
    IssueBoletoCommand,
    RefundCommand,
    SettleCommand,
    VoidCommand,
)
from payments_state_machine.domain.errors import (
    AmountMustBePositiveError,
    DomainValidationError,
    RefundExceedsCapturedError,
)
from payments_state_machine.domain.payment import (
    Payment,
    PaymentMethod,
    PaymentStatus,
)

from ..conftest import NOW, build_payment


def payment_kwargs(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "payment_id": "pay_1",
        "idempotency_key": "key_1",
        "method": PaymentMethod.CARD,
        "status": PaymentStatus.AUTHORIZED,
        "amount_cents": 1_000,
        "captured_cents": 0,
        "refunded_cents": 0,
        "chargeback_cents": 0,
        "created_at": NOW,
        "updated_at": NOW,
        "expires_at": NOW,
        "version": 1,
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    ("override", "error"),
    [
        ({"payment_id": ""}, DomainValidationError),
        ({"payment_id": "x" * 81}, DomainValidationError),
        ({"idempotency_key": ""}, DomainValidationError),
        ({"idempotency_key": "x" * 121}, DomainValidationError),
        ({"amount_cents": 0}, AmountMustBePositiveError),
        ({"captured_cents": -1}, DomainValidationError),
        ({"captured_cents": 1_001}, DomainValidationError),
        ({"captured_cents": 1_000, "refunded_cents": 1_001}, RefundExceedsCapturedError),
        ({"captured_cents": 1_000, "chargeback_cents": -1}, DomainValidationError),
        ({"captured_cents": 1_000, "chargeback_cents": 1_001}, DomainValidationError),
        ({"version": 0}, DomainValidationError),
        ({"status": PaymentStatus.PENDING}, DomainValidationError),
        ({"created_at": datetime(2026, 1, 1)}, DomainValidationError),
        ({"updated_at": datetime(2026, 1, 1)}, DomainValidationError),
        ({"expires_at": datetime(2026, 1, 1)}, DomainValidationError),
    ],
)
def test_payment_constructor_rejects_invalid(
    override: dict[str, object], error: type[Exception]
) -> None:
    with pytest.raises(error):
        Payment(**payment_kwargs(**override))  # type: ignore[arg-type]


def test_payment_accepts_missing_expiry() -> None:
    payment = Payment(**payment_kwargs(expires_at=None))  # type: ignore[arg-type]
    assert payment.expires_at is None


def test_payment_is_immutable() -> None:
    payment = build_payment()
    with pytest.raises(AttributeError):
        payment.amount_cents = 1  # type: ignore[misc]
    assert payment.amount_cents == 10_000


def test_amount_must_be_positive_in_authorize() -> None:
    with pytest.raises(AmountMustBePositiveError):
        Payment.authorize_card(
            payment_id="p",
            idempotency_key="k",
            amount_cents=0,
            now=NOW,
            hold_ttl_seconds=3600,
        )


def test_authorize_requires_aware_now() -> None:
    with pytest.raises(DomainValidationError):
        Payment.authorize_card(
            payment_id="p",
            idempotency_key="k",
            amount_cents=100,
            now=datetime(2026, 1, 1),
            hold_ttl_seconds=3600,
        )


def test_pix_factory_validations() -> None:
    with pytest.raises(AmountMustBePositiveError):
        Payment.create_pix(
            payment_id="p",
            idempotency_key="k",
            amount_cents=0,
            now=NOW,
            ttl_seconds=60,
        )
    with pytest.raises(DomainValidationError):
        Payment.create_pix(
            payment_id="p",
            idempotency_key="k",
            amount_cents=100,
            now=NOW,
            ttl_seconds=0,
        )
    with pytest.raises(DomainValidationError):
        Payment.create_pix(
            payment_id="p",
            idempotency_key="k",
            amount_cents=100,
            now=datetime(2026, 1, 1),
            ttl_seconds=60,
        )


def test_boleto_factory_validations() -> None:
    with pytest.raises(AmountMustBePositiveError):
        Payment.issue_boleto(
            payment_id="p",
            idempotency_key="k",
            amount_cents=0,
            now=NOW,
            due_at=NOW,
        )
    with pytest.raises(DomainValidationError):
        Payment.issue_boleto(
            payment_id="p",
            idempotency_key="k",
            amount_cents=100,
            now=datetime(2026, 1, 1),
            due_at=NOW,
        )
    with pytest.raises(DomainValidationError):
        Payment.issue_boleto(
            payment_id="p",
            idempotency_key="k",
            amount_cents=100,
            now=NOW,
            due_at=datetime(2026, 1, 2),
        )
    with pytest.raises(DomainValidationError):
        Payment.issue_boleto(
            payment_id="p",
            idempotency_key="k",
            amount_cents=100,
            now=NOW,
            due_at=NOW,
        )


def test_actions_require_aware_now() -> None:
    boleto = build_payment(
        PaymentMethod.BOLETO,
        PaymentStatus.PENDING,
        expires_at=NOW,
    )
    with pytest.raises(DomainValidationError):
        boleto.settle(datetime(2026, 1, 1))
    with pytest.raises(DomainValidationError):
        boleto.close(datetime(2026, 1, 1))


def _valid_commands() -> list[object]:
    return [
        AuthorizeCommand(idempotency_key="k", payment_id="p", amount_cents=100),
        CreatePixCommand(idempotency_key="k", payment_id="p", amount_cents=100),
        IssueBoletoCommand(idempotency_key="k", payment_id="p", amount_cents=100),
        CaptureCommand(idempotency_key="k", payment_id="p", amount_cents=100),
        VoidCommand(idempotency_key="k", payment_id="p"),
        RefundCommand(idempotency_key="k", payment_id="p", amount_cents=100),
        ChargebackCommand(idempotency_key="k", payment_id="p"),
        SettleCommand(idempotency_key="k", payment_id="p"),
        CloseBoletoCommand(idempotency_key="k", payment_id="p"),
    ]


@pytest.mark.parametrize("command", _valid_commands())
def test_command_rejects_invalid_idempotency_key(command: object) -> None:
    data = asdict(command)  # type: ignore[arg-type]
    data["idempotency_key"] = ""
    with pytest.raises(ValueError):
        type(command)(**data)
    data["idempotency_key"] = "x" * 121
    with pytest.raises(ValueError):
        type(command)(**data)


@pytest.mark.parametrize("command", _valid_commands())
def test_command_rejects_invalid_payment_id(command: object) -> None:
    data = asdict(command)  # type: ignore[arg-type]
    data["payment_id"] = ""
    with pytest.raises(ValueError):
        type(command)(**data)
    data["payment_id"] = "x" * 81
    with pytest.raises(ValueError):
        type(command)(**data)


@pytest.mark.parametrize(
    ("command_type", "kwargs"),
    [
        (
            AuthorizeCommand,
            {"idempotency_key": "k", "payment_id": "p", "amount_cents": 1, "hold_hours": 0},
        ),
        (
            CreatePixCommand,
            {"idempotency_key": "k", "payment_id": "p", "amount_cents": 1, "ttl_minutes": 0},
        ),
        (
            IssueBoletoCommand,
            {"idempotency_key": "k", "payment_id": "p", "amount_cents": 1, "due_days": 0},
        ),
    ],
)
def test_command_rejects_non_positive_window(
    command_type: type[object], kwargs: dict[str, object]
) -> None:
    with pytest.raises(ValueError):
        command_type(**kwargs)  # type: ignore[call-arg]
