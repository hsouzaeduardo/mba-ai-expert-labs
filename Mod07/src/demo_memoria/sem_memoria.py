"""
O mesmo agente de pós-venda, SEM memória de longo prazo — o contraste da demo.

Dentro de UMA conversa ele acompanha o assunto: o histórico da conversa vai
junto a cada turno (memória de curto prazo). O que ele não tem é o que
sobrevive a uma conversa NOVA.

Compare com providers/foundry.py e providers/agentplatform.py — o que falta
aqui é exatamente o código de memória:

  Foundry → o mesmo PromptAgentDefinition, sem tools=[MemorySearchPreviewTool]
            e sem o header x-memory-user-id
  ADK     → o mesmo adk.Agent, sem PreloadMemoryTool e sem after_agent_callback;
            a sessão fica só na memória do processo

Usado pelo front de navegador (web.py), no modo "Sem memória".
"""

import os

from .config import ConfigError, obrigatoria, opcional
from .providers.base import Resposta
from .roteiro import APP_NAME, CLIENTE_ID, INSTRUCAO_AGENTE

AGENT_NAME_SEM_MEMORIA = "AgentePosVendaSemMemoria"


class FoundrySemMemoria:
    """Agente do Foundry Agent Service sem a ferramenta de memória."""

    def __init__(self) -> None:
        from azure.ai.projects import AIProjectClient
        from azure.ai.projects.models import PromptAgentDefinition
        from azure.identity import DefaultAzureCredential

        self.project = AIProjectClient(
            endpoint=obrigatoria("FOUNDRY_PROJECT_ENDPOINT"),
            credential=DefaultAzureCredential(),
        )
        self.openai = self.project.get_openai_client()
        # Mesmo modelo, mesma instrução — e NENHUMA ferramenta.
        self.project.agents.create_version(
            agent_name=AGENT_NAME_SEM_MEMORIA,
            definition=PromptAgentDefinition(
                model=obrigatoria("MEMORY_STORE_CHAT_MODEL_DEPLOYMENT_NAME"),
                instructions=INSTRUCAO_AGENTE,
            ),
        )

    async def nova_conversa(self) -> str:
        return self.openai.conversations.create().id

    async def responder(self, texto: str, conversa_id: str) -> Resposta:
        r = self.openai.responses.create(
            input=texto,
            conversation=conversa_id,   # o histórico DESTA conversa — e só
            extra_body={
                "agent_reference": {"name": AGENT_NAME_SEM_MEMORIA, "type": "agent_reference"}
            },
        )
        return Resposta(texto=r.output_text)


class AdkSemMemoria:
    """Agente do ADK sem Memory Bank: nem a tool que lê, nem o callback que escreve."""

    def __init__(self) -> None:
        # Precisa estar definido ANTES de importar google.genai / ADK
        os.environ.setdefault("GOOGLE_GENAI_USE_ENTERPRISE", "TRUE")

        from google import adk
        from google.adk.sessions import InMemorySessionService
        from google.genai import types

        obrigatoria("GOOGLE_CLOUD_PROJECT")   # o cliente do Gemini lê projeto e região do ambiente
        self._types = types
        self._sessoes = InMemorySessionService()   # some quando o processo termina
        agente = adk.Agent(
            model=opcional("DEMO_MODEL", "gemini-3.5-flash"),
            name="agente_posvenda_sem_memoria",
            instruction=INSTRUCAO_AGENTE + " Responda em até 40 palavras.",
        )
        self._runner = adk.Runner(
            agent=agente, app_name=APP_NAME, session_service=self._sessoes
        )

    async def nova_conversa(self) -> str:
        s = await self._sessoes.create_session(app_name=APP_NAME, user_id=CLIENTE_ID)
        return s.id

    async def responder(self, texto: str, conversa_id: str) -> Resposta:
        types = self._types
        content = types.Content(role="user", parts=[types.Part(text=texto)])
        partes = []
        async for ev in self._runner.run_async(
            user_id=CLIENTE_ID, session_id=conversa_id, new_message=content
        ):
            if ev.is_final_response() and ev.content and ev.content.parts:
                partes.append(ev.content.parts[0].text)
        return Resposta(texto="\n".join(partes))


# nome do provider na CLI → (classe sem memória, extra do pip)
_SEM_MEMORIA = {
    "foundry": (FoundrySemMemoria, "foundry"),
    "agentplatform": (AdkSemMemoria, "agentplatform"),
}


def criar(provider: str):
    """Cria o agente sem memória do fornecedor (o SDK só é importado aqui)."""
    classe, extra = _SEM_MEMORIA[provider]
    try:
        return classe()
    except ModuleNotFoundError as e:
        raise ConfigError(
            f"SDK do provider '{provider}' não instalado (falta o módulo {e.name!r}).\n"
            f'  Rode: pip install -e ".[{extra}]"'
        ) from e
