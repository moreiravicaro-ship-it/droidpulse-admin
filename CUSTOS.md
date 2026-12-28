# DroidPulse — preços e infraestrutura

Data da estimativa: 2026-12-28

## Arquitetura recomendada

- **VPS Contabo Cloud VPS 4**: 4 vCPU, 8 GB RAM e 100 GB SSD para painel, API, portal do cliente, PostgreSQL, fila de tarefas e backups.
- **VMOS Cloud**: celulares Android alugados, controlados por API/ADB.
- **Proxy brasileiro individual** por aparelho.
- O VPS não roda a farm inteira; ele coordena licenças, clientes, pagamentos e tarefas. Os Androids ficam no provedor especializado.

## Preços aplicados

| Plano | Aparelhos | Preço/mês | Preço por aparelho |
|---|---:|---:|---:|
| Starter | 2 | R$ 129 | R$ 64,50 |
| Pro | 5 | R$ 299 | R$ 59,80 |
| Agency | 15 | R$ 799 | R$ 53,27 |

## Conta alvo por aparelho

Meta operacional: manter celular + proxy + câmbio/taxas em até aproximadamente R$ 45 por aparelho/mês, usando VMOS em prazo maior e proxy brasileiro em volume.

| Plano | Receita | Custo variável alvo | Sobra antes do VPS, pagamento, impostos e suporte |
|---|---:|---:|---:|
| Starter | R$ 129 | R$ 90 | R$ 39 |
| Pro | R$ 299 | R$ 225 | R$ 74 |
| Agency | R$ 799 | R$ 675 | R$ 124 |

O VPS é custo fixo compartilhado entre todos os clientes. Com poucos clientes ele pesa mais; conforme a base cresce, o custo por cliente cai.

## Condições para manter lucro

- Comprar aparelhos VMOS em prazo maior quando houver cliente pagante.
- Negociar proxy brasileiro em volume.
- Não liberar aparelho antes da confirmação do pagamento.
- Pausar ou cancelar aparelho/proxy no vencimento.
- Revisar preços se dólar, VMOS ou proxy subirem.
- Testar TikTok, proxy brasileiro e API/ADB em 1 aparelho antes de vender em escala.
