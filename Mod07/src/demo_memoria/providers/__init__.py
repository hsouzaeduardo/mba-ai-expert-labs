"""Registro dos fornecedores. O SDK de cada um só é importado quando ele é escolhido."""

import importlib

from ..config import ConfigError
from .base import MemoryProvider, Resposta

# nome na CLI → (módulo, classe, extra do pip)
PROVIDERS = {
    "foundry": ("demo_memoria.providers.foundry", "FoundryProvider", "foundry"),
    "agentplatform": ("demo_memoria.providers.agentplatform", "AgentPlatformProvider", "agentplatform"),
}


def carregar(nome: str) -> type[MemoryProvider]:
    modulo, classe, extra = PROVIDERS[nome]
    try:
        mod = importlib.import_module(modulo)
    except ModuleNotFoundError as e:
        if e.name and e.name.startswith("demo_memoria"):
            raise
        raise ConfigError(
            f"SDK do provider '{nome}' não instalado (falta o módulo {e.name!r}).\n"
            f'  Rode: pip install -e ".[{extra}]"'
        ) from e
    return getattr(mod, classe)


__all__ = ["PROVIDERS", "MemoryProvider", "Resposta", "carregar"]
