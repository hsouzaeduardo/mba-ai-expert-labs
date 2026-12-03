# Demo do Módulo 8 — evento → agente → aprovação

O agente de pós-venda deixa de ser um chat e vira um consumidor de fila. O evento "produto com defeito"
do pedido 8821 chega, o agente consulta o ERP legado sozinho e **para** antes de estornar.
Depois o mesmo evento chega de novo e nada acontece duas vezes.

## Arquivos
| Arquivo | Papel |
|---|---|
| `legado_mcp.py` | ERP legado de mentira, servidor MCP: `consultar_pedido` (leitura) e `estornar_pedido` (escrita idempotente) |
| `agente.py` | cria o agente no Foundry com duas ferramentas MCP (leitura `never`, escrita `always`), processa evento, aplica decisão |
| `estado.py` | eventos processados + aprovações pendentes (Table Storage ou JSON local) |
| `function_app.py` | gatilho de Service Bus → `agente.processar_evento` |
| `enviar_evento.py` | publica o evento (`--de-novo` reenvia o mesmo fato com outro MessageId) |
| `aprovar.py` | lista pendências e aprova/nega |
| `demo_local.py` | **plano B**: o mesmo roteiro sem Service Bus nem Functions |

## Preparação (uma vez)
```bash
pip install -r requirements.txt
az login
export FOUNDRY_PROJECT_ENDPOINT="https://<conta>.services.ai.azure.com/api/projects/<projeto>"
export FOUNDRY_MODEL="<deployment>"            # ou "<conexao-apim>/<modelo>" para passar pelo gateway
```
1. **Legado no ar e alcançável pelo Foundry** (o serviço chama a URL de fora, não do seu notebook):
   ```bash
   export LEGADO_HOSTS="<host-publico>"        # ex.: abc123-8000.brs.devtunnels.ms
   python legado_mcp.py                        # porta 8000, caminho /mcp
   devtunnel host -p 8000 --allow-anonymous    # em outro terminal
   export LEGADO_MCP_URL="https://<host-publico>/mcp"
   ```
   Para aula, o ideal é publicar em Container Apps e, se quiser mostrar o gateway, importar como MCP server no API Management.
2. **Service Bus**: namespace Standard, fila `eventos-pos-venda` com *duplicate detection* ligado (janela de 10 min) e `MaxDeliveryCount` 3.
   Sua identidade precisa de *Azure Service Bus Data Sender*; a Function, de *Data Receiver*.
3. **Functions local**: `local.settings.json` com `ServiceBusConnection__fullyQualifiedNamespace`, `FILA_EVENTOS`,
   `AzureWebJobsStorage` (Azurite serve) e as variáveis acima. `func start`.

## Roteiro (20 min)
| Tempo | Passo | O que a turma vê |
|---|---|---|
| 0:00 | `python enviar_evento.py` | log da Function: o agente chamou `consultar_pedido` e devolveu `aguardando_aprovacao` |
| 4:00 | `python aprovar.py` | a pendência: ferramenta, argumentos, chave. A mensagem já saiu da fila: quem espera é o processo |
| 7:00 | `python aprovar.py <chave> s` | `EST-0001`. Abrir `legado_db.json` |
| 10:00 | `python enviar_evento.py` (mesmo MessageId) | o broker descarta: a Function nem acorda |
| 13:00 | `python enviar_evento.py --de-novo` | MessageId novo passa pelo broker; o consumidor responde `ignorado` |
| 16:00 | `python -c "import legado_mcp as l; print(l.estornar('8821', 349.90, 'outra'))"` | a ferramenta devolve o `EST-0001` com `repetido: true` |
| 18:00 | trocar `require_approval` da escrita para `never` e mostrar o diff | a única linha que separa "sugere" de "executa" |

**Plano B** (sem fila): `python demo_local.py` faz os passos 1, 2, 3 e 4 em um terminal.
**Plano C** (sem rede): mostrar `legado_mcp.py` + os slides 14 e 19.

## O que é simplificação de demo
- A chave de idempotência viaja no texto do evento e o modelo a repassa. O legado não confia nisso: também barra
  pelo pedido. Em produção, mande a chave por cabeçalho da ferramenta MCP (structured inputs), fora do alcance do modelo.
- O servidor MCP está sem autenticação. Em produção: project connection + identidade do agente (Entra Agent ID) ou OAuth em nome do usuário.
- O aprovador é um script. Em produção é um workflow (Logic Apps, Teams, fila de backoffice) que grava quem aprovou.

## Estado da verificação (30/11/2026)
`legado_mcp.py` foi executado e testado (HTTP, idempotência, bloqueio de Host). `agente.py`, `function_app.py`,
`enviar_evento.py` e `aprovar.py` seguem os exemplos oficiais do Microsoft Learn mas **não foram executados contra
um projeto Foundry nem contra um Service Bus real** neste ambiente. Rode o roteiro inteiro uma vez antes da aula.
