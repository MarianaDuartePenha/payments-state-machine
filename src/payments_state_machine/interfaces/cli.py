"""Camada de interface: CLI operacional."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from ..application.dto import (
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
from ..application.service import PaymentService
from ..config import Settings
from ..domain.errors import DomainError
from ..main import build_service


def _serialize(view: PaymentView) -> dict[str, object]:
    return {
        "payment_id": view.payment_id,
        "idempotency_key": view.idempotency_key,
        "method": view.method.value,
        "status": view.status.value,
        "amount_cents": view.amount_cents,
        "captured_cents": view.captured_cents,
        "refunded_cents": view.refunded_cents,
        "chargeback_cents": view.chargeback_cents,
        "created_at": view.created_at.isoformat(),
        "updated_at": view.updated_at.isoformat(),
        "expires_at": view.expires_at.isoformat() if view.expires_at else None,
        "version": view.version,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="loja01-payments",
        description="Maquina de estados de pagamentos da loja_01",
    )
    parser.add_argument("--db", default=None, help="caminho do SQLite (default: payments.db)")
    sub = parser.add_subparsers(dest="command", required=True)

    authorize = sub.add_parser("authorize", help="pre-autoriza cartao")
    authorize.add_argument("--payment-id", required=True)
    authorize.add_argument("--key", required=True)
    authorize.add_argument("--amount", type=int, required=True)
    authorize.add_argument("--hold-hours", type=int, default=None)

    pix = sub.add_parser("pix", help="cria cobranca PIX")
    pix.add_argument("--payment-id", required=True)
    pix.add_argument("--key", required=True)
    pix.add_argument("--amount", type=int, required=True)
    pix.add_argument("--ttl-minutes", type=int, default=30)

    boleto = sub.add_parser("boleto", help="emite boleto")
    boleto.add_argument("--payment-id", required=True)
    boleto.add_argument("--key", required=True)
    boleto.add_argument("--amount", type=int, required=True)
    boleto.add_argument("--due-days", type=int, default=3)

    capture = sub.add_parser("capture", help="captura total/parcial")
    capture.add_argument("--payment-id", required=True)
    capture.add_argument("--key", required=True)
    capture.add_argument("--amount", type=int, required=True)

    refund = sub.add_parser("refund", help="estorna total/parcial")
    refund.add_argument("--payment-id", required=True)
    refund.add_argument("--key", required=True)
    refund.add_argument("--amount", type=int, required=True)

    for name, help_text in (
        ("void", "cancela pre-autorizacao"),
        ("chargeback", "registra chargeback"),
        ("settle", "liquida PIX/boleto"),
        ("close", "baixa manual de boleto"),
    ):
        optional = sub.add_parser(name, help=help_text)
        optional.add_argument("--payment-id", required=True)
        optional.add_argument("--key", required=True)

    sub.add_parser("expire-holds", help="expira holds e cobrancas vencidas")

    show = sub.add_parser("show", help="mostra um pagamento")
    show.add_argument("--payment-id", required=True)

    sub.add_parser("list", help="lista pagamentos")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Executa a CLI; retorna 0 em sucesso e 2 em erro de dominio."""
    args = _build_parser().parse_args(argv)
    service, repository = build_service(database_path=args.db)
    try:
        result = _dispatch(service, args)
    except (DomainError, ValueError) as exc:
        print(json.dumps({"error": type(exc).__name__, "detail": str(exc)}), file=sys.stderr)
        return 2
    finally:
        repository.close()
    print(json.dumps(result, ensure_ascii=False))
    return 0


def _dispatch(service: PaymentService, args: argparse.Namespace) -> object:
    command = str(args.command)
    if command == "authorize":
        hold_hours = args.hold_hours
        if hold_hours is None:
            hold_hours = Settings().hold_ttl_hours
        view = service.authorize(
            AuthorizeCommand(
                idempotency_key=str(args.key),
                payment_id=str(args.payment_id),
                amount_cents=int(args.amount),
                hold_hours=int(hold_hours),
            )
        )
        return _serialize(view)
    if command == "pix":
        view = service.create_pix(
            CreatePixCommand(
                idempotency_key=str(args.key),
                payment_id=str(args.payment_id),
                amount_cents=int(args.amount),
                ttl_minutes=int(args.ttl_minutes),
            )
        )
        return _serialize(view)
    if command == "boleto":
        view = service.issue_boleto(
            IssueBoletoCommand(
                idempotency_key=str(args.key),
                payment_id=str(args.payment_id),
                amount_cents=int(args.amount),
                due_days=int(args.due_days),
            )
        )
        return _serialize(view)
    if command == "capture":
        return _serialize(
            service.capture(
                CaptureCommand(
                    idempotency_key=str(args.key),
                    payment_id=str(args.payment_id),
                    amount_cents=int(args.amount),
                )
            )
        )
    if command == "refund":
        return _serialize(
            service.refund(
                RefundCommand(
                    idempotency_key=str(args.key),
                    payment_id=str(args.payment_id),
                    amount_cents=int(args.amount),
                )
            )
        )
    if command in {"void", "chargeback", "settle", "close"}:
        key = str(args.key)
        payment_id = str(args.payment_id)
        if command == "void":
            view = service.void(VoidCommand(idempotency_key=key, payment_id=payment_id))
        elif command == "chargeback":
            view = service.chargeback(
                ChargebackCommand(idempotency_key=key, payment_id=payment_id)
            )
        elif command == "settle":
            view = service.settle(
                SettleCommand(idempotency_key=key, payment_id=payment_id)
            )
        else:
            view = service.close_boleto(
                CloseBoletoCommand(idempotency_key=key, payment_id=payment_id)
            )
        return _serialize(view)
    if command == "expire-holds":
        return [_serialize(item) for item in service.expire_holds()]
    if command == "show":
        return _serialize(service.get(str(args.payment_id)))
    if command == "list":
        return [_serialize(item) for item in service.list()]
    raise ValueError(f"comando desconhecido: {command}")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
