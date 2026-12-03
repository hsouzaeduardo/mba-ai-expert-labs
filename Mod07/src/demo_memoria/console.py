"""Saída de terminal da demo: banners, pausas, esperas e listas de memória."""

import asyncio
import sys


def banner(txt: str) -> None:
    print("\n" + "=" * 78 + f"\n{txt}\n" + "=" * 78)


def pause(msg: str = "→ Enter para continuar") -> None:
    """Só pausa em terminal interativo (não trava em CI ou com saída redirecionada)."""
    if sys.stdin is not None and sys.stdin.isatty():
        try:
            input(msg)
        except EOFError:   # stdin fechado (ex.: Git Bash/mintty): segue sem pausar
            print()


async def aguardar(segundos: int, motivo: str) -> None:
    if segundos <= 0:
        return
    print(f"\n⏳ aguardando {segundos}s — {motivo}...")
    await asyncio.sleep(segundos)


def fala_cliente(texto: str) -> None:
    print(f"\nCLIENTE : {texto}")


def fala_agente(texto: str) -> None:
    print(f"AGENTE  : {texto}")


def lista_memorias(titulo: str, escopo: str, memorias: list[str]) -> None:
    print(f"\n--- {titulo} (scope={escopo}) ---")
    if not memorias:
        print("  (nenhuma)")
    for m in memorias:
        print(f"  • {m}")


def notas(linhas: list[str]) -> None:
    """As falas para a turma ('>>> Para a turma: ...')."""
    if not linhas:
        return
    print()
    for linha in linhas:
        print(f">>> {linha}")
