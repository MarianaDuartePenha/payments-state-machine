"""Testes dos adaptadores de persistencia (mesmas garantias nos dois)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from payments_state_machine.application.dto import OperationRecord
from payments_state_machine.domain.errors import DomainValidationError
from payments_state_machine.domain.payment import PaymentAction
from payments_state_machine.infrastructure.memory_repository import (
    InMemoryPaymentRepository,
)
from payments_state_machine.infrastructure.sqlite_repository import (
    SQLitePaymentRepository,
)
from tests.conftest import build_payment

NOW = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)


@pytest.fixture(params=["memory", "sqlite"])
def repo(request: pytest.FixtureRequest) -> Iterator[object]:
    if request.param == "memory":
        yield InMemoryPaymentRepository()
        return
    sqlite_repo = SQLitePaymentRepository(":memory:")
    yield sqlite_repo
    sqlite_repo.close()


def test_add_and_get(repo: object) -> None:
    payment = build_payment()
    assert repo.add(payment) is True  # type: ignore[attr-defined]
    assert repo.get("pay_1") is not None  # type: ignore[attr-defined]
    assert repo.get("nao_existe") is None  # type: ignore[attr-defined]


def test_add_duplicate_returns_false(repo: object) -> None:
    assert repo.add(build_payment()) is True  # type: ignore[attr-defined]
    assert repo.add(build_payment()) is False  # type: ignore[attr-defined]


def test_find_by_idempotency_key(repo: object) -> None:
    repo.add(build_payment())  # type: ignore[attr-defined]
    found = repo.find_by_idempotency_key("key_1")  # type: ignore[attr-defined]
    assert found is not None
    assert found.payment_id == "pay_1"
    assert repo.find_by_idempotency_key("outra") is None  # type: ignore[attr-defined]


def test_list_is_sorted(repo: object) -> None:
    repo.add(build_payment(payment_id="pay_b", idempotency_key="k_b"))  # type: ignore[attr-defined]
    repo.add(build_payment(payment_id="pay_a", idempotency_key="k_a"))  # type: ignore[attr-defined]
    assert [item.payment_id for item in repo.list_payments()] == [  # type: ignore[attr-defined]
        "pay_a",
        "pay_b",
    ]


def test_save_requires_existing_payment(repo: object) -> None:
    with pytest.raises(DomainValidationError):
        repo.save(build_payment(version=2))  # type: ignore[attr-defined]


def test_save_rejects_stale_version(repo: object) -> None:
    repo.add(build_payment())  # type: ignore[attr-defined]
    with pytest.raises(DomainValidationError):
        repo.save(build_payment(version=5))  # type: ignore[attr-defined]


def test_save_accepts_next_version(repo: object) -> None:
    repo.add(build_payment())  # type: ignore[attr-defined]
    repo.save(build_payment(version=2))  # type: ignore[attr-defined]
    stored = repo.get("pay_1")  # type: ignore[attr-defined]
    assert stored is not None
    assert stored.version == 2


def test_operation_is_idempotent(repo: object) -> None:
    repo.add(build_payment())  # type: ignore[attr-defined]
    record = OperationRecord(
        key="op_1", payment_id="pay_1", action=PaymentAction.CAPTURE, created_at=NOW
    )
    assert repo.save_with_operation(build_payment(version=2), record) is True  # type: ignore[attr-defined]
    assert repo.get_operation("op_1") is not None  # type: ignore[attr-defined]
    assert repo.save_with_operation(build_payment(version=2), record) is False  # type: ignore[attr-defined]
    assert repo.get_operation("desconhecida") is None  # type: ignore[attr-defined]


def test_operation_on_missing_payment_is_rejected(repo: object) -> None:
    record = OperationRecord(
        key="op_x", payment_id="pay_1", action=PaymentAction.CAPTURE, created_at=NOW
    )
    # Memoria valida a versao e levanta; SQLite esbarra na FK e devolve False.
    if isinstance(repo, InMemoryPaymentRepository):
        with pytest.raises(DomainValidationError):
            repo.save_with_operation(build_payment(version=2), record)
    else:
        assert repo.save_with_operation(build_payment(version=2), record) is False


def test_sqlite_persists_to_file(tmp_path: object) -> None:
    path = str(tmp_path) + "/payments.db"  # type: ignore[operator]
    first = SQLitePaymentRepository(path)
    first.add(build_payment())
    first.close()

    second = SQLitePaymentRepository(path)
    try:
        restored = second.get("pay_1")
        assert restored is not None
        assert restored.idempotency_key == "key_1"
    finally:
        second.close()
