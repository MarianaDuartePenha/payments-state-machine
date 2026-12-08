"""Repositorio em memoria com as mesmas garantias do adaptador SQLite."""

from __future__ import annotations

import threading

from ..application.dto import OperationRecord
from ..domain.errors import DomainValidationError
from ..domain.payment import Payment


class InMemoryPaymentRepository:
    """Implementa `PaymentRepository` com dicionarios protegidos por lock."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._payments: dict[str, Payment] = {}
        self._by_key: dict[str, str] = {}
        self._operations: dict[str, OperationRecord] = {}

    def get(self, payment_id: str) -> Payment | None:
        with self._lock:
            return self._payments.get(payment_id)

    def find_by_idempotency_key(self, key: str) -> Payment | None:
        with self._lock:
            payment_id = self._by_key.get(key)
            return self._payments.get(payment_id) if payment_id is not None else None

    def list_payments(self) -> list[Payment]:
        with self._lock:
            return sorted(self._payments.values(), key=lambda item: item.payment_id)

    def add(self, payment: Payment) -> bool:
        with self._lock:
            if (
                payment.payment_id in self._payments
                or payment.idempotency_key in self._by_key
            ):
                return False
            self._payments[payment.payment_id] = payment
            self._by_key[payment.idempotency_key] = payment.payment_id
            return True

    def save(self, payment: Payment) -> None:
        with self._lock:
            current = self._payments.get(payment.payment_id)
            if current is None:
                raise DomainValidationError("pagamento inexistente")
            if payment.version != current.version + 1:
                raise DomainValidationError("versao otimista invalida")
            self._payments[payment.payment_id] = payment

    def get_operation(self, key: str) -> OperationRecord | None:
        with self._lock:
            return self._operations.get(key)

    def save_with_operation(self, payment: Payment, record: OperationRecord) -> bool:
        with self._lock:
            if record.key in self._operations:
                return False
            current = self._payments.get(payment.payment_id)
            if current is None or payment.version != current.version + 1:
                raise DomainValidationError("versao otimista invalida")
            self._operations[record.key] = record
            self._payments[payment.payment_id] = payment
            return True
