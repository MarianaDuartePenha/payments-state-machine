"""Casos de uso da maquina de estados de pagamento."""

from __future__ import annotations

from datetime import timedelta

from ..domain.errors import IdempotencyConflictError, PaymentNotFoundError
from ..domain.payment import Payment, PaymentAction, PaymentMethod, PaymentStatus
from .dto import (
    AuthorizeCommand,
    CaptureCommand,
    ChargebackCommand,
    CloseBoletoCommand,
    CreatePixCommand,
    IssueBoletoCommand,
    OperationRecord,
    PaymentView,
    RefundCommand,
    SettleCommand,
    VoidCommand,
)
from .ports import Clock, PaymentRepository


class _BaseUseCase:
    def __init__(self, repository: PaymentRepository, clock: Clock) -> None:
        self._repository = repository
        self._clock = clock

    def _load(self, payment_id: str) -> Payment:
        payment = self._repository.get(payment_id)
        if payment is None:
            raise PaymentNotFoundError(f"pagamento {payment_id} nao encontrado")
        return payment

    def _replay(
        self, key: str, payment_id: str, action: PaymentAction
    ) -> PaymentView | None:
        record = self._repository.get_operation(key)
        if record is None:
            return None
        if record.payment_id != payment_id or record.action is not action:
            raise IdempotencyConflictError(
                "chave de idempotencia ja usada em outra operacao"
            )
        return PaymentView.from_payment(self._load(payment_id))

    def _commit(
        self, payment: Payment, key: str, action: PaymentAction
    ) -> PaymentView:
        record = OperationRecord(
            key=key,
            payment_id=payment.payment_id,
            action=action,
            created_at=self._clock.now(),
        )
        if self._repository.save_with_operation(payment, record):
            return PaymentView.from_payment(payment)
        existing = self._repository.get_operation(key)
        if (
            existing is None
            or existing.payment_id != payment.payment_id
            or existing.action is not action
        ):
            raise IdempotencyConflictError(
                "chave de idempotencia ja usada em outra operacao"
            )
        return PaymentView.from_payment(self._load(payment.payment_id))

    def _idempotent_create(
        self,
        *,
        command_key: str,
        payment_id: str,
        method: PaymentMethod,
        amount_cents: int,
        factory: Payment,
    ) -> PaymentView:
        existing = self._repository.find_by_idempotency_key(command_key)
        if existing is not None:
            self._assert_same_request(existing, payment_id, method, amount_cents)
            return PaymentView.from_payment(existing)
        if self._repository.add(factory):
            return PaymentView.from_payment(factory)
        existing = self._repository.find_by_idempotency_key(command_key)
        if existing is None:
            raise IdempotencyConflictError("payment_id ja utilizado")
        self._assert_same_request(existing, payment_id, method, amount_cents)
        return PaymentView.from_payment(existing)

    @staticmethod
    def _assert_same_request(
        existing: Payment,
        payment_id: str,
        method: PaymentMethod,
        amount_cents: int,
    ) -> None:
        if (
            existing.payment_id != payment_id
            or existing.method is not method
            or existing.amount_cents != amount_cents
        ):
            raise IdempotencyConflictError(
                "chave de idempotencia reaproveitada com outro comando"
            )


class AuthorizePayment(_BaseUseCase):
    """Pre-autoriza cartao; mesma chave devolve o pagamento existente."""

    def execute(self, command: AuthorizeCommand) -> PaymentView:
        payment = Payment.authorize_card(
            payment_id=command.payment_id,
            idempotency_key=command.idempotency_key,
            amount_cents=command.amount_cents,
            now=self._clock.now(),
            hold_ttl_seconds=command.hold_hours * 3600,
        )
        return self._idempotent_create(
            command_key=command.idempotency_key,
            payment_id=command.payment_id,
            method=PaymentMethod.CARD,
            amount_cents=command.amount_cents,
            factory=payment,
        )


class CreatePixPayment(_BaseUseCase):
    """Cria cobranca PIX idempotente."""

    def execute(self, command: CreatePixCommand) -> PaymentView:
        payment = Payment.create_pix(
            payment_id=command.payment_id,
            idempotency_key=command.idempotency_key,
            amount_cents=command.amount_cents,
            now=self._clock.now(),
            ttl_seconds=command.ttl_minutes * 60,
        )
        return self._idempotent_create(
            command_key=command.idempotency_key,
            payment_id=command.payment_id,
            method=PaymentMethod.PIX,
            amount_cents=command.amount_cents,
            factory=payment,
        )


class IssueBoleto(_BaseUseCase):
    """Emite boleto idempotente com vencimento em N dias."""

    def execute(self, command: IssueBoletoCommand) -> PaymentView:
        now = self._clock.now()
        payment = Payment.issue_boleto(
            payment_id=command.payment_id,
            idempotency_key=command.idempotency_key,
            amount_cents=command.amount_cents,
            now=now,
            due_at=now + timedelta(days=command.due_days),
        )
        return self._idempotent_create(
            command_key=command.idempotency_key,
            payment_id=command.payment_id,
            method=PaymentMethod.BOLETO,
            amount_cents=command.amount_cents,
            factory=payment,
        )


class CapturePayment(_BaseUseCase):
    """Captura total/parcial; repetir a mesma chave nao captura de novo."""

    def execute(self, command: CaptureCommand) -> PaymentView:
        replay = self._replay(
            command.idempotency_key, command.payment_id, PaymentAction.CAPTURE
        )
        if replay is not None:
            return replay
        payment = self._load(command.payment_id)
        updated = payment.capture(command.amount_cents, self._clock.now())
        return self._commit(updated, command.idempotency_key, PaymentAction.CAPTURE)


class VoidPayment(_BaseUseCase):
    """Cancela pre-autorizacao e libera o hold."""

    def execute(self, command: VoidCommand) -> PaymentView:
        replay = self._replay(
            command.idempotency_key, command.payment_id, PaymentAction.VOID
        )
        if replay is not None:
            return replay
        payment = self._load(command.payment_id)
        updated = payment.void(self._clock.now())
        return self._commit(updated, command.idempotency_key, PaymentAction.VOID)


class RefundPayment(_BaseUseCase):
    """Estorna parcial/total; a soma dos estornos nao excede o capturado."""

    def execute(self, command: RefundCommand) -> PaymentView:
        replay = self._replay(
            command.idempotency_key, command.payment_id, PaymentAction.REFUND
        )
        if replay is not None:
            return replay
        payment = self._load(command.payment_id)
        updated = payment.refund(command.amount_cents, self._clock.now())
        return self._commit(updated, command.idempotency_key, PaymentAction.REFUND)


class HandleChargeback(_BaseUseCase):
    """Registra chargeback apos captura."""

    def execute(self, command: ChargebackCommand) -> PaymentView:
        replay = self._replay(
            command.idempotency_key, command.payment_id, PaymentAction.CHARGEBACK
        )
        if replay is not None:
            return replay
        payment = self._load(command.payment_id)
        updated = payment.chargeback(self._clock.now())
        return self._commit(
            updated, command.idempotency_key, PaymentAction.CHARGEBACK
        )


class SettlePayment(_BaseUseCase):
    """Liquida PIX/boleto recebido."""

    def execute(self, command: SettleCommand) -> PaymentView:
        replay = self._replay(
            command.idempotency_key, command.payment_id, PaymentAction.SETTLE
        )
        if replay is not None:
            return replay
        payment = self._load(command.payment_id)
        updated = payment.settle(self._clock.now())
        return self._commit(updated, command.idempotency_key, PaymentAction.SETTLE)


class CloseBoleto(_BaseUseCase):
    """Baixa manual de boleto ainda pendente."""

    def execute(self, command: CloseBoletoCommand) -> PaymentView:
        replay = self._replay(
            command.idempotency_key, command.payment_id, PaymentAction.CLOSE
        )
        if replay is not None:
            return replay
        payment = self._load(command.payment_id)
        updated = payment.close(self._clock.now())
        return self._commit(updated, command.idempotency_key, PaymentAction.CLOSE)


class ExpireHolds(_BaseUseCase):
    """Expira holds de cartao e cobrancas PIX/boleto vencidas."""

    def execute(self) -> list[PaymentView]:
        now = self._clock.now()
        expired: list[PaymentView] = []
        for payment in self._repository.list_payments():
            if payment.status not in {PaymentStatus.AUTHORIZED, PaymentStatus.PENDING}:
                continue
            if payment.expires_at is None or payment.expires_at > now:
                continue
            updated = payment.expire(now)
            self._repository.save(updated)
            expired.append(PaymentView.from_payment(updated))
        return expired


class GetPayment(_BaseUseCase):
    """Consulta o estado atual do agregado."""

    def execute(self, payment_id: str) -> PaymentView:
        return PaymentView.from_payment(self._load(payment_id))


class ListPayments(_BaseUseCase):
    """Lista pagamentos para conciliacao/operacao."""

    def execute(self) -> list[PaymentView]:
        return [
            PaymentView.from_payment(payment)
            for payment in self._repository.list_payments()
        ]
