"""
CLI da demo.

  python -m demo_memoria <provider> [passo] [--espera N] [--porta P] [--sem-abrir]

  provider : foundry | agentplatform
  passo    : all (padrão) | setup | s1 | s2 | s3 | web | cleanup
  --espera : segundos de espera pela extração assíncrona (sobrescreve DEMO_WAIT)
  --porta  : porta do passo web (padrão: 8000)

Exemplos:
  python -m demo_memoria foundry setup        # antes da aula
  python -m demo_memoria foundry web          # a demo no navegador (com e sem memória)
  python -m demo_memoria foundry s1           # o roteiro no terminal, passo a passo
  python -m demo_memoria agentplatform s3 --espera 45
"""

import argparse
import asyncio
import sys

from .config import ConfigError, carregar_env
from .fluxo import PASSOS, executar
from .providers import PROVIDERS, carregar


def _forcar_utf8() -> None:
    # No Windows, saída redirecionada usa cp1252 e quebra em "⏳", "→", "•"
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    _forcar_utf8()
    parser = argparse.ArgumentParser(
        prog="demo-memoria",
        description="Módulo 7 · Memória de agentes em dois fornecedores, um caso.",
    )
    parser.add_argument("provider", choices=list(PROVIDERS))
    parser.add_argument("passo", nargs="?", default="all", choices=(*PASSOS, "web"))
    parser.add_argument(
        "--espera", type=int, default=None, metavar="N",
        help="segundos de espera pela extração (padrão: DEMO_WAIT ou o do provider)",
    )
    parser.add_argument(
        "--porta", type=int, default=8000, metavar="P",
        help="passo web: porta do servidor local (padrão: 8000)",
    )
    parser.add_argument(
        "--sem-abrir", action="store_true",
        help="passo web: não abrir o navegador automaticamente",
    )
    args = parser.parse_args(argv)

    carregar_env()
    try:
        provider = carregar(args.provider)(espera=args.espera)
        if args.passo == "web":
            from . import web
            from .sem_memoria import criar as criar_sem_memoria

            web.servir(
                provider,
                lambda: criar_sem_memoria(args.provider),   # só é criado se o aluno usar
                porta=args.porta,
                abrir=not args.sem_abrir,
            )
        else:
            asyncio.run(executar(provider, args.passo))
    except ConfigError as e:
        print(f"\n[config] {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\ninterrompido.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
