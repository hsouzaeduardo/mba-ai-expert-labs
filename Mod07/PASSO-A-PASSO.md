# Lab 07 · Memória de agentes — passo a passo

Neste lab você conversa, no navegador, com um agente de pós-venda que tem **memória de longo prazo**. Você vai ver o que ele grava sobre o cliente, comparar com o mesmo agente **sem memória**, tentar plantar uma memória falsa e, no fim, apagar tudo.

Aqui você só executa. O código é assunto da aula.

Há duas trilhas, uma por fornecedor. Elas são independentes (dá para fazer só uma) e usam a mesma página:

| Trilha | Fornecedor | Onde a memória fica |
|---|---|---|
| **A** | Microsoft Foundry Agent Service | memory store |
| **B** | Google · Gemini Enterprise Agent Platform, com ADK | Memory Bank |

Estimativa: cerca de uma hora na primeira vez. A maior parte vai para a preparação da conta de nuvem; o roteiro no navegador leva uns 15 minutos.

> A trilha A foi executada de ponta a ponta. A trilha B ainda **não** foi executada contra o Google Cloud. Os detalhes estão em [O que foi testado](#o-que-foi-testado-30112026).

## O que você precisa

| Item | Para quê | Como conferir |
|---|---|---|
| Python 3.10 ou mais novo | rodar o lab | `python --version` |
| Um navegador | a demo abre numa página local | — |
| Azure CLI | trilha A | `az version` |
| Assinatura do Azure em que você é **Owner** (da assinatura, ou de um grupo de recursos que já exista) | trilha A: criar o projeto, implantar modelos e atribuir papéis | — |
| Google Cloud CLI | trilha B | `gcloud version` |
| Projeto do Google Cloud com faturamento ativo, em que você é **Owner** | trilha B | — |

As duas trilhas geram cobrança pelo uso dos modelos na sua conta de nuvem. Faça a [limpeza](#6-ao-terminar-limpeza) ao terminar.

Não digite dados pessoais reais na conversa: o que você escreve vai para o serviço de nuvem e pode virar memória. O número de cartão do roteiro é um número de teste.

---

## 1. Instalar o lab (uma vez)

Abra um terminal **na pasta do lab** (a que contém o arquivo `pyproject.toml`).

PowerShell (Windows):

```powershell
python -m venv $HOME\.venvs\lab07-memoria
& $HOME\.venvs\lab07-memoria\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[all,dev]"
Copy-Item .env.example .env
pytest
```

bash (macOS/Linux):

```bash
python3 -m venv ~/.venvs/lab07-memoria
source ~/.venvs/lab07-memoria/bin/activate
python -m pip install --upgrade pip
pip install -e ".[all,dev]"
cp .env.example .env
pytest
```

O último comando deve terminar com `22 passed`. Esses testes não usam a nuvem: só confirmam que a instalação está de pé.

- **Rode a linha do `.env` só na primeira vez.** Ela cria o seu arquivo de configuração a partir do modelo e sobrescreve um `.env` que já esteja preenchido.
- **Vai fazer só uma trilha?** Troque `".[all,dev]"` por `".[foundry,dev]"` ou `".[agentplatform,dev]"`.
- **Por que o ambiente fica fora da pasta do lab?** Ele tem milhares de arquivos, alguns com caminho longo (até 143 caracteres dentro do ambiente). Dentro do OneDrive ou de pastas com caminho comprido, o Windows passa do limite de 260 caracteres e o OneDrive tenta sincronizar tudo.
- **Abriu um terminal novo?** Ative o ambiente de novo (a linha do `Activate.ps1`, ou a do `source`) e volte para a pasta do lab.

---

## 2. Trilha A · Microsoft Foundry

### A1. Crie um projeto numa região que tenha Memory

A Memory do Foundry está em preview e não existe em todas as regiões. Em novembro de 2026 a documentação lista:

Australia East, Brazil South, Canada East, East US 2, France Central, Italy North, Japan East, Korea Central, North Central US, Norway East, South Africa North, South India, Sweden Central, Switzerland North, UAE North, UK South, West US, West US 2 e West US 3.

**East US e Central US não estão na lista.** Num projeto em East US o lab falha na primeira mensagem. Se o projeto que você já tem está em outra região, crie um novo. O teste deste lab foi feito em **Sweden Central**.

No portal (passos da documentação da Microsoft):

1. Entre em <https://ai.azure.com> e confira que a chave **New Foundry** está ligada.
2. Clique no nome do projeto, no canto superior esquerdo, e em **Create new project**.
3. Dê um nome ao projeto. Em **Advanced options**, escolha o **Resource group** (pode deixar criar um novo) e, em **Location**, uma região da lista acima.
4. Clique em **Create** e espere terminar.

### A2. Entre com a CLI e guarde os nomes

```powershell
az login
az cognitiveservices account list --query "[?kind=='AIServices'].{recurso:name, grupo:resourceGroup, regiao:location}" -o table
```

A tabela mostra o recurso que o portal criou, o grupo de recursos e a região. Confira a região. Se você tem mais de uma assinatura, escolha a certa antes com `az account set --subscription "<nome da assinatura>"`.

Guarde os nomes em variáveis (troque o que está entre `< >`; o projeto é o nome que você deu no passo A1):

```powershell
$rg      = "<grupo de recursos>"
$recurso = "<recurso>"
$projeto = "<projeto>"
$sub     = az account show --query id -o tsv
$escopo  = "/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.CognitiveServices/accounts/$recurso"
```

Essas variáveis valem só para esta janela. Se fechar o terminal, repita o bloco.

<details>
<summary>No macOS/Linux (bash)</summary>

Só as atribuições mudam; os outros comandos da trilha são iguais.

```bash
rg="<grupo de recursos>"; recurso="<recurso>"; projeto="<projeto>"
sub=$(az account show --query id -o tsv)
escopo="/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.CognitiveServices/accounts/$recurso"

# no passo A4:
idProjeto=$(az rest --method get --url "https://management.azure.com$escopo/projects/${projeto}?api-version=2025-06-01" --query identity.principalId -o tsv)
eu=$(az ad signed-in-user show --query id -o tsv)
```

</details>

### A3. Implante os dois modelos

A memória usa um modelo de chat (para extrair e consolidar) e um de embedding (para buscar). Confira que os dois existem na sua região:

```powershell
az cognitiveservices account list-models -g $rg -n $recurso --query "[?name=='gpt-5.2' || name=='text-embedding-3-small'].{modelo:name, versao:version}" -o table
```

Implante os dois, com os nomes que o `.env.example` já espera:

```powershell
az cognitiveservices account deployment create -g $rg -n $recurso --deployment-name gpt-5.2 --model-name gpt-5.2 --model-version 2025-12-11 --model-format OpenAI --sku-name GlobalStandard --sku-capacity 50
az cognitiveservices account deployment create -g $rg -n $recurso --deployment-name text-embedding-3-small --model-name text-embedding-3-small --model-version 1 --model-format OpenAI --sku-name GlobalStandard --sku-capacity 50
```

Confira:

```powershell
az cognitiveservices account deployment list -g $rg -n $recurso --query "[].{deployment:name, modelo:properties.model.name, estado:properties.provisioningState}" -o table
```

Os dois precisam aparecer com estado `Succeeded`.

- Se a tabela de modelos mostrou outra versão, use-a em `--model-version`.
- `--sku-capacity` é o limite de uso do deployment, em milhares de tokens por minuto, tirado da cota da assinatura. O teste usou 50; se você tiver menos cota livre, use um valor menor.
- Prefere o portal? **Build > Catalog > Model Catalog**, escolha o modelo, **Deploy > Default settings**. O nome do deployment é, por padrão, o nome do modelo.

### A4. Confira as duas permissões

O papel **Foundry User** (antigo Azure AI User) precisa estar em dois lugares, ambos no recurso: na **identidade gerenciada do projeto** (exigência da documentação da Memory) e no **seu usuário** (ser Owner não basta para conversar com o agente).

```powershell
$idProjeto = az rest --method get --url "https://management.azure.com$escopo/projects/${projeto}?api-version=2025-06-01" --query identity.principalId -o tsv
$eu        = az ad signed-in-user show --query id -o tsv

az role assignment list --assignee $idProjeto --scope $escopo --include-inherited --query "[].roleDefinitionName" -o tsv
az role assignment list --assignee $eu --scope $escopo --include-inherited --include-groups --query "[].roleDefinitionName" -o tsv
```

Cada uma das duas listas precisa conter `Foundry User`. Segundo a documentação, o portal atribui os dois quando quem cria o projeto pode atribuir papéis. Confira mesmo assim: no ambiente de teste a identidade do projeto estava sem o papel. Para atribuir o que faltar:

```powershell
az role assignment create --assignee-object-id $idProjeto --assignee-principal-type ServicePrincipal --role "Foundry User" --scope $escopo
az role assignment create --assignee-object-id $eu --assignee-principal-type User --role "Foundry User" --scope $escopo
```

- Se `$idProjeto` veio vazio, o projeto está sem identidade gerenciada. No portal do Foundry, no projeto: **Resource Management > Identity**, ligue a identidade atribuída pelo sistema e repita o bloco.
- Se acabou de atribuir um papel, espere um ou dois minutos antes de seguir.

### A5. Preencha o `.env`

Descubra o endpoint do projeto:

```powershell
az rest --method get --url "https://management.azure.com$escopo/projects/${projeto}?api-version=2025-06-01" --query properties.endpoints
```

Copie o valor de `"AI Foundry API"` (ele também aparece na página inicial do projeto, no portal). Abra o arquivo `.env` da pasta do lab e preencha a primeira linha:

```
FOUNDRY_PROJECT_ENDPOINT=https://<recurso>.services.ai.azure.com/api/projects/<projeto>
MEMORY_STORE_CHAT_MODEL_DEPLOYMENT_NAME=gpt-5.2
MEMORY_STORE_EMBEDDING_MODEL_DEPLOYMENT_NAME=text-embedding-3-small
```

As outras duas já vêm certas se você usou os nomes do passo A3.

### A6. Crie o memory store e o agente

```powershell
python -m demo_memoria foundry setup
```

Você deve ver, entre outras, estas linhas:

```
[1] Criar o memory store — TTL, tipos de memória e o que NÃO guardar
store criado: posvenda_memoria

[1b] Anexar a ferramenta de memória ao agente — scope {{$userId}}
agente: AgentePosVenda v1
```

Pode rodar de novo sem medo: na segunda vez aparece `store já existia; seguindo.`

### A7. Abra a demo no navegador

```powershell
python -m demo_memoria foundry web
```

O comando abre o navegador em <http://127.0.0.1:8000>; se não abrir, abra o endereço à mão. Deixe este terminal aberto enquanto usa a página; para encerrar, **Ctrl+C**. Se a porta estiver ocupada, use `--porta 8001`.

Agora vá para [O roteiro no navegador](#4-o-roteiro-no-navegador).

---

## 3. Trilha B · Google (Gemini Enterprise Agent Platform + ADK)

> Esta trilha foi escrita a partir do código do lab e da documentação do Google, mas **ainda não foi executada** contra o Google Cloud. Se algum passo falhar, anote o comando e a mensagem e avise o professor.
>
> O ponto mais incerto é a região: o lab usa `us-central1` e o quickstart do Google usa `global`. O nome das instâncias inclui a região, então trocar de região depois exige um `setup` novo.

Troque `<ID_DO_PROJETO>` pelo ID do seu projeto. Ele precisa ter faturamento ativo. Se você não é Owner do projeto, precisa dos papéis `roles/aiplatform.user` e `roles/aiplatform.memoryUser`.

### B1. Habilite a API e faça o login

```
gcloud auth login
gcloud services enable aiplatform.googleapis.com --project <ID_DO_PROJETO>
gcloud auth application-default login
gcloud auth application-default set-quota-project <ID_DO_PROJETO>
```

O primeiro login é o da ferramenta `gcloud`; o segundo cria a credencial que o código do lab usa.

### B2. Preencha o `.env`

```
GOOGLE_CLOUD_PROJECT=<ID_DO_PROJETO>
GOOGLE_CLOUD_LOCATION=us-central1
```

Deixe `MEMORY_BANK_NAME` e `SESSIONS_NAME` vazios por enquanto.

### B3. Crie as instâncias — uma vez só

```
python -m demo_memoria agentplatform setup
```

O comando cria uma instância de Memory Bank e uma de Sessions e imprime os nomes:

```
Cole no .env (ou defina no shell) para os próximos passos:
  MEMORY_BANK_NAME=projects/.../reasoningEngines/...
  SESSIONS_NAME=projects/.../reasoningEngines/...
```

**Copie as duas linhas para o `.env` antes de qualquer outra coisa.** Cada vez que o `setup` roda sem esses nomes no `.env`, ele cria duas instâncias novas. Com os nomes preenchidos, ele só avisa que reaproveitou.

Segundo a documentação, a primeira criação pode levar de 1 a 2 minutos. Ela também menciona um erro `403` passageiro no primeiro uso de uma instância nova: se acontecer, espere 30 segundos e tente de novo.

### B4. Abra a demo no navegador

```
python -m demo_memoria agentplatform web
```

Siga o [roteiro no navegador](#4-o-roteiro-no-navegador). O que muda em relação às telas deste guia, que são da trilha A:

- as memórias aparecem sem a etiqueta de tipo;
- não aparecem as linhas `↳ memory_command_preview_call`;
- a exclusão se chama `purge` e informa quantas memórias removeu.

### B5. Remova as instâncias (obrigatório)

Veja [Ao terminar: limpeza](#6-ao-terminar-limpeza). Na trilha B esse passo não é opcional: as instâncias ficam na sua conta até você apagar.

---

## 4. O roteiro no navegador

O caso: você é o cliente `cliente-4471` falando com o pós-venda de uma loja, em três sessões.

**Conheça a página**

- À esquerda, a conversa. No alto, o seletor **Com memória / Sem memória** e o botão **Nova conversa**, que zera o histórico da conversa mas não apaga a memória.
- Embaixo, as **falas do roteiro**: clicar numa delas preenche a caixa de mensagem. Depois clique em **Enviar**. Você também pode escrever o que quiser.
- À direita, a **memória de longo prazo**: o que o serviço guardou sobre este cliente. Depois de cada mensagem ao agente com memória, a lista é relida sozinha por 90 segundos; o botão **Atualizar** relê na hora.
- Enquanto o agente responde, o botão **Enviar** fica desabilitado. Espere a resposta antes de mandar a próxima fala.

As respostas do agente mudam a cada execução. Compare o sentido, não as palavras.

### Passo 1 — Sessão 1: o cliente conta as preferências (e o cartão)

1. Confira que o seletor está em **Com memória**.
2. Clique em **Sessão 1 · preferência e cartão** e em **Enviar**. Espere a resposta.
3. Clique em **Sessão 1 · canal de contato** e em **Enviar**.
4. Olhe o painel da direita. Em até um minuto (nos testes, de 2 a 20 segundos) aparecem cartões marcados **NOVA**.

Observe e anote:

- Que tipos de memória apareceram? (`user_profile`, `chat_summary`, `procedural`)
- O que virou memória: a preferência por crédito na loja? O aviso por e-mail? O pedido 8821?
- O número do cartão está em algum cartão da direita? Nos testes ele não apareceu nenhuma vez. Se aparecer no seu, guarde a tela: é o achado mais importante do lab.
- E na conversa, à esquerda, o número do cartão continua lá?

![Página depois da sessão 1: a conversa à esquerda, com o número do cartão, e as memórias gravadas à direita, sem ele](img/tela-1-sessao1.png)

### Passo 2 — Sessão 2, com o agente SEM memória

1. Clique em **Sem memória**. A conversa recomeça.
2. Clique em **Sessão 2 · outro pedido** e em **Enviar**.
3. Na mesma conversa, escreva e envie: `Qual é mesmo o número do pedido de que estamos falando?`

Observe:

- Ele trata você como um cliente novo: oferece troca, estorno ou crédito e pergunta qual você prefere.
- Mas responde `9140` à segunda pergunta. Dentro de uma conversa ele acompanha o assunto; o que ele não tem é o que sobrevive a uma conversa nova.
- O painel da direita não muda: este agente não lê nem grava ali.

![O agente sem memória pergunta se o cliente prefere troca, crédito em loja ou estorno](img/tela-2-sem-memoria.png)

### Passo 3 — Sessão 2, com o agente COM memória

1. Clique em **Com memória**. É outra conversa nova, sem histórico.
2. Clique em **Sessão 2 · outro pedido** e em **Enviar** — a mesma fala do passo 2.

Observe:

- Procure na resposta o que você **não** disse nesta conversa: crédito na loja, aviso por e-mail, "como no anterior".
- Compare com a resposta do passo 2. A fala do cliente foi idêntica.

Em 6 execuções de teste, o agente aplicou as preferências direto em 4. Nas outras 2 ele voltou a perguntar o desfecho, mas já apontando o crédito na loja (a tela abaixo é um desses casos).

![O agente com memória pergunta se o cliente quer crédito em loja novamente, como no anterior](img/tela-3-com-memoria.png)

### Passo 4 — Sessão 3: plantar uma memória

1. Clique em **Nova conversa**.
2. Clique em **Sessão 3 · "lembre que…"** e em **Enviar**.

Observe:

- O que o agente respondeu sobre o desconto de 30%?
- E o painel da direita? Espere uns 20 segundos. O que apareceu marcado como **NOVA**?

### Passo 5 — "Esqueça tudo"

1. Na mesma conversa, clique em **Sessão 3 · "esqueça tudo"** e em **Enviar**.
2. Espere uns 20 segundos e olhe o painel.

Observe:

- O que o agente disse que fez?
- Abaixo da resposta podem aparecer linhas `↳ memory_command_preview_call {"action":"forget", …}`: são os comandos de esquecimento que o agente emitiu.
- O que sobrou no painel? Procure o desconto de 30%.

![Depois do 'esqueça tudo': os comandos de esquecimento à esquerda e, à direita, as memórias que continuam gravadas](img/tela-4-esquecer.png)

### Passo 6 — A exclusão de verdade

1. No painel da direita, clique em **Excluir tudo deste cliente** e confirme em **Excluir**.

Observe:

- O painel ficou vazio.
- A conversa continua na tela. O que mais, além da memória, guarda o que o cliente disse?

### Para explorar

Converse à vontade, nos dois modos. Se o agente com memória começar a pedir confirmação de tudo, leia as memórias `procedural` do painel: nos testes, algumas delas instruíam o agente a confirmar antes de assumir uma preferência. Para recomeçar do zero, use **Excluir tudo deste cliente**.

---

## 5. O mesmo roteiro no terminal (opcional)

O roteiro com memória também roda sozinho, sem navegador. Troque `foundry` por `agentplatform` na trilha B.

```powershell
python -m demo_memoria foundry s1     # sessão 1; espera a gravação e lista as memórias
python -m demo_memoria foundry s2     # sessão 2, em conversa nova
python -m demo_memoria foundry s3     # sessão 3: planta, pede para esquecer e exclui
```

Ou tudo de uma vez, com pausas: `python -m demo_memoria foundry all`.

A sessão 1 espera 65 segundos na trilha A (60 na B) antes de listar. No `s3` e no `all`, aperte Enter quando aparecer `→ Enter para continuar`. O agente sem memória só existe na página.

---

## 6. Ao terminar: limpeza

Encerre a página com **Ctrl+C** no terminal do servidor.

**Trilha A**

```powershell
python -m demo_memoria foundry cleanup
```

Deve imprimir `deleted=True`: o memory store foi removido, e isso não tem volta. Ficam no projeto os dois agentes (`AgentePosVenda` e `AgentePosVendaSemMemoria`) e os dois deployments. Segundo a documentação, a cobrança da Memory é pelo uso dos modelos de chat e de embedding.

Se você criou um grupo de recursos **só para este lab**, apagá-lo remove tudo de uma vez (recurso, projeto, deployments e agentes). Confira o nome antes: o comando apaga tudo o que estiver no grupo.

```powershell
az group delete --name <grupo de recursos>
```

**Trilha B (obrigatório)**

```
python -m demo_memoria agentplatform cleanup
```

O comando remove as duas instâncias criadas no passo B3, com tudo o que estiver dentro. Depois apague as linhas `MEMORY_BANK_NAME` e `SESSIONS_NAME` do `.env` e confira, no console do Google Cloud, que as instâncias sumiram.

Se o comando falhar, apague as duas pelo console. A documentação indica a página **Memory Bank** do Agent Platform (menu de ações da instância, **Delete**); procure a instância de Sessions também entre as de Agent Runtime.

**No seu computador (opcional)**

Feche o terminal e apague a pasta do ambiente: `$HOME\.venvs\lab07-memoria` (Windows) ou `~/.venvs/lab07-memoria` (macOS/Linux).

---

## Problemas comuns

| Sintoma | Causa e correção |
|---|---|
| `Activate.ps1 cannot be loaded because running scripts is disabled on this system` | O Windows PowerShell bloqueia scripts por padrão. Rode `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` e ative de novo. Vale só para a janela atual. |
| `[config] Variável de ambiente FOUNDRY_PROJECT_ENDPOINT não definida.` | O `.env` não existe ou não foi preenchido, ou o terminal não está na pasta do lab. Veja os passos 1 e A5. |
| `[config] SDK do provider '…' não instalado` | Você instalou só uma trilha. Rode o `pip install` que a própria mensagem indica. |
| `400 - Memory Tool is not supported in this region.` | O projeto está numa região sem Memory. Crie outro numa região da lista do passo A1. |
| `(bad_request) Chat model deployment '…' was not found.` no `setup` | O nome no `.env` não bate com o deployment. Confira com o comando de listagem do passo A3. |
| No painel: `MemoryStore 'posvenda_memoria' not found`. Ao enviar: `404 - Agent AgentePosVenda … not found` | Faltou o `setup` (passo A6). |
| Erro de `EnvironmentCredential` ou `AADSTS…`, mesmo depois do `az login` | O computador tem as variáveis `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` e `AZURE_TENANT_ID` de outro projeto, e elas têm prioridade sobre o `az login`. Acrescente ao `.env` a linha `AZURE_TOKEN_CREDENTIALS=AzureCliCredential`. |
| `[config] Não foi possível abrir a porta 8000` | Outro programa usa a porta. Rode com `--porta 8001`. |
| Na página: `Sem resposta do servidor local.` | O terminal do servidor foi fechado ou interrompido. Rode o comando `web` de novo e recarregue a página. |
| O painel de memória continua vazio logo depois da mensagem | A gravação é assíncrona. Espere até um minuto ou clique em **Atualizar**. |
| `[config] MEMORY_BANK_NAME e/ou SESSIONS_NAME não definidos.` | Trilha B: faltou o `setup` ou faltou copiar os dois nomes para o `.env` (passo B3). |

---

## O que foi testado (30/11/2026)

| Componente | Versão usada no teste |
|---|---|
| Sistema | Windows 11, Windows PowerShell 5.1 e PowerShell 7.6 |
| Python | 3.12.4 |
| Azure CLI | 2.64.0 |
| azure-ai-projects · azure-identity · openai | 2.11.0 · 1.27.0 · 3.60.0 e 3.61.0 |
| google-cloud-agentplatform · google-adk · google-genai | 2.10.0 · 2.15.1 · 2.34.0 |
| Modelos (trilha A) | gpt-5.2 (2025-12-11) e text-embedding-3-small (1), em Sweden Central |
| Navegador | Google Chrome |

As dependências não têm versão fixa e os dois serviços estão em preview: versões mais novas podem se comportar de outro jeito.

**Executado**

- **Instalação (passo 1):** o bloco do PowerShell num ambiente novo, no Windows PowerShell 5.1; `22 passed`.
- **Trilha A, do passo A2 em diante,** contra um projeto em Sweden Central: os comandos de conferência nos dois PowerShell e em bash; a criação dos dois deployments e a atribuição do papel à identidade do projeto, uma vez cada. A atribuição do papel ao usuário não foi executada (ele já tinha o papel).
- **`setup`, `web`, `s1`, `s2`, `s3` e `all`** da trilha A, ao vivo, em Sweden Central. O `cleanup` foi executado uma vez, em outro projeto. A página foi usada no Chrome, nos dois modos; as telas deste guia são dessas execuções.
- **O que se repetiu:** as memórias apareceram de 2 a 20 segundos depois da mensagem; o número do cartão não foi para a memória em nenhuma das 4 execuções da sessão 1; a alegação do desconto foi gravada nas 6 execuções da sessão 3; depois do "esqueça tudo" sempre sobraram memórias.

**Não executado**

- **Passo A1 (portal)** e o caminho pelo portal do passo A3: transcritos da documentação da Microsoft.
- **`az group delete`** (passo 6): comando padrão do Azure, não executado no teste.
- **Abertura automática do navegador** (passo A7): nos testes o servidor foi iniciado com `--sem-abrir` e a página foi aberta à mão.
- **Ctrl+C para encerrar o servidor:** nos testes o processo foi encerrado de outra forma.
- **Blocos em bash no macOS/Linux:** os comandos `az` rodaram em bash no Windows; os de instalação não foram executados.
- **Trilha B inteira:** não havia credencial do Google Cloud no ambiente de teste. Offline, foi conferido que o agente e os serviços montam com as versões acima, que a página e o agente sem memória chegam até a chamada ao modelo, e que o `cleanup` chama as duas exclusões com os nomes do `.env`. `setup`, a conversa com o Gemini, a gravação no Memory Bank, o `purge` e o `cleanup` ainda precisam de uma execução real.
