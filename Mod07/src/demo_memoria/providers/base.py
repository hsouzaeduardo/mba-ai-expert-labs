"""
O contrato que os dois fornecedores implementam.

O ponto pedagógico está aqui: o PADRÃO é um só.
   conversa/sessão → extrair (assíncrono, por LLM) → consolidar →
   recuperar e injetar no prompt → excluir por escopo
Mudam os nomes. Não muda a decisão.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ..config import ConfigError, opcional


@dataclass
class Resposta:
    texto: str
    eventos: list[str] = field(default_factory=list)   # ex.: memory_command_call


class MemoryProvider(ABC):
    # --- identidade e vocabulário de cada fornecedor (usado nos títulos) ---
    nome: str = ""
    nome_armazenamento: str = "store"      # "store" | "Memory Bank"
    nome_exclusao: str = "exclusão"        # "delete_scope" | "purge"
    motivo_espera: str = "a extração é assíncrona"
    espera_padrao: int = 60                # segundos até a memória aparecer

    # --- falas para a turma, por passo do roteiro ---
    notas: dict[str, list[str]] = {}

    def __init__(self, espera: int | None = None):
        if espera is None:
            bruto = opcional("DEMO_WAIT", str(self.espera_padrao))
            try:
                espera = int(bruto)
            except ValueError:
                raise ConfigError(f"DEMO_WAIT precisa ser um inteiro (recebido: {bruto!r}).")
        self.espera = espera

    @property
    def espera_comando(self) -> int:
        """Espera depois de 'lembre que...' / 'esqueça...' (sessão 3)."""
        return self.espera

    @property
    @abstractmethod
    def descricao_escopo(self) -> str:
        """Como o escopo aparece nas listagens (ex.: 'cliente-4471')."""

    # --- o ciclo de vida da memória ---
    @abstractmethod
    async def setup(self) -> None:
        """[1] Cria o armazenamento de memória com TTL, escopo e minimização."""

    @abstractmethod
    async def nova_conversa(self) -> str:
        """Abre uma conversa/sessão NOVA (sem histórico) e devolve o id."""

    @abstractmethod
    async def responder(self, texto: str, conversa_id: str) -> Resposta:
        """Um turno do cliente → resposta do agente (memória lida e escrita aqui)."""

    @abstractmethod
    async def listar_memorias(self) -> list[str]:
        """Inspeção: o que está gravado no escopo do cliente."""

    @abstractmethod
    async def excluir_escopo(self) -> str | None:
        """Exclusão DURA de tudo no escopo do cliente. Pode devolver um resumo."""

    async def cleanup(self) -> None:
        raise ConfigError(f"O passo 'cleanup' não está implementado para {self.nome}.")
