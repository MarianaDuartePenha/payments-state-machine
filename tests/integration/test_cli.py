"""Testes da CLI operacional (persistencia real em SQLite temporario)."""

from __future__ import annotations

import json
from pathlib import Path

from payments_state_machine.interfaces.cli import main


def _run(db: Path, capsys: object, *args: str) -> tuple[int, dict[str, object] | list[object]]:
    code = main(["--db", str(db), *args])
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert captured.err == "" or code != 0
    if code != 0:
        return code, json.loads(captured.err)
    return code, json.loads(captured.out)


def test_cli_authorize_capture_refund_show_list(tmp_path: Path, capsys: object) -> None:
    db = tmp_path / "payments.db"

    code, payload = _run(
        db,
        capsys,
        "authorize",
        "--payment-id",
        "pay_1",
        "--key",
        "k1",
        "--amount",
        "10000",
        "--hold-hours",
        "24",
    )
    assert code == 0
    assert payload["status"] == "authorized"  # type: ignore[index]
    assert payload["method"] == "card"  # type: ignore[index]

    code, payload = _run(
        db, capsys, "capture", "--payment-id", "pay_1", "--key", "k2", "--amount", "4000"
    )
    assert code == 0
    assert payload["status"] == "partially_captured"  # type: ignore[index]
    assert payload["captured_cents"] == 4000  # type: ignore[index]

    code, payload = _run(
        db, capsys, "refund", "--payment-id", "pay_1", "--key", "k3", "--amount", "1000"
    )
    assert code == 0
    assert payload["refunded_cents"] == 1000  # type: ignore[index]

    code, payload = _run(db, capsys, "show", "--payment-id", "pay_1")
    assert code == 0
    assert payload["payment_id"] == "pay_1"  # type: ignore[index]

    code, payload = _run(db, capsys, "list")
    assert code == 0
    assert isinstance(payload, list)
    assert len(payload) == 1


def test_cli_pix_settle_and_boleto_close(tmp_path: Path, capsys: object) -> None:
    db = tmp_path / "payments.db"

    code, pix = _run(
        db,
        capsys,
        "pix",
        "--payment-id",
        "pix_1",
        "--key",
        "kp",
        "--amount",
        "5000",
        "--ttl-minutes",
        "30",
    )
    assert code == 0
    assert pix["status"] == "pending"  # type: ignore[index]

    code, settled = _run(
        db, capsys, "settle", "--payment-id", "pix_1", "--key", "ks"
    )
    assert code == 0
    assert settled["status"] == "captured"  # type: ignore[index]

    code, boleto = _run(
        db,
        capsys,
        "boleto",
        "--payment-id",
        "bol_1",
        "--key",
        "kb",
        "--amount",
        "7000",
        "--due-days",
        "3",
    )
    assert code == 0
    assert boleto["status"] == "pending"  # type: ignore[index]

    code, closed = _run(
        db, capsys, "close", "--payment-id", "bol_1", "--key", "kc"
    )
    assert code == 0
    assert closed["status"] == "closed"  # type: ignore[index]


def test_cli_void_and_chargeback(tmp_path: Path, capsys: object) -> None:
    db = tmp_path / "payments.db"

    _run(
        db,
        capsys,
        "authorize",
        "--payment-id",
        "pay_a",
        "--key",
        "ka",
        "--amount",
        "1000",
        "--hold-hours",
        "1",
    )
    code, voided = _run(db, capsys, "void", "--payment-id", "pay_a", "--key", "kv")
    assert code == 0
    assert voided["status"] == "voided"  # type: ignore[index]

    _run(
        db,
        capsys,
        "authorize",
        "--payment-id",
        "pay_b",
        "--key",
        "kb",
        "--amount",
        "1000",
        "--hold-hours",
        "1",
    )
    _run(db, capsys, "capture", "--payment-id", "pay_b", "--key", "kcap", "--amount", "1000")
    code, chargeback = _run(
        db, capsys, "chargeback", "--payment-id", "pay_b", "--key", "kcb"
    )
    assert code == 0
    assert chargeback["status"] == "chargeback"  # type: ignore[index]


def test_cli_domain_error_returns_2(tmp_path: Path, capsys: object) -> None:
    db = tmp_path / "payments.db"
    code, payload = _run(db, capsys, "show", "--payment-id", "inexistente")
    assert code == 2
    assert payload["error"] == "PaymentNotFoundError"  # type: ignore[index]


def test_cli_invalid_transition_returns_2(tmp_path: Path, capsys: object) -> None:
    db = tmp_path / "payments.db"
    _run(
        db,
        capsys,
        "authorize",
        "--payment-id",
        "pay_1",
        "--key",
        "k1",
        "--amount",
        "1000",
        "--hold-hours",
        "1",
    )
    code, payload = _run(
        db, capsys, "refund", "--payment-id", "pay_1", "--key", "k2", "--amount", "100"
    )
    assert code == 2
    assert "error" in payload  # type: ignore[operator]


def test_cli_expire_holds_empty(tmp_path: Path, capsys: object) -> None:
    db = tmp_path / "payments.db"
    code, payload = _run(db, capsys, "expire-holds")
    assert code == 0
    assert payload == []
