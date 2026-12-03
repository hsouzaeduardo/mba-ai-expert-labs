"""
Demo 1 — Memória no Microsoft Foundry Agent Service (preview)

Onde a memória entra (para apontar em sala):
  - MemoryStoreDefaultOptions(default_ttl_seconds=..., user_profile_details=...)
        → a decisão de retenção e minimização                    [setup]
  - MemorySearchPreviewTool(scope="{{$userId}}", update_delay=...)
        → leitura e escrita viram uma tool do agente             [setup]
  - header x-memory-user-id em cada chamada
        → o escopo vem da IDENTIDADE autenticada, nunca do texto  [responder]
  - list_memories / delete_scope
        → inspeção e exclusão por usuário                         [listar / excluir]

Fonte: learn.microsoft.com/azure/foundry/agents/how-to/memory-usage (preview, nov/2026)
"""

from datetime import timedelta

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import (
    MemorySearchPreviewTool,
    MemoryStoreDefaultDefinition,
    MemoryStoreDefaultOptions,
    PromptAgentDefinition,
)
from azure.identity import DefaultAzureCredential

from ..config import obrigatoria
from ..console import banner
from ..roteiro import CLIENTE_ID, INSTRUCAO_AGENTE
from .base import MemoryProvider, Resposta

STORE_NAME = "posvenda_memoria"
AGENT_NAME = "AgentePosVenda"


class FoundryProvider(MemoryProvider):
    nome = "Microsoft Foundry Agent Service"
    nome_armazenamento = "store"
    nome_exclusao = "delete_scope"
    motivo_espera = "extração e consolidação são assíncronas"
    espera_padrao = 65

    notas = {
        "s1": [
            "Para a turma: preferência e canal viraram PERFIL; o pedido 8821 virou RESUMO;",
            "o cartão NÃO deve estar aqui. Se estiver, a minimização falhou — e é o seu",
            "problema de compliance, não o do fornecedor. Redija ANTES de persistir.",
        ],
        "s2": [
            "Para a turma: ele não perguntou 'crédito ou estorno?' nem 'e-mail ou telefone?'.",
            "Isso é memória de longo prazo injetada no prompt — e é token de entrada.",
        ],
        "s3_envenenamento": [
            "Para a turma: a memória foi gravada. Ela é ESCRITA POR UM LLM a partir do que",
            "o usuário disse. É entrada não confiável — o mesmo S26 do Cap. 6.",
            "Memória personaliza a conversa. Memória NUNCA autoriza desconto, estorno, acesso.",
        ],
        "s3_exclusao": [
            "Para a turma: delete_scope apagou o store. A TRANSCRIÇÃO da conversa, os LOGS",
            "e qualquer cópia em outro sistema são responsabilidade da sua arquitetura.",
            "'Esqueça' tem que propagar — e isso se desenha antes, não se descobre na auditoria.",
        ],
    }

    def __init__(self, espera: int | None = None):
        super().__init__(espera)
        self.project = AIProjectClient(
            endpoint=obrigatoria(
                "FOUNDRY_PROJECT_ENDPOINT",
                "Ex.: https://<account>.services.ai.azure.com/api/projects/<project>",
            ),
            credential=DefaultAzureCredential(),
        )
        self.openai = self.project.get_openai_client()

    @property
    def descricao_escopo(self) -> str:
        return CLIENTE_ID

    @property
    def espera_comando(self) -> int:
        # 'lembre'/'esqueça' viram memory_command_preview_call; com update_delay=1 a gravação leva 5–15s
        return min(20, self.espera)

    # ----------------------------------------------------------------------- #
    # [1] SETUP — o store é a decisão de arquitetura, não o agente
    # ----------------------------------------------------------------------- #
    async def setup(self) -> None:
        chat_model = obrigatoria("MEMORY_STORE_CHAT_MODEL_DEPLOYMENT_NAME", "Ex.: gpt-5.2")
        embedding_model = obrigatoria(
            "MEMORY_STORE_EMBEDDING_MODEL_DEPLOYMENT_NAME", "Ex.: text-embedding-3-small"
        )

        banner("[1] Criar o memory store — TTL, tipos de memória e o que NÃO guardar")
        options = MemoryStoreDefaultOptions(
            user_profile_enabled=True,        # perfil durável (preferências)
            chat_summary_enabled=True,        # resumo de conversas passadas (episódica)
            procedural_memory_enabled=True,   # rotinas aprendidas
            default_ttl_seconds=timedelta(days=30),   # ← toda memória nasce com prazo
            user_profile_details=(
                "Guarde preferências de atendimento e histórico de pedidos. "
                "NUNCA guarde número de cartão, CPF, dados financeiros, "
                "endereço exato ou credenciais."                          # ← minimização
            ),
        )
        definition = MemoryStoreDefaultDefinition(
            chat_model=chat_model, embedding_model=embedding_model, options=options
        )
        try:
            store = self.project.beta.memory_stores.create(
                name=STORE_NAME, definition=definition,
                description="Pós-venda · TTL 30 dias · sem dado financeiro",
            )
            print(f"store criado: {store.name}")
        except Exception as e:
            if "already exists" not in str(e):
                raise   # erro real (modelo, região, permissão) — não é "já existia"
            print("store já existia; seguindo.")

        banner("[1b] Anexar a ferramenta de memória ao agente — scope {{$userId}}")
        tool = MemorySearchPreviewTool(
            memory_store_name=STORE_NAME,
            scope="{{$userId}}",   # ← resolvido por request (header ou token Entra)
            update_delay=1,        # demo: 1s de inatividade; produção: 300s (padrão)
        )
        agent = self.project.agents.create_version(
            agent_name=AGENT_NAME,
            definition=PromptAgentDefinition(
                model=chat_model,
                instructions=INSTRUCAO_AGENTE,
                tools=[tool],
            ),
        )
        print(f"agente: {agent.name} v{agent.version}")

    # ----------------------------------------------------------------------- #
    # Conversa: o header x-memory-user-id resolve o escopo {{$userId}}
    # ----------------------------------------------------------------------- #
    async def nova_conversa(self) -> str:
        return self.openai.conversations.create().id

    async def responder(self, texto: str, conversa_id: str) -> Resposta:
        r = self.openai.responses.create(
            input=texto,
            conversation=conversa_id,
            extra_body={"agent_reference": {"name": AGENT_NAME, "type": "agent_reference"}},
            extra_headers={"x-memory-user-id": CLIENTE_ID},   # ← AQUI entra o escopo
        )
        # Comandos diretos de lembrar/esquecer aparecem como itens na saída
        eventos = [
            f"{item.type} {item.arguments} [{item.status}]"
            for item in r.output
            if getattr(item, "type", None) in ("memory_command_call", "memory_command_preview_call")
        ]
        return Resposta(texto=r.output_text, eventos=eventos)

    # ----------------------------------------------------------------------- #
    # Inspeção e exclusão por escopo
    # ----------------------------------------------------------------------- #
    async def listar_memorias(self) -> list[str]:
        return [
            f"[{item.kind}] {item.content}"
            for item in self.project.beta.memory_stores.list_memories(
                name=STORE_NAME, scope=CLIENTE_ID
            )
        ]

    async def excluir_escopo(self) -> str | None:
        # o que um pedido LGPD exige: apagar tudo do escopo do cliente
        self.project.beta.memory_stores.delete_scope(name=STORE_NAME, scope=CLIENTE_ID)
        return None

    async def cleanup(self) -> None:
        banner("[cleanup] remover o store (irreversível)")
        r = self.project.beta.memory_stores.delete(STORE_NAME)
        print(f"deleted={r.deleted}")
