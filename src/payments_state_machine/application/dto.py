"""DTOs de entrada e saida dos casos de uso."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..domain.payment import Payment, PaymentAction, PaymentMethod, PaymentStatus


@dataclass(frozen=True, slots=True)
class OperationRecord:
    """Chave de idempotencia de uma acao ja aplicada."""

    key: str
    payment_id: str
    action: PaymentAction
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PaymentView:
    """Representacao serializavel do agregado."""

    payment_id: str
    idempotency_key: str
    method: PaymentMethod
    status: PaymentStatus
    amount_cents: int
    captured_cents: int
    refunded_cents: int
    chargeback_cents: int
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None
    version: int

    @classmethod
    def from_payment(cls, payment: Payment) -> PaymentView:
        return cls(
            payment_id=payment.payment_id,
            idempotency_key=payment.idempotency_key,
            method=payment.method,
            status=payment.status,
            amount_cents=payment.amount_cents,
            captured_cents=payment.captured_cents,
            refunded_cents=payment.refunded_cents,
            chargeback_cents=payment.chargeback_cents,
            created_at=payment.created_at,
            updated_at=payment.updated_at,
            expires_at=payment.expires_at,
            version=payment.version,
        )


@dataclass(frozen=True, slots=True)
class AuthorizeCommand:
    idempotency_key: str
    payment_id: str
    amount_cents: int
    hold_hours: int = 168

    def __post_init__(self) -> None:
        _require_text(self.idempotency_key, "idempotency_key", 120)
        _require_text(self.payment_id, "payment_id", 80)
        if self.hold_hours <= 0:
            raise ValueError("hold_hours deve ser positivo")


@dataclass(frozen=True, slots=True)
class CreatePixCommand:
    idempotency_key: str
    payment_id: str
    amount_cents: int
    ttl_minutes: int = 30

    def __post_init__(self) -> None:
        _require_text(self.idempotency_key, "idempotency_key", 120)
        _require_text(self.payment_id, "payment_id", 80)
        if self.ttl_minutes <= 0:
            raise ValueError("ttl_minutes deve ser positivo")


@dataclass(frozen=True, slots=True)
class IssueBoletoCommand:
    idempotency_key: str
    payment_id: str
    amount_cents: int
    due_days: int = 3

    def __post_init__(self) -> None:
        _require_text(self.idempotency_key, "idempotency_key", 120)
        _require_text(self.payment_id, "payment_id", 80)
        if self.due_days <= 0:
            raise ValueError("due_days deve ser positivo")


@dataclass(frozen=True, slots=True)
class CaptureCommand:
    idempotency_key: str
    payment_id: str
    amount_cents: int

    def __post_init__(self) -> None:
        _require_text(self.idempotency_key, "idempotency_key", 120)
        _require_text(self.payment_id, "payment_id", 80)


@dataclass(frozen=True, slots=True)
class VoidCommand:
    idempotency_key: str
    payment_id: str

    def __post_init__(self) -> None:
        _require_text(self.idempotency_key, "idempotency_key", 120)
        _require_text(self.payment_id, "payment_id", 80)


@dataclass(frozen=True, slots=True)
class RefundCommand:
    idempotency_key: str
    payment_id: str
    amount_cents: int

    def __post_init__(self) -> None:
        _require_text(self.idempotency_key, "idempotency_key", 120)
        _require_text(self.payment_id, "payment_id", 80)


@dataclass(frozen=True, slots=True)
class ChargebackCommand:
    idempotency_key: str
    payment_id: str

    def __post_init__(self) -> None:
        _require_text(self.idempotency_key, "idempotency_key", 120)
        _require_text(self.payment_id, "payment_id", 80)


@dataclass(frozen=True, slots=True)
class SettleCommand:
    idempotency_key: str
    payment_id: str

    def __post_init__(self) -> None:
        _require_text(self.idempotency_key, "idempotency_key", 120)
        _require_text(self.payment_id, "payment_id", 80)


@dataclass(frozen=True, slots=True)
class CloseBoletoCommand:
    idempotency_key: str
    payment_id: str

    def __post_init__(self) -> None:
        _require_text(self.idempotency_key, "idempotency_key", 120)
        _require_text(self.payment_id, "payment_id", 80)


def _require_text(value: str, field: str, max_length: int) -> None:
    if not value or len(value) > max_length:
        raise ValueError(f"{field} invalido")
