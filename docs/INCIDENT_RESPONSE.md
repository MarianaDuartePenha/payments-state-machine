# Resposta a Incidentes — payments-state-machine

Plano para **dupla cobrança / captura indevida** no `loja_01`. S1 = cobrança
duplicada em produção com dinheiro de cliente; S2 = risco iminente de duplicação;
S3 = divergência de conciliação sem cobrança extra; S4 = tentativa bloqueada pela
máquina de estados.

## 1. Detecção

Sinais:

- Duas capturas para o mesmo `payment_id` com chaves diferentes dentro do mesmo ciclo.
- Conciliação diária do adquirente com valor maior que o total de pedidos pagos.
- Cliente reclamando de duas cobranças no extrato.
- `captured_cents > amount_cents` (não deveria ser possível; sinal de corrupção).

Consulta de detecção:

```sql
SELECT p.order_id, COUNT(*) AS capturas, SUM(p.amount) AS total
FROM payments p
WHERE p.status IN ('captured', 'partially_captured')
GROUP BY p.order_id
HAVING COUNT(*) > 1 OR SUM(p.amount) > (
    SELECT o.total_amount FROM orders o WHERE o.id = p.order_id
);
```

## 2. Contenção (primeiros 15 minutos)

1. Bloquear novas capturas para o `order_id` afetado (feature flag/allowlist).
2. Congelar o job de captura e o consumer de eventos do adquirente.
3. Revogar a credencial do job e rotacionar o segredo do adquirente.
4. Preservar o banco e os logs antes de qualquer correção (ver §4).

## 3. Erradicação e recuperação

- Reconciliar transação a transação contra o extrato do adquirente.
- Estornar **apenas** a captura excedente, com chave de idempotência própria.
- Corrigir a causa: garantir que toda captura passe por `CapturePayment` com chave
  determinística (`order_id:capture:attempt`) e lock otimista.
- Teste de regressão: duas capturas concorrentes com a mesma chave → uma efetiva e a
  outra idempotente; com chaves diferentes → a segunda falha por saldo.
- Só retomar o job após conciliação zerada e teste verde.

## 4. Evidências e forense

- Snapshot do SQLite/backup, extrato do adquirente, logs de operação e chaves usadas.
- `sha256sum` de cada artefato; registrar no checklist de evidências.
- Não apagar registros de `operations`; eles provam a ordem dos eventos.

## 5. Notificação (LGPD art. 48)

Dupla cobrança em si não expõe dado pessoal, mas o incidente pode envolver valores e
identificação do cliente. Se houver exposição de dados (extrato, e-mail), notificar
ANPD e titulares. Se for apenas erro financeiro, comunicar clientes afetados e registrar
internamente, com estorno e prazo.

## 6. Comunicação

> Assunto: Correção de cobrança duplicada — loja_01
>
> Prezado(a) cliente, identificamos uma cobrança duplicada no seu pedido. O valor extra
> de R$ [valor] foi estornado em [data] e aparece na próxima fatura. Nenhum dado de
> cartão foi exposto ou armazenado. Pedimos desculpas e já corrigimos o fluxo que
> permitiu a duplicidade. Dúvidas: atendimento@loja01.example.

## 7. Pós-incidente

- RCA em 5 dias; ações com dono e prazo.
- Métricas: MTTD, MTTR, valor estornado, nº de clientes, recorrência.
- Ação estrutural: alerta de conciliação por `order_id` e teste de concorrência no CI.

## 8. Exemplo narrado (loja_01)

**T+0 — detecção.** A conciliação das 03:00 aponta 37 pedidos com duas capturas. O
relatório mostra que o job reenviou a captura após timeout do adquirente, usando uma
chave nova a cada retry.

**T+10min — contenção.** O job de captura é pausado, a credencial é rotacionada e os 37
pedidos entram em allowlist de bloqueio. Nenhuma nova captura é aceita.

**T+45min — escopo.** O extrato confirma 37 cobranças extras, total R$ 4.812,30. Os
clientes são identificados pelo `order_id`; nenhum dado de cartão está no banco.

**T+2h — correção.** O retry passa a reutilizar `order_id:capture:attempt` como chave.
Um teste de concorrência com duas threads prova que só uma captura é efetivada; a outra
é idempotente. O estorno da captura excedente usa chave própria e é registrado.

**T+6h — estornos.** Os 37 estornos são processados e conciliados; clientes recebem o
comunicado do §6.

**T+5 dias — RCA.** Causa raiz: a chave de idempotência era gerada por tentativa, não
por operação. Ação: chave determinística obrigatória, alerta de `COUNT(*) > 1` por
`order_id` e teste de concorrência no gate do CI.
