# Modelo de Segurança — payments-state-machine

## Classificação dos dados

| Campo | Classificação | Observação |
|---|---|---|
| `payment_id`, `idempotency_key` | Interno | identificadores opacos |
| `amount_cents`, `captured_cents`, `refunded_cents` | Financeiro | auditáveis |
| `method`, `status`, `created_at`, `expires_at` | Interno | — |
| PAN, CVV, validade, nome do portador | **Não tratado** | PCI DSS: fora do escopo |

## Por que não armazenar dados de cartão

Guardar PAN/CVV exige conformidade PCI DSS completa (criptografia, segmentação,
auditoria, scan trimestral). O desenho correto é **tokenizar no adquirente** e guardar
apenas o token e os valores. Este repositório segue esse desenho: não existe campo para
dado de cartão.

## Fronteiras de confiança

```
Operador/CLI ──► PaymentService ──► domínio ──► repositório ──► SQLite
   (confiável)      (valida)        (invariantes)  (parametrizado)
```

- Entrada: comandos/CLI validam tamanho e valores.
- Dinheiro: inteiro em centavos; soma de estornos validada no domínio **e** no banco.
- Banco: constraints `CHECK` replicam as invariantes para defesa em profundidade.

## Controles por arquivo

| Controle | Arquivo |
|---|---|
| Tabela de transições | `domain/payment.py` |
| Invariantes de valor | `domain/payment.py` |
| Idempotência | `application/use_cases.py`, `infrastructure/sqlite_repository.py` |
| Lock otimista | `infrastructure/sqlite_repository.py` |
| SQL parametrizado | `infrastructure/sqlite_repository.py` |
| Validação de comando | `application/dto.py` |
| Config por ambiente | `config.py` |

## Limitações

- Sem autenticação/autorização própria: a CLI assume operador confiável; em produção a
  API na frente usaria JWT/RBAC.
- Sem criptografia em repouso no SQLite local.
- Sem trilha de auditoria imutável (WORM): `operations` é auditável, não append-only.
