# 5. Resultado dos testes — testes de sistema (Pessoa 5)

Os casos de sistema (S01–S03) da tabela 4.2 foram implementados com Playwright em arquivos novos no fork do grupo, sem alterar nenhum arquivo do Pretix:

- `src/tests/e2e_t3/__init__.py` e `src/tests/e2e_t3/conftest.py` — reaproveitam as fixtures de `tests/e2e/conftest.py` (organizador, evento, servidor ativo e `item_sold_out_with_waitinglist`) sem compilar o widget com npm;
- `src/tests/e2e_t3/test_t3_waitinglist_system.py` — 3 testes de sistema que abrem o Pretix num navegador Chromium e fazem a jornada como um cliente real.

O nome de cada função começa com o ID do caso (`test_s01_...`, `test_s02_...`, `test_s03_...`), para que a tabela 4.2 e o código possam ser comparados diretamente.

Comando de execução (dentro de `src`):

```
python -m pytest tests/e2e_t3 -v
```

**Resultado: 3 testes executados, 3 aprovados e 0 falhas** (cerca de 10 segundos). O código novo passa em `flake8` e `isort`.

| ID | Teste | O que o navegador faz | Resultado |
| :--- | :--- | :--- | :--- |
| S01 | `test_s01_cliente_entra_na_lista_de_espera` | Abre o evento, clica em *waiting list* no produto esgotado, informa o e-mail e envia | Passou: mensagem de sucesso na tela e 1 inscrição criada no banco |
| S02 | `test_s02_cliente_compra_com_voucher_da_lista` | Abre `/redeem?voucher=<código>`, adiciona ao carrinho, informa e-mail, escolhe transferência bancária e confirma o pedido | Passou: página "Thank you!" exibida, 1 pedido criado e voucher com `redeemed == 1` |
| S03 | `test_s03_cliente_tenta_usar_voucher_vencido` | Abre `/redeem?voucher=<código>` de um voucher com `valid_until` 1 minuto no passado | Passou: erro "This voucher is expired." exibido, nenhum pedido criado e voucher com `redeemed == 0` |

**Defeitos encontrados:** nenhum. Nos três casos o Pretix se comportou conforme as regras RN04 e RN05 da seção 3.6.

**Cuidados para que os testes não passassem "por acidente":**

- O S02 percorre o checkout completo pela interface (carrinho, dados, pagamento, revisão e confirmação) e confere também o banco: pedido criado e voucher consumido. Assim, a tela de sucesso sozinha não basta para o teste passar.
- O S03 confere o texto exato do erro e que não houve pedido. Fizemos uma verificação manual parecida com teste de mutação: com `valid_until` no futuro, em vez do passado, o S03 falha. Isso mostra que ele passa por causa do vencimento do voucher, e não por outro erro qualquer.
- O cenário do S02 e do S03 é preparado direto no banco (cota com 1 vaga, inscrição na lista e `send_voucher()`), como a tarefa automática faria. O envio do e-mail com o voucher não é exercitado pela interface; esse trecho fica coberto pelos testes de integração da Pessoa 4 (I02 e I06).

**Evidências:** print da execução dos testes em `t3/pessoa5/prints/execucao_testes_sistema.png`. Link do vídeo (YouTube, não listado): _<colar aqui o link depois de publicar>_.
