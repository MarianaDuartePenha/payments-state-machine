# Arquitetura — payments-state-machine

## Camadas

```
interfaces/cli.py          argparse → PaymentService → JSON
application/
  dto.py                   comandos validados + PaymentView
  ports.py                 PaymentRepository, Clock
  use_cases.py             Authorize, Capture, Void, Refund, Chargeback, ...
  service.py               fachada
domain/
  payment.py               Payment imutável + tabela de transições
  errors.py                erros de domínio
infrastructure/
  sqlite_repository.py     persistência atômica + lock otimista
  memory_repository.py     mesma semântica em memória
  clock.py                 SystemClock
main.py                    composition root
```

Regra: `interfaces → application → domain`; `infrastructure` implementa portas de
`application`. `domain` não importa nada de `infrastructure` nem de `interfaces`.

## Tabela de transições (resumo)

| Método | Status | Ações permitidas |
|---|---|---|
| CARD | `AUTHORIZED` | `capture`, `void`, `expire` |
| CARD | `PARTIALLY_CAPTURED` | `capture`, `refund`, `expire` |
| CARD | `CAPTURED` | `refund`, `chargeback` |
| CARD | `PARTIALLY_REFUNDED` | `refund`, `chargeback` |
| CARD | `REFUNDED` | — |
| CARD | `VOIDED` / `EXPIRED` | — |
| PIX | `PENDING` | `settle`, `expire` |
| PIX | `CAPTURED` | `refund` |
| BOLETO | `PENDING` | `settle`, `close`, `expire` |
| BOLETO | `CAPTURED` | `refund` |

A tabela completa é `_TRANSITIONS` em `domain/payment.py` e é validada por
`tests/unit/test_transition_table.py` para **todas** as combinações status × ação.

## Fluxo de captura

```
CLI capture --payment-id --key --amount
  → CaptureCommand (valida textos)
  → CapturePayment.execute
      → repo.get(payment_id)                 (PaymentNotFoundError)
      → repo.get_operation(key)              (replay → devolve estado atual)
      → payment.capture(amount, now)         (HoldExpired / CaptureExceeds / transição)
          → novo Payment version+1
      → repo.save_with_operation(payment, record)
          BEGIN IMMEDIATE
          INSERT operations (PK op_key)      (duplicata → rollback, False)
          UPDATE payments ... WHERE version = version-1
          COMMIT
      → PaymentView
```

## Idempotência e concorrência

- A chave de operação é a PK de `operations`; duas requisições concorrentes não gravam
  duas vezes.
- O `UPDATE ... WHERE version = ?` garante que só uma escrita vence; a outra recebe
  `DomainValidationError` (versão otimista inválida).
- Em memória, o mesmo contrato é implementado com `RLock` e checagem de versão.

## Decisões

1. **Imutabilidade** (`object.__setattr__` bloqueado): toda transição devolve novo
   objeto, o que impede mutação acidental e facilita o teste de matriz.
2. **Centavos inteiros** em vez de `float`.
3. **Idempotência no repositório** (não em memória global): sobrevive a restart.
4. **Clock injetado**: expiração determinística nos testes.
5. **SQLite com WAL** para leitura concorrente no laboratório; o mesmo desenho vale para
   PostgreSQL com `SELECT ... FOR UPDATE` ou `UPDATE ... WHERE version = ?`.
