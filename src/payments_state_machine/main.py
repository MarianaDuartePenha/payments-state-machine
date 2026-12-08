"""Composition root: monta repositorio SQLite + clock + servico."""

from __future__ import annotations

from .application.ports import Clock
from .application.service import PaymentService
from .config import Settings
from .infrastructure.clock import SystemClock
from .infrastructure.sqlite_repository import SQLitePaymentRepository


def build_service(
    *,
    database_path: str | None = None,
    clock: Clock | None = None,
) -> tuple[PaymentService, SQLitePaymentRepository]:
    """Cria o servico com dependencias reais; devolve o repo para fechar."""
    settings = Settings()
    repository = SQLitePaymentRepository(database_path or settings.database_path)
    service = PaymentService(repository, clock or SystemClock())
    return service, repository
