"""Tipos e transicoes da maquina de estados de pagamento."""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum

from .errors import (
    AmountMustBePositiveError,
    CaptureExceedsAuthorizedError,
    DomainValidationError,
    HoldExpiredError,
    InvalidTransitionError,
    NotYetExpiredError,
    RefundExceedsCapturedError,
)


class PaymentMethod(StrEnum):
    """Meios de pagamento suportados pela loja_01."""

    PIX = "pix"
    BOLETO = "boleto"
    CARD = "card"


class PaymentStatus(StrEnum):
    """Estados possiveis; nem todo estado e valido para todo metodo."""

    PENDING = "pending"
    AUTHORIZED = "authorized"
    PARTIALLY_CAPTURED = "partially_captured"
    CAPTURED = "captured"
    PARTIALLY_REFUNDED = "partially_refunded"
    REFUNDED = "refunded"
    VOIDED = "voided"
    CHARGEBACK = "chargeback"
    EXPIRED = "expired"
    CLOSED = "closed"


class PaymentAction(StrEnum):
    """Acoes que tentam mover o estado."""

    AUTHORIZE = "authorize"
    CAPTURE = "capture"
    VOID = "void"
    REFUND = "refund"
    CHARGEBACK = "chargeback"
    EXPIRE = "expire"
    SETTLE = "settle"
    CLOSE = "close"


_TRANSITIONS: dict[tuple[PaymentMethod, PaymentStatus], frozenset[PaymentAction]] = {
    (PaymentMethod.CARD, PaymentStatus.AUTHORIZED): frozenset(
        {PaymentAction.CAPTURE, PaymentAction.VOID, PaymentAction.EXPIRE}
    ),
    (PaymentMethod.CARD, PaymentStatus.PARTIALLY_CAPTURED): frozenset(
        {PaymentAction.CAPTURE, PaymentAction.REFUND, PaymentAction.CHARGEBACK}
    ),
    (PaymentMethod.CARD, PaymentStatus.CAPTURED): frozenset(
        {PaymentAction.REFUND, PaymentAction.CHARGEBACK}
    ),
    (PaymentMethod.CARD, PaymentStatus.PARTIALLY_REFUNDED): frozenset(
        {PaymentAction.REFUND, PaymentAction.CHARGEBACK}
    ),
    (PaymentMethod.CARD, PaymentStatus.REFUNDED): frozenset(),
    (PaymentMethod.CARD, PaymentStatus.VOIDED): frozenset(),
    (PaymentMethod.CARD, PaymentStatus.CHARGEBACK): frozenset(),
    (PaymentMethod.CARD, PaymentStatus.EXPIRED): frozenset(),
    (PaymentMethod.PIX, PaymentStatus.PENDING): frozenset(
        {PaymentAction.SETTLE, PaymentAction.EXPIRE}
    ),
    (PaymentMethod.PIX, PaymentStatus.CAPTURED): frozenset(
        {PaymentAction.REFUND, PaymentAction.CHARGEBACK}
    ),
    (PaymentMethod.PIX, PaymentStatus.PARTIALLY_REFUNDED): frozenset(
        {PaymentAction.REFUND, PaymentAction.CHARGEBACK}
    ),
    (PaymentMethod.PIX, PaymentStatus.REFUNDED): frozenset(),
    (PaymentMethod.PIX, PaymentStatus.CHARGEBACK): frozenset(),
    (PaymentMethod.PIX, PaymentStatus.EXPIRED): frozenset(),
    (PaymentMethod.BOLETO, PaymentStatus.PENDING): frozenset(
        {PaymentAction.SETTLE, PaymentAction.EXPIRE, PaymentAction.CLOSE}
    ),
    (PaymentMethod.BOLETO, PaymentStatus.CAPTURED): frozenset(
        {PaymentAction.REFUND, PaymentAction.CHARGEBACK}
    ),
    (PaymentMethod.BOLETO, PaymentStatus.PARTIALLY_REFUNDED): frozenset(
        {PaymentAction.REFUND, PaymentAction.CHARGEBACK}
    ),
    (PaymentMethod.BOLETO, PaymentStatus.REFUNDED): frozenset(),
    (PaymentMethod.BOLETO, PaymentStatus.CHARGEBACK): frozenset(),
    (PaymentMethod.BOLETO, PaymentStatus.EXPIRED): frozenset(),
    (PaymentMethod.BOLETO, PaymentStatus.CLOSED): frozenset(),
}

VALID_STATUSES: dict[PaymentMethod, frozenset[PaymentStatus]] = {
    PaymentMethod.CARD: frozenset(
        {
            PaymentStatus.AUTHORIZED,
            PaymentStatus.PARTIALLY_CAPTURED,
            PaymentStatus.CAPTURED,
            PaymentStatus.PARTIALLY_REFUNDED,
            PaymentStatus.REFUNDED,
            PaymentStatus.VOIDED,
            PaymentStatus.CHARGEBACK,
            PaymentStatus.EXPIRED,
        }
    ),
    PaymentMethod.PIX: frozenset(
        {
            PaymentStatus.PENDING,
            PaymentStatus.CAPTURED,
            PaymentStatus.PARTIALLY_REFUNDED,
            PaymentStatus.REFUNDED,
            PaymentStatus.CHARGEBACK,
            PaymentStatus.EXPIRED,
        }
    ),
    PaymentMethod.BOLETO: frozenset(
        {
            PaymentStatus.PENDING,
            PaymentStatus.CAPTURED,
            PaymentStatus.PARTIALLY_REFUNDED,
            PaymentStatus.REFUNDED,
            PaymentStatus.CHARGEBACK,
            PaymentStatus.EXPIRED,
            PaymentStatus.CLOSED,
        }
    ),
}


def allowed_actions(method: PaymentMethod, status: PaymentStatus) -> frozenset[PaymentAction]:
    """Acoes permitidas para o par metodo/status (conjunto vazio se invalido)."""
    return _TRANSITIONS.get((method, status), frozenset())


def _require_positive(amount_cents: int) -> None:
    if amount_cents <= 0:
        raise AmountMustBePositiveError("valor deve ser positivo")


def _require_tz(value: datetime, field: str) -> None:
    if value.tzinfo is None:
        raise DomainValidationError(f"{field} precisa de timezone")


class Payment:
    """Agregado de pagamento imutavel: toda acao retorna uma nova versao.

    Invariantes verificadas na construcao e em cada transicao:
    `0 <= captured_cents <= amount_cents` e
    `0 <= refunded_cents <= captured_cents`.
    """

    __slots__ = (
        "amount_cents",
        "captured_cents",
        "chargeback_cents",
        "created_at",
        "expires_at",
        "idempotency_key",
        "method",
        "payment_id",
        "refunded_cents",
        "status",
        "updated_at",
        "version",
    )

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

    def __init__(
        self,
        *,
        payment_id: str,
        idempotency_key: str,
        method: PaymentMethod,
        status: PaymentStatus,
        amount_cents: int,
        captured_cents: int,
        refunded_cents: int,
        chargeback_cents: int,
        created_at: datetime,
        updated_at: datetime,
        expires_at: datetime | None,
        version: int,
    ) -> None:
        if not payment_id or len(payment_id) > 80:
            raise DomainValidationError("payment_id invalido")
        if not idempotency_key or len(idempotency_key) > 120:
            raise DomainValidationError("idempotency_key invalida")
        if amount_cents <= 0:
            raise AmountMustBePositiveError("amount_cents deve ser positivo")
        if not 0 <= captured_cents <= amount_cents:
            raise DomainValidationError("captured_cents fora do intervalo")
        if not 0 <= refunded_cents <= captured_cents:
            raise RefundExceedsCapturedError("refunded_cents fora do intervalo")
        if chargeback_cents < 0 or chargeback_cents > captured_cents - refunded_cents:
            raise DomainValidationError("chargeback_cents fora do intervalo")
        if version < 1:
            raise DomainValidationError("version deve ser >= 1")
        if status not in VALID_STATUSES[method]:
            raise DomainValidationError(f"status {status.value} invalido para {method.value}")
        _require_tz(created_at, "created_at")
        _require_tz(updated_at, "updated_at")
        if expires_at is not None:
            _require_tz(expires_at, "expires_at")

        object.__setattr__(self, "payment_id", payment_id)
        object.__setattr__(self, "idempotency_key", idempotency_key)
        object.__setattr__(self, "method", method)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "amount_cents", amount_cents)
        object.__setattr__(self, "captured_cents", captured_cents)
        object.__setattr__(self, "refunded_cents", refunded_cents)
        object.__setattr__(self, "chargeback_cents", chargeback_cents)
        object.__setattr__(self, "created_at", created_at)
        object.__setattr__(self, "updated_at", updated_at)
        object.__setattr__(self, "expires_at", expires_at)
        object.__setattr__(self, "version", version)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("Payment e imutavel")

    def __repr__(self) -> str:
        return (
            f"Payment(id={self.payment_id!r}, method={self.method.value!r}, "
            f"status={self.status.value!r}, amount={self.amount_cents}, "
            f"captured={self.captured_cents}, refunded={self.refunded_cents}, v={self.version})"
        )

    # ---------- fabricas ----------

    @classmethod
    def authorize_card(
        cls,
        *,
        payment_id: str,
        idempotency_key: str,
        amount_cents: int,
        now: datetime,
        hold_ttl_seconds: int,
    ) -> Payment:
        """Cria pre-autorizacao de cartao com hold expiravel."""
        if amount_cents <= 0:
            raise AmountMustBePositiveError("amount_cents deve ser positivo")
        if hold_ttl_seconds <= 0:
            raise DomainValidationError("hold_ttl_seconds deve ser positivo")
        _require_tz(now, "now")

        return cls(
            payment_id=payment_id,
            idempotency_key=idempotency_key,
            method=PaymentMethod.CARD,
            status=PaymentStatus.AUTHORIZED,
            amount_cents=amount_cents,
            captured_cents=0,
            refunded_cents=0,
            chargeback_cents=0,
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(seconds=hold_ttl_seconds),
            version=1,
        )

    @classmethod
    def create_pix(
        cls,
        *,
        payment_id: str,
        idempotency_key: str,
        amount_cents: int,
        now: datetime,
        ttl_seconds: int,
    ) -> Payment:
        """Cria cobranca PIX com QR code de validade limitada."""
        if amount_cents <= 0:
            raise AmountMustBePositiveError("amount_cents deve ser positivo")
        if ttl_seconds <= 0:
            raise DomainValidationError("ttl_seconds deve ser positivo")
        _require_tz(now, "now")

        return cls(
            payment_id=payment_id,
            idempotency_key=idempotency_key,
            method=PaymentMethod.PIX,
            status=PaymentStatus.PENDING,
            amount_cents=amount_cents,
            captured_cents=0,
            refunded_cents=0,
            chargeback_cents=0,
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(seconds=ttl_seconds),
            version=1,
        )

    @classmethod
    def issue_boleto(
        cls,
        *,
        payment_id: str,
        idempotency_key: str,
        amount_cents: int,
        now: datetime,
        due_at: datetime,
    ) -> Payment:
        """Emite boleto com data de vencimento."""
        if amount_cents <= 0:
            raise AmountMustBePositiveError("amount_cents deve ser positivo")
        _require_tz(now, "now")
        _require_tz(due_at, "due_at")
        if due_at <= now:
            raise DomainValidationError("due_at deve ser futuro")
        return cls(
            payment_id=payment_id,
            idempotency_key=idempotency_key,
            method=PaymentMethod.BOLETO,
            status=PaymentStatus.PENDING,
            amount_cents=amount_cents,
            captured_cents=0,
            refunded_cents=0,
            chargeback_cents=0,
            created_at=now,
            updated_at=now,
            expires_at=due_at,
            version=1,
        )

    # ---------- leitura ----------

    @property
    def capturable_cents(self) -> int:
        return self.amount_cents - self.captured_cents

    @property
    def refundable_cents(self) -> int:
        return self.captured_cents - self.refunded_cents

    def is_allowed(self, action: PaymentAction) -> bool:
        return action in allowed_actions(self.method, self.status)

    def ensure_allowed(self, action: PaymentAction) -> None:
        """Levanta `InvalidTransitionError` se a acao nao for permitida."""
        if not self.is_allowed(action):
            raise InvalidTransitionError(self.method.value, self.status.value, action.value)

    def _next(
        self,
        *,
        status: PaymentStatus,
        now: datetime,
        captured_cents: int | None = None,
        refunded_cents: int | None = None,
        chargeback_cents: int | None = None,
    ) -> Payment:
        _require_tz(now, "now")
        return Payment(
            payment_id=self.payment_id,
            idempotency_key=self.idempotency_key,
            method=self.method,
            status=status,
            amount_cents=self.amount_cents,
            captured_cents=self.captured_cents if captured_cents is None else captured_cents,
            refunded_cents=self.refunded_cents if refunded_cents is None else refunded_cents,
            chargeback_cents=(
                self.chargeback_cents if chargeback_cents is None else chargeback_cents
            ),
            created_at=self.created_at,
            updated_at=now,
            expires_at=self.expires_at,
            version=self.version + 1,
        )

    # ---------- acoes ----------

    def capture(self, amount_cents: int, now: datetime) -> Payment:
        """Captura total ou parcial; pode repetir ate o valor autorizado."""
        self.ensure_allowed(PaymentAction.CAPTURE)
        _require_positive(amount_cents)
        if self.expires_at is not None and now >= self.expires_at:
            raise HoldExpiredError("pre-autorizacao expirada")
        new_captured = self.captured_cents + amount_cents
        if new_captured > self.amount_cents:
            raise CaptureExceedsAuthorizedError("captura excede o valor autorizado")
        status = (
            PaymentStatus.CAPTURED
            if new_captured == self.amount_cents
            else PaymentStatus.PARTIALLY_CAPTURED
        )
        return self._next(status=status, now=now, captured_cents=new_captured)

    def void(self, now: datetime) -> Payment:
        """Cancela a pre-autorizacao e libera o hold."""
        self.ensure_allowed(PaymentAction.VOID)
        if self.expires_at is not None and now >= self.expires_at:
            raise HoldExpiredError("pre-autorizacao expirada")
        return self._next(status=PaymentStatus.VOIDED, now=now)

    def refund(self, amount_cents: int, now: datetime) -> Payment:
        """Estorna total ou parcial; soma dos estornos <= capturado."""
        self.ensure_allowed(PaymentAction.REFUND)
        _require_positive(amount_cents)
        new_refunded = self.refunded_cents + amount_cents
        if new_refunded > self.captured_cents:
            raise RefundExceedsCapturedError("estorno excede o valor capturado")
        status = (
            PaymentStatus.REFUNDED
            if new_refunded == self.captured_cents
            else PaymentStatus.PARTIALLY_REFUNDED
        )
        return self._next(status=status, now=now, refunded_cents=new_refunded)

    def chargeback(self, now: datetime) -> Payment:
        """Registra chargeback do valor capturado ainda nao estornado."""
        self.ensure_allowed(PaymentAction.CHARGEBACK)
        amount = self.refundable_cents
        if amount <= 0:
            raise AmountMustBePositiveError("nao ha valor para chargeback")
        return self._next(status=PaymentStatus.CHARGEBACK, now=now, chargeback_cents=amount)

    def settle(self, now: datetime) -> Payment:
        """Liquida PIX/boleto recebido (pagamento confirmado)."""
        self.ensure_allowed(PaymentAction.SETTLE)
        if (
            self.method is PaymentMethod.PIX
            and self.expires_at is not None
            and now > self.expires_at
        ):
            raise HoldExpiredError("PIX expirado")
        return self._next(status=PaymentStatus.CAPTURED, now=now, captured_cents=self.amount_cents)

    def expire(self, now: datetime) -> Payment:
        """Expira hold/pre-autorizacao ou cobranca pendente vencida."""
        self.ensure_allowed(PaymentAction.EXPIRE)
        if self.expires_at is None or now < self.expires_at:
            raise NotYetExpiredError("ainda nao venceu")
        return self._next(status=PaymentStatus.EXPIRED, now=now)

    def close(self, now: datetime) -> Payment:
        """Baixa manual de boleto (escritural, sem liquidacao)."""
        self.ensure_allowed(PaymentAction.CLOSE)
        return self._next(status=PaymentStatus.CLOSED, now=now)
