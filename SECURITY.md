# Política de Segurança — payments-state-machine

## Versões suportadas

| Versão | Suporte |
|--------|---------|
| 0.1.x  | ✅       |

## Como reportar

- Canal: `security@loja01.example` (fictício).
- Confirmação em até **2 dias úteis**; correção crítica em **7 dias**.
- Disclosure coordenada em **90 dias**.
- Não abra issue pública com detalhe explorável.

## Modelo de ameaças (STRIDE)

| Ameaça | Cenário | Controle | Onde está |
|---|---|---|---|
| Spoofing | Comando em nome de outro merchant | Identidade/merchant fora do agregado; autorização na borda | `interfaces/cli.py` |
| Tampering | Alterar valor capturado/estornado | Agregado imutável + invariantes + `CHECK` no SQLite | `domain/payment.py`, `sqlite_repository.py` |
| Repudiation | Negar que pediu estorno | Registro de operação com chave e timestamp | `operations` |
| Information disclosure | Vazar dados de cartão | PAN/CVV nunca armazenados; só valores e status | modelo de dados |
| DoS | Repetir captura em loop | Idempotência por chave + lock otimista | `use_cases.py` |
| Elevation | Reaproveitar chave com outro valor | `IdempotencyConflictError` | `use_cases.py` |

## Controles implementados

- [x] Transições proibidas levantam exceção — `domain/payment.py`
- [x] Invariantes de valor/captura/estorno/chargeback — `domain/payment.py`
- [x] Idempotência atômica (estado + operação) — `sqlite_repository.py`
- [x] Lock otimista por `version` — `sqlite_repository.py`
- [x] SQL parametrizado — `sqlite_repository.py`
- [x] Constraints no banco replicam regras — `sqlite_repository.py`
- [x] Clock injetável (sem depender do relógio do SO) — `application/ports.py`
- [x] Nenhum dado de cartão armazenado (PCI DSS) — modelo de dados
- [x] `bandit` e `pip-audit` no CI

## Dados tratados

| Dado | Classificação | Onde | Retenção |
|---|---|---|---|
| `payment_id`, `idempotency_key` | Interno | SQLite | Enquanto necessário para conciliação |
| Valores, status, timestamps | Interno/financeiro | SQLite | 5 anos (fiscal) |
| Dados de cartão (PAN/CVV) | **Não tratado** | — | — |

## Limites conhecidos

- SQLite local, não um banco transacional distribuído.
- Não há autenticação na CLI: o controle é do host/operador.
- Não integra adquirente real; o fluxo é exercitado pela CLI e pelos testes.

## Verificação local

```bash
pip install -e ".[dev]"
ruff check .
mypy src
bandit -r src -ll
pytest
```
