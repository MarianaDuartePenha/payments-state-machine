"""Fachada da aplicacao usada pela CLI e por integracoes."""

from __future__ import annotations

from .dto import (
    AuthorizeCommand,
    CaptureCommand,
    ChargebackCommand,
    CloseBoletoCommand,
    CreatePixCommand,
    IssueBoletoCommand,
    PaymentView,
    RefundCommand,
    SettleCommand,
    VoidCommand,
)
from .ports import Clock, PaymentRepository
from .use_cases import (
    AuthorizePayment,
    CapturePayment,
    CloseBoleto,
    CreatePixPayment,
    ExpireHolds,
    GetPayment,
    HandleChargeback,
    IssueBoleto,
    ListPayments,
    RefundPayment,
    SettlePayment,
    VoidPayment,
)


class PaymentService:
    """Composition root sem I/O: recebe repositorio e clock injetados."""

    def __init__(self, repository: PaymentRepository, clock: Clock) -> None:
        self._repository = repository
        self._clock = clock

    def authorize(self, command: AuthorizeCommand) -> PaymentView:
        return AuthorizePayment(self._repository, self._clock).execute(command)

    def create_pix(self, command: CreatePixCommand) -> PaymentView:
        return CreatePixPayment(self._repository, self._clock).execute(command)

    def issue_boleto(self, command: IssueBoletoCommand) -> PaymentView:
        return IssueBoleto(self._repository, self._clock).execute(command)

    def capture(self, command: CaptureCommand) -> PaymentView:
        return CapturePayment(self._repository, self._clock).execute(command)

    def void(self, command: VoidCommand) -> PaymentView:
        return VoidPayment(self._repository, self._clock).execute(command)

    def refund(self, command: RefundCommand) -> PaymentView:
        return RefundPayment(self._repository, self._clock).execute(command)

    def chargeback(self, command: ChargebackCommand) -> PaymentView:
        return HandleChargeback(self._repository, self._clock).execute(command)

    def settle(self, command: SettleCommand) -> PaymentView:
        return SettlePayment(self._repository, self._clock).execute(command)

    def close_boleto(self, command: CloseBoletoCommand) -> PaymentView:
        return CloseBoleto(self._repository, self._clock).execute(command)

    def expire_holds(self) -> list[PaymentView]:
        return ExpireHolds(self._repository, self._clock).execute()

    def get(self, payment_id: str) -> PaymentView:
        return GetPayment(self._repository, self._clock).execute(payment_id)

    def list(self) -> list[PaymentView]:
        return ListPayments(self._repository, self._clock).execute()
