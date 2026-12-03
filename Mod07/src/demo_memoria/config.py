"""Carrega o .env (se existir) e lê variáveis de ambiente com mensagens claras."""

import os
from pathlib import Path


class ConfigError(RuntimeError):
    """Configuração ausente ou inválida — mostrada ao usuário sem traceback."""


def carregar_env() -> None:
    """Lê o .env da raiz do projeto (ou do diretório atual). Variáveis já
    definidas no shell têm precedência."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # python-dotenv é opcional: dá para usar só o shell
        return
    raiz = Path(__file__).resolve().parents[2]
    for candidato in (Path.cwd() / ".env", raiz / ".env"):
        if candidato.is_file():
            load_dotenv(candidato, override=False)
            return


def obrigatoria(nome: str, dica: str = "") -> str:
    valor = os.getenv(nome, "").strip()
    if not valor:
        msg = f"Variável de ambiente {nome} não definida."
        if dica:
            msg += f"\n  {dica}"
        msg += "\n  Defina no .env (veja .env.example) ou no shell."
        raise ConfigError(msg)
    return valor


def opcional(nome: str, padrao: str | None = None) -> str | None:
    valor = os.getenv(nome, "").strip()
    return valor or padrao
