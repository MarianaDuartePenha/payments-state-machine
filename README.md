# payments-state-machine — PIX, boleto, cartão e pré-autorização

Máquina de estados do domínio de pagamentos do e-commerce fictício **`loja_01`**.
Modela **autorização, pré-autorização com hold, captura total/parcial, cancelamento,
estorno, chargeback, liquidação e expiração** de forma imutável, com transições
proibidas que levantam exceção e idempotência por chave.

![CI](https://github.com/MarianaDuartePenha/payments-state-machine/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

## O problema

Fluxo de pagamento não é um `if status == "pago"`. Cartão tem pré-autorização que
expira, captura que pode ser parcial e repetida, estorno que não pode passar do
capturado e chargeback que chega depois. PIX expira; boleto vence e é baixado. Sem uma
máquina de estados explícita, cada correção cria um caminho inválido — e cobrança
duplicada.

## A solução

`Payment` é um agregado **imutável** (frozen) com uma tabela `(método, status) → ações
permitidas`. Toda ação que não está na tabela levanta `InvalidTransitionError` antes de
tocar em persistência. Os casos de uso aplicam a ação, gravam o novo estado e o registro
de idempotência **na mesma transação**, com lock otimista por `version`.

## Máquina de estados (cartão)

```mermaid
stateDiagram-v2
    [*] --> AUTHORIZED: authorize
    AUTHORIZED --> PARTIALLY_CAPTURED: capture(parcial)
    AUTHORIZED --> CAPTURED: capture(total)
    AUTHORIZED --> VOIDED: void
    AUTHORIZED --> EXPIRED: hold vence
    PARTIALLY_CAPTURED --> PARTIALLY_CAPTURED: capture(parcial)
    PARTIALLY_CAPTURED --> CAPTURED: capture(saldo)
    CAPTURED --> PARTIALLY_REFUNDED: refund(parcial)
    CAPTURED --> REFUNDED: refund(total)
    PARTIALLY_REFUNDED --> PARTIALLY_REFUNDED: refund(parcial)
    PARTIALLY_REFUNDED --> REFUNDED: refund(saldo)
    CAPTURED --> CHARGEBACK: chargeback
    PARTIALLY_REFUNDED --> CHARGEBACK: chargeback
```

PIX: `PENDING → CAPTURED (settle) | EXPIRED | REFUNDED`.
Boleto: `PENDING → CAPTURED (settle) | CLOSED | EXPIRED | REFUNDED`.

## Invariantes

- `amount_cents > 0`; `0 ≤ captured ≤ amount`; `0 ≤ refunded ≤ captured`.
- Soma de estornos **nunca** excede o capturado.
- Chargeback só após captura e dentro do saldo não estornado.
- Pré-autorização expirada não pode ser capturada (`HoldExpiredError`).
- `authorize` nunca é permitido em pagamento existente.
- Chave de idempotência reaproveitada com outro valor → `IdempotencyConflictError`.

## Arquitetura

```
src/payments_state_machine/
  domain/            Payment imutável, tabela de transições, erros
  application/       comandos, portas (PaymentRepository, Clock), casos de uso, service
  infrastructure/    SQLite (BEGIN IMMEDIATE + versão otimista), memória, SystemClock
  interfaces/        CLI operacional (authorize, pix, boleto, capture, refund, ...)
  main.py            composition root
```

`domain` não conhece SQLite, CLI nem relógio do sistema — `Clock` é injetado.

## Como rodar

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"

loja01-payments --db payments.db authorize --payment-id pay_1 --key k1 --amount 10000 --hold-hours 24
loja01-payments --db payments.db capture  --payment-id pay_1 --key k2 --amount 4000
loja01-payments --db payments.db refund   --payment-id pay_1 --key k3 --amount 1000
loja01-payments --db payments.db show     --payment-id pay_1
loja01-payments --db payments.db list
loja01-payments --db payments.db expire-holds
```

Com Docker:

```bash
docker build -t loja01-payments .
docker run --rm -v "%cd%":/data loja01-payments --db /data/payments.db list
```

## Comandos

| Comando | Ação | Método |
|---|---|---|
| `authorize` | pré-autoriza cartão com hold | CARD |
| `pix` | cria cobrança com TTL | PIX |
| `boleto` | emite boleto com vencimento | BOLETO |
| `capture` | captura total/parcial | CARD |
| `void` | cancela pré-autorização | CARD |
| `refund` | estorna total/parcial | todos |
| `chargeback` | registra chargeback | CARD |
| `settle` | liquida PIX/boleto | PIX, BOLETO |
| `close` | baixa boleto | BOLETO |
| `expire-holds` | expira holds/cobranças vencidas | todos |
| `show` / `list` | consulta | — |

## Testes

```bash
pytest
```

- **126 testes**, **90,87% de cobertura** (gate de 90%).
- **Tabela exaustiva**: para cada método e status, todas as ações são testadas —
  permitidas executam, proibidas levantam `InvalidTransitionError`.
- Integração com SQLite real (arquivo temporário), idempotência atômica, lock otimista,
  CLI ponta a ponta e clock fake para expiração.

## Decisões técnicas

- **Agregado imutável** com transições que retornam novo `Payment` + incremento de
  `version`: elimina mutação parcial e torna o lock otimista natural.
- **Tabela de transições explícita** em vez de `if`s: o teste exaustivo cobre o produto
  cartesiano status × ação.
- **`BEGIN IMMEDIATE` + `WHERE version = ?`**: pagamento e operação idempotente são
  gravados juntos; concorrência não perde atualização.
- **Valores em centavos (`int`)**: sem erro de ponto flutuante em dinheiro.
- **`Clock` injetável**: expiração testável sem `sleep`.
- **`expires_at` em todo hold/cobrança**: o job `expire-holds` é idempotente.

## Segurança

- Nenhum dado de cartão é armazenado — apenas valores, status e identificadores
  (PCI DSS: PAN/CVV nunca tocam o serviço; tokenização é do adquirente).
- SQL sempre parametrizado; constraints no banco replicam as invariantes.
- Idempotência obrigatória em toda ação: replay não cobra duas vezes.
- Lock otimista impede lost update entre processos.
- Logs e CLI não imprimem segredo; `.env` fora do versionamento.
- CI roda `bandit`, `pip-audit`, `ruff`, `mypy` e testes.

- [`SECURITY.md`](SECURITY.md)
- [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md)
- [`docs/INCIDENT_RESPONSE.md`](docs/INCIDENT_RESPONSE.md) — exemplo de dupla cobrança
  detectada por conciliação, contenção, estorno em massa e correção.

## English summary

Payment state machine for the fictional store `loja_01`: immutable aggregate covering
card pre-authorization with expiring holds, partial/multiple capture, void, partial and
full refund, chargeback, PIX expiry and boleto settlement. Explicit transition table
with forbidden transitions raising errors, atomic idempotency and optimistic locking on
SQLite. 126 tests, 90.9% coverage, exhaustive status × action matrix, and an incident
plan for double charging.
