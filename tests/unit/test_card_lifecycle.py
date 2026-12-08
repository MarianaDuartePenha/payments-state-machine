"""Ciclo de vida de cartao: pre-autorizacao, captura, void, estorno, chargeback."""

from __future__ import annotations

from datetime import timedelta

import pytest

from payments_state_machine.domain.errors import (
    AmountMustBePositiveError,
    CaptureExceedsAuthorizedError,
    DomainValidationError,
    HoldExpiredError,
    InvalidTransitionError,
    RefundExceedsCapturedError,
)
from payments_state_machine.domain.payment import (
    Payment,
    PaymentAction,
    PaymentMethod,
    PaymentStatus,
)

from ..conftest import NOW, build_payment


def card(**kwargs: object) -> Payment:
    return build_payment(PaymentMethod.CARD, **kwargs)  # type: ignore[arg-type]


def test_authorize_card_sets_hold_and_defaults() -> None:
    payment = Payment.authorize_card(
        payment_id="pay_1",
        idempotency_key="key_1",
        amount_cents=25_000,
        now=NOW,
        hold_ttl_seconds=3600,
    )
    assert payment.method is PaymentMethod.CARD
    assert payment.status is PaymentStatus.AUTHORIZED
    assert payment.captured_cents == 0
    assert payment.expires_at == NOW + timedelta(seconds=3600)
    assert payment.capturable_cents == 25_000
    assert payment.version == 1


def test_full_capture_moves_to_captured() -> None:
    payment = card()
    captured = payment.capture(10_000, NOW)
    assert captured.status is PaymentStatus.CAPTURED
    assert captured.captured_cents == 10_000
    assert captured.version == 2
    assert payment.status is PaymentStatus.AUTHORIZED


def test_partial_captures_accumulate_up_to_limit() -> None:
    payment = card()
    first = payment.capture(3_000, NOW)
    assert first.status is PaymentStatus.PARTIALLY_CAPTURED
    assert first.capturable_cents == 7_000

    second = first.capture(7_000, NOW)
    assert second.status is PaymentStatus.CAPTURED
    assert second.captured_cents == 10_000
    assert second.version == 3

    with pytest.raises(InvalidTransitionError):
        second.capture(1, NOW)


def test_capture_above_authorized_is_rejected() -> None:
    with pytest.raises(CaptureExceedsAuthorizedError):
        card().capture(10_001, NOW)


@pytest.mark.parametrize("amount", [0, -1, -100])
def test_capture_requires_positive_amount(amount: int) -> None:
    with pytest.raises(AmountMustBePositiveError):
        card().capture(amount, NOW)


def test_capture_at_or_after_hold_expiry_is_rejected() -> None:
    payment = card()
    assert payment.expires_at is not None
    with pytest.raises(HoldExpiredError):
        payment.capture(1_000, payment.expires_at)


def test_capture_after_expiry_keeps_original_state() -> None:
    payment = card()
    with pytest.raises(HoldExpiredError):
        payment.capture(1_000, payment.expires_at + timedelta(seconds=1))
    assert payment.status is PaymentStatus.AUTHORIZED


def test_void_releases_authorization() -> None:
    voided = card().void(NOW)
    assert voided.status is PaymentStatus.VOIDED
    assert voided.captured_cents == 0
    assert voided.version == 2


def test_void_after_capture_is_forbidden() -> None:
    captured = card().capture(10_000, NOW)
    with pytest.raises(InvalidTransitionError):
        captured.void(NOW)


def test_void_after_expiry_is_rejected() -> None:
    payment = card()
    assert payment.expires_at is not None
    with pytest.raises(HoldExpiredError):
        payment.void(payment.expires_at)


def test_partial_refunds_accumulate() -> None:
    captured = card().capture(10_000, NOW)
    first = captured.refund(2_500, NOW)
    assert first.status is PaymentStatus.PARTIALLY_REFUNDED
    assert first.refunded_cents == 2_500
    assert first.refundable_cents == 7_500

    second = first.refund(7_500, NOW)
    assert second.status is PaymentStatus.REFUNDED
    assert second.refunded_cents == 10_000


def test_refund_cannot_exceed_captured() -> None:
    captured = card(captured_cents=5_000, status=PaymentStatus.CAPTURED)
    with pytest.raises(RefundExceedsCapturedError):
        captured.refund(5_001, NOW)


def test_refund_before_capture_is_forbidden() -> None:
    with pytest.raises(InvalidTransitionError):
        card().refund(100, NOW)


def test_refund_zero_is_rejected() -> None:
    captured = card(captured_cents=5_000, status=PaymentStatus.CAPTURED)
    with pytest.raises(AmountMustBePositiveError):
        captured.refund(0, NOW)


def test_refund_of_partial_capture() -> None:
    partially = card(captured_cents=4_000, status=PaymentStatus.PARTIALLY_CAPTURED)
    refunded = partially.refund(1_500, NOW)
    assert refunded.status is PaymentStatus.PARTIALLY_REFUNDED
    assert refunded.refunded_cents == 1_500


def test_chargeback_after_capture() -> None:
    captured = card().capture(10_000, NOW)
    chargeback = captured.chargeback(NOW)
    assert chargeback.status is PaymentStatus.CHARGEBACK
    assert chargeback.chargeback_cents == 10_000


def test_chargeback_after_partial_refund_uses_remaining() -> None:
    captured = card(captured_cents=10_000, status=PaymentStatus.CAPTURED)
    refunded = captured.refund(4_000, NOW)
    chargeback = refunded.chargeback(NOW)
    assert chargeback.chargeback_cents == 6_000


def test_chargeback_before_capture_is_forbidden() -> None:
    with pytest.raises(InvalidTransitionError):
        card().chargeback(NOW)


def test_expire_hold_after_due() -> None:
    payment = card()
    expired = payment.expire(payment.expires_at)  # type: ignore[arg-type]
    assert expired.status is PaymentStatus.EXPIRED


def test_expire_hold_before_due_is_rejected() -> None:
    from payments_state_machine.domain.errors import NotYetExpiredError

    with pytest.raises(NotYetExpiredError):
        card().expire(NOW)


def test_cannot_capture_expired_payment() -> None:
    expired = card().expire(NOW + timedelta(hours=1))
    with pytest.raises(InvalidTransitionError):
        expired.capture(1_000, NOW + timedelta(hours=2))


def test_payment_is_immutable() -> None:
    payment = card()
    with pytest.raises(AttributeError):
        payment.status = PaymentStatus.CAPTURED  # type: ignore[misc]
    assert "Payment(" in repr(payment)
    assert payment.is_allowed(PaymentAction.CAPTURE) is True


@pytest.mark.parametrize("amount", [0, -1])
def test_authorize_requires_positive_amount(amount: int) -> None:
    with pytest.raises(AmountMustBePositiveError):
        Payment.authorize_card(
            payment_id="p",
            idempotency_key="k",
            amount_cents=amount,
            now=NOW,
            hold_ttl_seconds=3600,
        )


@pytest.mark.parametrize("ttl", [0, -1])
def test_authorize_requires_positive_ttl(ttl: int) -> None:
    with pytest.raises(DomainValidationError):
        Payment.authorize_card(
            payment_id="p",
            idempotency_key="k",
            amount_cents=1_000,
            now=NOW,
            hold_ttl_seconds=ttl,
        )
