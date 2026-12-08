"""Tabela exaustiva de transicoes: status x acao, por metodo."""

from __future__ import annotations

import pytest

from payments_state_machine.domain.errors import InvalidTransitionError
from payments_state_machine.domain.payment import (
    VALID_STATUSES,
    PaymentAction,
    PaymentMethod,
    PaymentStatus,
    allowed_actions,
)

from ..conftest import build_payment

ALL_ACTIONS = list(PaymentAction)


def test_every_valid_status_has_a_transition_entry() -> None:
    for method in PaymentMethod:
        for status in VALID_STATUSES[method]:
            allowed_actions(method, status)  # nao deve levantar
    assert len(VALID_STATUSES[PaymentMethod.CARD]) == 8
    assert len(VALID_STATUSES[PaymentMethod.PIX]) == 6
    assert len(VALID_STATUSES[PaymentMethod.BOLETO]) == 7


def test_authorize_is_never_allowed_on_existing_payment() -> None:
    for method in PaymentMethod:
        for status in VALID_STATUSES[method]:
            payment = build_payment(method, status)
            assert payment.is_allowed(PaymentAction.AUTHORIZE) is False


@pytest.mark.parametrize("method", list(PaymentMethod))
def test_exhaustive_matrix(method: PaymentMethod) -> None:
    for status in sorted(VALID_STATUSES[method], key=lambda item: item.value):
        payment = build_payment(method, status)
        for action in ALL_ACTIONS:
            if payment.is_allowed(action):
                payment.ensure_allowed(action)
            else:
                with pytest.raises(InvalidTransitionError) as excinfo:
                    payment.ensure_allowed(action)
                assert excinfo.value.status == status.value
                assert excinfo.value.action == action.value
                assert excinfo.value.method == method.value


@pytest.mark.parametrize(
    ("method", "status", "expected"),
    [
        (
            PaymentMethod.CARD,
            PaymentStatus.AUTHORIZED,
            {PaymentAction.CAPTURE, PaymentAction.VOID, PaymentAction.EXPIRE},
        ),
        (
            PaymentMethod.CARD,
            PaymentStatus.PARTIALLY_CAPTURED,
            {PaymentAction.CAPTURE, PaymentAction.REFUND, PaymentAction.CHARGEBACK},
        ),
        (
            PaymentMethod.CARD,
            PaymentStatus.CAPTURED,
            {PaymentAction.REFUND, PaymentAction.CHARGEBACK},
        ),
        (PaymentMethod.CARD, PaymentStatus.VOIDED, set()),
        (PaymentMethod.PIX, PaymentStatus.PENDING, {PaymentAction.SETTLE, PaymentAction.EXPIRE}),
        (
            PaymentMethod.BOLETO,
            PaymentStatus.PENDING,
            {PaymentAction.SETTLE, PaymentAction.EXPIRE, PaymentAction.CLOSE},
        ),
        (PaymentMethod.BOLETO, PaymentStatus.CLOSED, set()),
        (PaymentMethod.PIX, PaymentStatus.EXPIRED, set()),
    ],
)
def test_expected_transitions(
    method: PaymentMethod, status: PaymentStatus, expected: set[PaymentAction]
) -> None:
    assert set(allowed_actions(method, status)) == expected


def test_invalid_pair_returns_empty_set() -> None:
    assert allowed_actions(PaymentMethod.CARD, PaymentStatus.PENDING) == frozenset()
    assert allowed_actions(PaymentMethod.PIX, PaymentStatus.AUTHORIZED) == frozenset()
