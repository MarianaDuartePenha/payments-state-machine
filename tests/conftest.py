"""Fixtures e builders da maquina de estados."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest

from payments_state_machine.application.ports import PaymentRepository
from payments_state_machine.domain.payment import (
    Payment,
    PaymentMethod,
    PaymentStatus,
)
from payments_state_machine.infrastructure.memory_repository import (
    InMemoryPaymentRepository,
)
from payments_state_machine.infrastructure.sqlite_repository import (
    SQLitePaymentRepository,
)

NOW = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self, now: datetime = NOW) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now

    def advance(self, **kwargs: float) -> None:
        self._now = self._now + timedelta(**kwargs)


def build_payment(
    method: PaymentMethod = PaymentMethod.CARD,
    status: PaymentStatus = PaymentStatus.AUTHORIZED,
    *,
    amount_cents: int = 10_000,
    captured_cents: int | None = None,
    refunded_cents: int | None = None,
    chargeback_cents: int | None = None,
    expires_at: datetime | None = None,
    now: datetime = NOW,
    payment_id: str = "pay_1",
    idempotency_key: str = "key_1",
    version: int = 1,
) -> Payment:
    if captured_cents is None:
        captured_cents = {
            PaymentStatus.PARTIALLY_CAPTURED: amount_cents // 2,
            PaymentStatus.CAPTURED: amount_cents,
            PaymentStatus.PARTIALLY_REFUNDED: amount_cents,
            PaymentStatus.REFUNDED: amount_cents,
            PaymentStatus.CHARGEBACK: amount_cents,
        }.get(status, 0)
    if refunded_cents is None:
        refunded_cents = {
            PaymentStatus.PARTIALLY_REFUNDED: amount_cents // 2,
            PaymentStatus.REFUNDED: amount_cents,
            PaymentStatus.CHARGEBACK: amount_cents // 2,
        }.get(status, 0)
    if chargeback_cents is None:
        chargeback_cents = (
            amount_cents - refunded_cents
            if status is PaymentStatus.CHARGEBACK
            else 0
        )
    if expires_at is None and status in {
        PaymentStatus.AUTHORIZED,
        PaymentStatus.PENDING,
    }:
        expires_at = now + timedelta(hours=1)

    return Payment(
        payment_id=payment_id,
        idempotency_key=idempotency_key,
        method=method,
        status=status,
        amount_cents=amount_cents,
        captured_cents=captured_cents,
        refunded_cents=refunded_cents,
        chargeback_cents=chargeback_cents,
        created_at=now,
        updated_at=now,
        expires_at=expires_at,
        version=version,
    )


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture(params=["memory", "sqlite"])
def repository(request: pytest.FixtureRequest) -> Iterator[PaymentRepository]:
    if request.param == "memory":
        yield InMemoryPaymentRepository()
        return
    sqlite_repo = SQLitePaymentRepository(":memory:")
    yield sqlite_repo
    sqlite_repo.close()
