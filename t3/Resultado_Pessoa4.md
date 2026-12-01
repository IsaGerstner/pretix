# 5. Resultado dos testes — testes unitários e de integração (Pessoa 4)

Os casos de teste unitários (U01–U07) e de integração (I01–I07) da tabela 4.2 foram implementados em dois arquivos novos no fork do grupo, sem alterar nenhum arquivo do Pretix:

- `src/tests/base/test_t3_waitinglist_unit.py` — 7 testes unitários, que chamam diretamente `WaitingListEntry.send_voucher()` e `WaitingListEntry.clean_duplicate()`;
- `src/tests/presale/test_t3_waitinglist_integration.py` — 7 testes de integração, que reaproveitam a classe `BaseCheckoutTestCase` do Pretix e exercitam juntos o banco de dados, a tarefa de distribuição automática `assign_automatically`, o checkout (`/checkout/confirm/`) e o formulário da lista de espera (`/waitinglist/`) pelo cliente de testes do Django.

O nome de cada função de teste começa com o ID do caso (por exemplo, `test_i04_compra_no_instante_exato_do_vencimento`), de modo que a tabela 4.2 e o código podem ser comparados diretamente. Para os casos de valor limite de horário (U02, I01, I04, I05 e I06) foi usado o `freezegun`, que congela o relógio no instante exato da fronteira.

Comando de execução (dentro de `src`):

```
python -m pytest tests/base/test_t3_waitinglist_unit.py tests/presale/test_t3_waitinglist_integration.py -v
```

**Resultado: 14 testes executados, 14 aprovados e 0 falhas** (cerca de 8 segundos; o resultado também é o mesmo em paralelo com `-n 4`). Os dois arquivos passam nas verificações de estilo usadas pelo projeto (`flake8` e `isort`).

| ID | Teste | Resultado |
| :--- | :--- | :--- |
| U01 | `test_u01_cota_com_exatamente_1_vaga` | Passou |
| U02 | `test_u02_validade_minima_1_hora` | Passou |
| U03 | `test_u03_limite_1_com_1_inscricao_case_insensitive` | Passou |
| U04 | `test_u04_limite_2_com_1_inscricao` | Passou |
| U05 | `test_u05_limite_2_com_2_inscricoes` | Passou |
| U06 | `test_u06_inscricao_anonimizada` | Passou |
| U07 | `test_u07_inscricao_que_ja_recebeu_voucher_nao_conta_no_limite` | Passou |
| I01 | `test_i01_desempate_mesma_prioridade_vai_para_mais_antiga` | Passou |
| I02 | `test_i02_compra_com_voucher_da_lista` | Passou |
| I03 | `test_i03_mesmo_voucher_segunda_compra_recusada` | Passou |
| I04 | `test_i04_compra_no_instante_exato_do_vencimento` | Passou |
| I05 | `test_i05_voucher_vencido_1_minuto` | Passou |
| I06 | `test_i06_voucher_vencido_vaga_vai_para_proximo_da_fila` | Passou |
| I07 | `test_i07_inscricao_duplicada_pela_pagina` | Passou |

**Defeitos encontrados:** nenhum. Em todos os casos o Pretix se comportou conforme as regras de negócio RN01 a RN08 descritas na seção 3.6.

**Cuidados para que os testes não passassem "por acidente":**

- Nos casos de recusa (I03 e I05), o teste confere o motivo da mensagem de erro, e não apenas a existência de um erro. Numa primeira versão, o I03 passava porque o carrinho estava vazio (o Pretix abre um carrinho novo depois de cada pedido), e não porque o voucher já tinha sido usado. O teste foi corrigido para usar o carrinho atual, e hoje ele só passa com a mensagem do Pretix de que o voucher já atingiu o número máximo de usos. No I03, a cota também é aumentada antes da segunda compra, para que a recusa venha do voucher e não da falta de vaga.
- No I04 (fronteira do vencimento), fizemos uma verificação manual parecida com um teste de mutação: com o relógio a apenas 1 microssegundo depois de `valid_until`, o teste falha. Isso mostra que ele realmente distingue "no instante exato" (compra aceita) de "depois do instante" (compra recusada), confirmando que o Pretix usa a comparação `valid_until < now()`.
- No I01, as três inscrições foram criadas fora da ordem de `pk` (a mais antiga não é a de menor `pk`). Assim, o teste só passa se o desempate for de fato pela data de criação (`created`), como diz a RN01.
- O I06 também confere o estado intermediário: enquanto o voucher do primeiro da fila ainda vale, ele reserva a vaga e uma nova distribuição não envia nenhum voucher. Só depois do vencimento o segundo inscrito recebe um voucher novo, e o primeiro não ganha outro.

**Observação sobre o U07:** na tabela 4.2, a entrada do U07 usa um produto B diferente. Mas uma inscrição para outro produto seria aceita de qualquer forma, já que a combinação produto/e-mail é diferente, e isso não testaria a regra de que `clean_duplicate` conta só inscrições sem voucher. Por isso, o teste verifica os dois casos: o mesmo produto A, que testa de fato essa regra, e o produto B. Sugerimos ajustar a coluna "Entrada" do U07 para "mesmo produto A (e também produto B)".
