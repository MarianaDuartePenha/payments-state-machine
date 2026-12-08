"""Repositorio SQLite com transacao atomica para pagamento + idempotencia."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from ..application.dto import OperationRecord
from ..domain.errors import DomainValidationError
from ..domain.payment import Payment, PaymentAction, PaymentMethod, PaymentStatus


class SQLitePaymentRepository:
    """Persistencia duravel; SQL sempre parametrizado.

    `save_with_operation` usa `BEGIN IMMEDIATE`: ou a operacao e o novo estado
    sao gravados juntos, ou nada e gravado. A atualizacao usa a versao anterior
    no `WHERE` (lock otimista), impedindo lost update entre processos.
    """

    def __init__(self, database_path: str | Path = ":memory:") -> None:
        self._lock = threading.RLock()
        if str(database_path) != ":memory:":
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(
            str(database_path), check_same_thread=False, isolation_level=None
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA foreign_keys=ON")
        with self._lock:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS payments (
                    payment_id TEXT PRIMARY KEY,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    method TEXT NOT NULL,
                    status TEXT NOT NULL,
                    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                    captured_cents INTEGER NOT NULL CHECK (captured_cents >= 0),
                    refunded_cents INTEGER NOT NULL CHECK (refunded_cents >= 0),
                    chargeback_cents INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    expires_at TEXT,
                    version INTEGER NOT NULL CHECK (version >= 1),
                    CHECK (captured_cents <= amount_cents),
                    CHECK (refunded_cents <= captured_cents)
                );
                CREATE TABLE IF NOT EXISTS operations (
                    op_key TEXT PRIMARY KEY,
                    payment_id TEXT NOT NULL REFERENCES payments(payment_id),
                    action TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status);
                CREATE INDEX IF NOT EXISTS idx_operations_payment ON operations(payment_id);
                """
            )

    def get(self, payment_id: str) -> Payment | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM payments WHERE payment_id = ?", (payment_id,)
            ).fetchone()
        return _row_to_payment(row) if row is not None else None

    def find_by_idempotency_key(self, key: str) -> Payment | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM payments WHERE idempotency_key = ?", (key,)
            ).fetchone()
        return _row_to_payment(row) if row is not None else None

    def list_payments(self) -> list[Payment]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM payments ORDER BY payment_id"
            ).fetchall()
        return [_row_to_payment(row) for row in rows]

    def add(self, payment: Payment) -> bool:
        with self._lock:
            try:
                self._connection.execute(
                    """
                    INSERT INTO payments (
                        payment_id, idempotency_key, method, status, amount_cents,
                        captured_cents, refunded_cents, chargeback_cents,
                        created_at, updated_at, expires_at, version
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    _payment_params(payment),
                )
            except sqlite3.IntegrityError:
                return False
        return True

    def save(self, payment: Payment) -> None:
        with self._lock:
            cursor = self._connection.execute(
                """
                UPDATE payments SET
                    status = ?, captured_cents = ?, refunded_cents = ?,
                    chargeback_cents = ?, updated_at = ?, version = ?
                WHERE payment_id = ? AND version = ?
                """,
                (
                    payment.status.value,
                    payment.captured_cents,
                    payment.refunded_cents,
                    payment.chargeback_cents,
                    payment.updated_at.isoformat(),
                    payment.version,
                    payment.payment_id,
                    payment.version - 1,
                ),
            )
        if cursor.rowcount != 1:
            raise DomainValidationError("versao otimista invalida")

    def get_operation(self, key: str) -> OperationRecord | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM operations WHERE op_key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        return OperationRecord(
            key=str(row["op_key"]),
            payment_id=str(row["payment_id"]),
            action=PaymentAction(str(row["action"])),
            created_at=datetime.fromisoformat(str(row["created_at"])),
        )

    def save_with_operation(self, payment: Payment, record: OperationRecord) -> bool:
        with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                self._connection.execute(
                    """
                    INSERT INTO operations (op_key, payment_id, action, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        record.key,
                        record.payment_id,
                        record.action.value,
                        record.created_at.isoformat(),
                    ),
                )
                cursor = self._connection.execute(
                    """
                    UPDATE payments SET
                        status = ?, captured_cents = ?, refunded_cents = ?,
                        chargeback_cents = ?, updated_at = ?, version = ?
                    WHERE payment_id = ? AND version = ?
                    """,
                    (
                        payment.status.value,
                        payment.captured_cents,
                        payment.refunded_cents,
                        payment.chargeback_cents,
                        payment.updated_at.isoformat(),
                        payment.version,
                        payment.payment_id,
                        payment.version - 1,
                    ),
                )
                if cursor.rowcount != 1:
                    raise DomainValidationError("versao otimista invalida")
            except sqlite3.IntegrityError:
                self._connection.execute("ROLLBACK")
                return False
            except Exception:
                self._connection.execute("ROLLBACK")
                raise
            self._connection.execute("COMMIT")
            return True

    def close(self) -> None:
        with self._lock:
            self._connection.close()


def _payment_params(payment: Payment) -> tuple[object, ...]:
    return (
        payment.payment_id,
        payment.idempotency_key,
        payment.method.value,
        payment.status.value,
        payment.amount_cents,
        payment.captured_cents,
        payment.refunded_cents,
        payment.chargeback_cents,
        payment.created_at.isoformat(),
        payment.updated_at.isoformat(),
        payment.expires_at.isoformat() if payment.expires_at is not None else None,
        payment.version,
    )


def _row_to_payment(row: sqlite3.Row) -> Payment:
    expires_at = row["expires_at"]
    return Payment(
        payment_id=str(row["payment_id"]),
        idempotency_key=str(row["idempotency_key"]),
        method=PaymentMethod(str(row["method"])),
        status=PaymentStatus(str(row["status"])),
        amount_cents=int(row["amount_cents"]),
        captured_cents=int(row["captured_cents"]),
        refunded_cents=int(row["refunded_cents"]),
        chargeback_cents=int(row["chargeback_cents"]),
        created_at=datetime.fromisoformat(str(row["created_at"])),
        updated_at=datetime.fromisoformat(str(row["updated_at"])),
        expires_at=datetime.fromisoformat(str(expires_at)) if expires_at is not None else None,
        version=int(row["version"]),
    )
