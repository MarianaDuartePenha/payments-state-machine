"""Portas de saida da aplicacao."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ..domain.payment import Payment
from .dto import OperationRecord


class Clock(Protocol):
    """Relogio injetavel; permite testar hold e vencimento sem esperar."""

    def now(self) -> datetime: ...


class PaymentRepository(Protocol):
    """Persistencia de pagamentos e das chaves de idempotencia."""

    def get(self, payment_id: str) -> Payment | None: ...

    def find_by_idempotency_key(self, key: str) -> Payment | None: ...

    def list_payments(self) -> list[Payment]: ...

    def add(self, payment: Payment) -> bool:
        """Insere se payment_id e chave forem ineditos; False se ja existe."""
        ...

    def save(self, payment: Payment) -> None:
        """Atualiza um pagamento existente (controle otimista por versao)."""
        ...

    def get_operation(self, key: str) -> OperationRecord | None: ...

    def save_with_operation(self, payment: Payment, record: OperationRecord) -> bool:
        """Grava pagamento + operacao atomicamente; False se a chave existe."""
        ...
