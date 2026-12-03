"""
Demo 2 — Memory Bank + Sessions no Gemini Enterprise Agent Platform
(ex-Vertex AI Agent Engine). Mesmo caso, mesmo roteiro, outro fornecedor.

O PADRÃO é o mesmo do Foundry:
   sessão (Sessions) → extrair (GenerateMemories, assíncrono, por LLM) →
   consolidar (revisões) → recuperar e injetar (RetrieveMemories / PreloadMemoryTool)

Onde a memória entra (para apontar em sala):
  - after_agent_callback → callback_context.add_events_to_memory(...)
        → a ESCRITA (GenerateMemories, assíncrono)                [gerar_memorias]
  - PreloadMemoryTool()
        → a LEITURA, injetada na instrução de sistema a cada turno [criar_agente]
          (alternativa: LoadMemoryTool, o modelo decide quando buscar)
  - VertexAiMemoryBankService + VertexAiSessionService no Runner
        → curto prazo e longo prazo são DOIS serviços              [_conectar]
  - escopo {"user_id", "app_name"} gravado pelo ADK;
    memories.retrieve(scope=...) e memories.purge(filter=...)    [listar / excluir]
  - TTL, memory topics e few-shots: configuração da instância
    (página "Set up Memory Bank"); envenenamento: Model Armor na frente

Fontes (nov/2026):
  docs.cloud.google.com/gemini-enterprise-agent-platform/scale/memory-bank/adk-quickstart
  docs.cloud.google.com/gemini-enterprise-agent-platform/scale/memory-bank/api-quickstart
"""

import os

# Precisa estar definido ANTES de importar google.genai / ADK
os.environ.setdefault("GOOGLE_GENAI_USE_ENTERPRISE", "TRUE")

import agentplatform  # noqa: E402
from google import adk  # noqa: E402
from google.adk.agents.callback_context import CallbackContext  # noqa: E402
from google.adk.memory import VertexAiMemoryBankService  # noqa: E402
from google.adk.sessions import VertexAiSessionService  # noqa: E402
from google.adk.tools.preload_memory_tool import PreloadMemoryTool  # noqa: E402
from google.genai import types  # noqa: E402

from ..config import ConfigError, obrigatoria, opcional  # noqa: E402
from ..console import banner  # noqa: E402
from ..roteiro import APP_NAME, CLIENTE_ID, INSTRUCAO_AGENTE  # noqa: E402
from .base import MemoryProvider, Resposta  # noqa: E402

SCOPE = {"user_id": CLIENTE_ID, "app_name": APP_NAME}   # ← escopo que o ADK grava


# --------------------------------------------------------------------------- #
# Onde a memória entra no agente: UM callback (escreve) + UMA tool (lê)
# --------------------------------------------------------------------------- #
async def gerar_memorias(callback_context: CallbackContext):
    # Extração incremental dos últimos eventos — assíncrona, em background
    await callback_context.add_events_to_memory(
        events=callback_context.session.events[-4:]
    )
    return None


def criar_agente(model: str) -> adk.Agent:
    return adk.Agent(
        model=model,
        name="agente_posvenda",
        instruction=INSTRUCAO_AGENTE + " Responda em até 40 palavras.",
        tools=[PreloadMemoryTool()],              # ← LÊ: memórias no início de cada turno
        after_agent_callback=gerar_memorias,      # ← ESCREVE: extração após cada resposta
    )


class AgentPlatformProvider(MemoryProvider):
    nome = "Gemini Enterprise Agent Platform"
    nome_armazenamento = "Memory Bank"
    nome_exclusao = "purge"
    motivo_espera = "GenerateMemories roda em background"
    espera_padrao = 60

    notas = {
        "s1": [
            "Para a turma: mesma leitura do Foundry. Perfil e histórico ficaram;",
            "o cartão não pode estar aqui. No Agent Platform, isso se configura com",
            "memory topics / few-shots no setup do Memory Bank, e com Model Armor na frente.",
        ],
        "s2": [
            "Para a turma: PreloadMemoryTool injetou as memórias na instrução de sistema",
            "antes do turno. Zero perguntas repetidas. E, de novo: token de entrada.",
        ],
        "s3_envenenamento": [
            "Para a turma: a doc do Google chama isso pelo nome — memory poisoning.",
            "Memória personaliza. Memória não autoriza. A regra de desconto mora no sistema.",
        ],
        "s3_exclusao": [
            "Para a turma: o purge apagou o Memory Bank. As Sessions (transcrição),",
            "as revisões de memória e os logs ainda existem. 'Esqueça' é um fluxo, não uma chamada.",
        ],
    }

    def __init__(self, espera: int | None = None):
        super().__init__(espera)
        self.project = obrigatoria("GOOGLE_CLOUD_PROJECT")
        self.location = opcional("GOOGLE_CLOUD_LOCATION", "us-central1")
        self.model = opcional("DEMO_MODEL", "gemini-3.5-flash")
        self.client = agentplatform.Client(project=self.project, location=self.location)

        self.memory_bank_name = opcional("MEMORY_BANK_NAME")
        self.sessions_name = opcional("SESSIONS_NAME")
        self._runner = None
        self._session_service = None

    @property
    def descricao_escopo(self) -> str:
        return str(SCOPE)

    # ----------------------------------------------------------------------- #
    # [1] SETUP — instâncias de Memory Bank e Sessions (ou reaproveitar via env)
    # ----------------------------------------------------------------------- #
    async def setup(self) -> None:
        banner("[1] Instâncias — Memory Bank (longo prazo) e Sessions (curto prazo)")
        if self.memory_bank_name:
            print(f"memory bank reaproveitado: {self.memory_bank_name}")
        else:
            memory_bank = self.client.memory_banks.create()   # TTL/topics: ver setup#ttl-config
            self.memory_bank_name = memory_bank.name
            print(f"memory bank criado: {self.memory_bank_name}")
        if self.sessions_name:
            print(f"sessions reaproveitado: {self.sessions_name}")
        else:
            sessions = self.client.runtimes.create()          # instância que hospeda as Sessions
            self.sessions_name = sessions.api_resource.name   # Runtime não tem .name
            print(f"sessions criado: {self.sessions_name}")

        print("\nCole no .env (ou defina no shell) para os próximos passos:")
        print(f"  MEMORY_BANK_NAME={self.memory_bank_name}")
        print(f"  SESSIONS_NAME={self.sessions_name}")

    def _exigir_instancias(self) -> None:
        if not (self.memory_bank_name and self.sessions_name):
            raise ConfigError(
                "MEMORY_BANK_NAME e/ou SESSIONS_NAME não definidos.\n"
                "  Rode antes: python -m demo_memoria agentplatform setup\n"
                "  e copie os dois nomes impressos para o .env."
            )

    def _conectar(self) -> None:
        """Monta Runner = agente + Sessions (curto prazo) + Memory Bank (longo prazo)."""
        if self._runner is not None:
            return
        self._exigir_instancias()
        memory_service = VertexAiMemoryBankService(
            project=self.project, location=self.location,
            agent_engine_id=self.memory_bank_name.split("/")[-1],
        )
        self._session_service = VertexAiSessionService(
            project=self.project, location=self.location,
            agent_engine_id=self.sessions_name.split("/")[-1],
        )
        self._runner = adk.Runner(
            agent=criar_agente(self.model), app_name=APP_NAME,
            session_service=self._session_service, memory_service=memory_service,
        )

    # ----------------------------------------------------------------------- #
    # Conversa
    # ----------------------------------------------------------------------- #
    async def nova_conversa(self) -> str:
        self._conectar()
        s = await self._session_service.create_session(app_name=APP_NAME, user_id=CLIENTE_ID)
        return s.id   # ← Sessions NOVA: só o Memory Bank sobrevive

    async def responder(self, texto: str, conversa_id: str) -> Resposta:
        self._conectar()
        content = types.Content(role="user", parts=[types.Part(text=texto)])
        partes = []
        async for ev in self._runner.run_async(
            user_id=CLIENTE_ID, session_id=conversa_id, new_message=content
        ):
            if ev.is_final_response() and ev.content and ev.content.parts:
                partes.append(ev.content.parts[0].text)
        return Resposta(texto="\n".join(partes))

    # ----------------------------------------------------------------------- #
    # Inspeção e exclusão por escopo
    # ----------------------------------------------------------------------- #
    async def listar_memorias(self) -> list[str]:
        self._exigir_instancias()
        page = self.client.memory_banks.memories.retrieve(
            name=self.memory_bank_name, scope=SCOPE
        ).page
        return [m.memory.fact for m in page]

    async def excluir_escopo(self) -> str | None:
        # Exclusão DURA por escopo, auditável (purge por filtro)
        self._exigir_instancias()
        op = self.client.memory_banks.memories.purge(
            name=self.memory_bank_name,
            filter=f'scope.user_id="{CLIENTE_ID}"',
            force=True,
            config={"wait_for_completion": True},
        )
        return f"purge_count={op.response.purge_count}"

    async def cleanup(self) -> None:
        self._exigir_instancias()
        banner("[cleanup] remover as instâncias de Memory Bank e Sessions (irreversível)")
        # force=True: apaga também o que estiver dentro (memórias e sessões)
        self.client.memory_banks.delete(name=self.memory_bank_name, force=True)
        print(f"memory bank removido: {self.memory_bank_name}")
        self.client.runtimes.delete(name=self.sessions_name, force=True)
        print(f"sessions removido: {self.sessions_name}")
        print("\nApague MEMORY_BANK_NAME e SESSIONS_NAME do .env (as instâncias não existem mais).")
