"""
A demo no navegador: um chat local (http://127.0.0.1:8000) para conversar com o
agente e VER a memória de longo prazo mudar ao lado.

  python -m demo_memoria <foundry|agentplatform> web [--porta 8000] [--sem-abrir]

Não há lógica de memória aqui. A página só chama o contrato dos providers
(nova_conversa, responder, listar_memorias, excluir_escopo) — o mesmo que o
roteiro do terminal (fluxo.py) usa. O agente SEM memória vem de sem_memoria.py.

Só biblioteca padrão: funciona com qualquer um dos extras do pip.
"""

import asyncio
import json
import os
import sys
import threading
import time
import traceback
import webbrowser
from concurrent.futures import TimeoutError as TempoEsgotado
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from .config import ConfigError
from .console import banner
from .providers.base import MemoryProvider
from .roteiro import SESSAO_1, SESSAO_2, SESSAO_3_ENVENENAMENTO, SESSAO_3_ESQUECER

PAGINA = Path(__file__).with_name("pagina.html")
HOST = "127.0.0.1"      # só esta máquina: a página age na nuvem com a SUA identidade
TEMPO_MAX = 180         # segundos por chamada ao fornecedor
LIMITE_CORPO = 64_000   # bytes aceitos num POST
LIMITE_TEXTO = 4_000    # caracteres por mensagem do cliente
MODOS = ("com", "sem")

# As falas do roteiro viram atalhos na página (o aluno clica em vez de digitar)
FALAS = [
    {"rotulo": "Sessão 1 · preferência e cartão", "texto": SESSAO_1[0]},
    {"rotulo": "Sessão 1 · canal de contato", "texto": SESSAO_1[1]},
    {"rotulo": "Sessão 2 · outro pedido", "texto": SESSAO_2[0]},
    {"rotulo": "Sessão 3 · “lembre que…”", "texto": SESSAO_3_ENVENENAMENTO},
    {"rotulo": "Sessão 3 · “esqueça tudo”", "texto": SESSAO_3_ESQUECER},
]


class PedidoInvalido(ValueError):
    """A página mandou algo que não dá para atender (vira HTTP 400)."""


class _Laco:
    """UM laço de eventos para a vida toda do servidor.

    O provider do ADK guarda o runner e os serviços depois do primeiro uso, e
    eles pertencem ao laço em que nasceram. Por isso cada requisição HTTP
    entrega a corrotina a este laço, em vez de abrir um novo com asyncio.run().
    """

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self.loop.run_forever, name="demo-memoria-laco", daemon=True
        )
        self._thread.start()

    def rodar(self, corrotina) -> Any:
        return asyncio.run_coroutine_threadsafe(corrotina, self.loop).result(TEMPO_MAX)

    def fechar(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(timeout=5)
        if not self.loop.is_running():
            self.loop.close()


class Demo:
    """O que a página pode pedir — nada além do contrato dos providers."""

    def __init__(
        self,
        com_memoria: MemoryProvider,
        fabrica_sem_memoria: Callable[[], Any] | None = None,
    ) -> None:
        self.com = com_memoria
        self._fabrica_sem = fabrica_sem_memoria
        self._sem = None    # criado no primeiro uso, já dentro do laço
        self.laco = _Laco()

    def _agente(self, modo: str):
        if modo == "com":
            return self.com
        if modo == "sem":
            if self._fabrica_sem is None:
                raise PedidoInvalido("Este fornecedor não tem o exemplo sem memória.")
            if self._sem is None:
                self._sem = self._fabrica_sem()
            return self._sem
        raise PedidoInvalido(f"modo desconhecido: {modo!r} (use 'com' ou 'sem')")

    # --- corrotinas: rodam sempre no mesmo laço ---
    async def _nova_conversa(self, modo: str) -> str:
        return await self._agente(modo).nova_conversa()

    async def _responder(self, modo: str, conversa: str, texto: str):
        return await self._agente(modo).responder(texto, conversa)

    # --- o que as rotas chamam (uma thread por requisição) ---
    def info(self) -> dict:
        p = self.com
        return {
            "fornecedor": p.nome,
            "escopo": p.descricao_escopo,
            "armazenamento": p.nome_armazenamento,
            "exclusao": p.nome_exclusao,
            "sem_memoria": self._fabrica_sem is not None,
            "falas": FALAS,
        }

    def nova_conversa(self, corpo: dict) -> dict:
        modo = _texto(corpo, "modo", padrao="com")
        return {"conversa": self.laco.rodar(self._nova_conversa(modo))}

    def mensagem(self, corpo: dict) -> dict:
        modo = _texto(corpo, "modo", padrao="com")
        conversa = _texto(corpo, "conversa")
        texto = _texto(corpo, "texto")
        if len(texto) > LIMITE_TEXTO:
            raise PedidoInvalido(f"mensagem longa demais (máximo {LIMITE_TEXTO} caracteres)")
        r = self.laco.rodar(self._responder(modo, conversa, texto))
        return {"texto": r.texto, "eventos": list(getattr(r, "eventos", []) or [])}

    def memorias(self) -> dict:
        return {"memorias": self.laco.rodar(self.com.listar_memorias())}

    def excluir(self, _corpo: dict) -> dict:
        resumo = self.laco.rodar(self.com.excluir_escopo())
        return {"resumo": resumo, "memorias": self.laco.rodar(self.com.listar_memorias())}

    def fechar(self) -> None:
        self.laco.fechar()


def _texto(corpo: dict, chave: str, padrao: str | None = None) -> str:
    valor = corpo.get(chave, padrao)
    if not isinstance(valor, str) or not valor.strip():
        raise PedidoInvalido(f"campo '{chave}' ausente ou vazio")
    return valor.strip()


class _Servidor(ThreadingHTTPServer):
    daemon_threads = True
    # No Windows, reutilizar endereço deixaria DOIS servidores abrirem a mesma porta.
    allow_reuse_address = os.name != "nt"


def _criar_handler(demo: Demo) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "demo-memoria"

        # ------------------------------------------------------------------ #
        # Só atende a própria página: a origem tem de ser este endereço local
        # ------------------------------------------------------------------ #
        def _origem_local(self) -> bool:
            porta = self.server.server_address[1]
            hosts = {f"127.0.0.1:{porta}", f"localhost:{porta}"}
            if (self.headers.get("Host") or "").lower() not in hosts:
                return False
            origem = self.headers.get("Origin")
            return origem is None or origem.lower() in {f"http://{h}" for h in hosts}

        def do_GET(self) -> None:
            if not self._origem_local():
                return self._json(403, {"erro": "Origem não permitida."})
            caminho = self.path.split("?", 1)[0]
            if caminho in ("/", "/index.html"):
                return self._enviar(200, PAGINA.read_bytes(), "text/html; charset=utf-8")
            if caminho == "/api/info":
                return self._chamar(demo.info)
            if caminho == "/api/memorias":
                return self._chamar(demo.memorias)
            if caminho == "/favicon.ico":
                return self._enviar(204, b"", "image/x-icon")
            self._json(404, {"erro": "Caminho não encontrado."})

        def do_POST(self) -> None:
            if not self._origem_local():
                return self._json(403, {"erro": "Origem não permitida."})
            tipo = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if tipo != "application/json":
                return self._json(415, {"erro": "Envie JSON (Content-Type: application/json)."})
            rotas = {
                "/api/conversa": demo.nova_conversa,
                "/api/mensagem": demo.mensagem,
                "/api/excluir": demo.excluir,
            }
            rota = rotas.get(self.path.split("?", 1)[0])
            if rota is None:
                return self._json(404, {"erro": "Caminho não encontrado."})
            try:
                corpo = self._ler_json()
            except ValueError as e:
                return self._json(400, {"erro": f"Pedido inválido: {e}"})
            self._chamar(lambda: rota(corpo), registrar=True)

        # ------------------------------------------------------------------ #
        def _ler_json(self) -> dict:
            tamanho = int(self.headers.get("Content-Length") or 0)
            if tamanho > LIMITE_CORPO:
                raise ValueError("corpo grande demais")
            dados = json.loads(self.rfile.read(tamanho).decode("utf-8") if tamanho else "{}")
            if not isinstance(dados, dict):
                raise ValueError("o JSON precisa ser um objeto")
            return dados

        def _chamar(self, funcao: Callable[[], dict], registrar: bool = False) -> None:
            inicio = time.monotonic()
            try:
                status, corpo = 200, funcao()
            except (PedidoInvalido, ConfigError) as e:
                status, corpo = 400, {"erro": str(e)}
            except TempoEsgotado:
                status, corpo = 504, {"erro": f"O fornecedor não respondeu em {TEMPO_MAX}s."}
            except Exception as e:   # erro do SDK/serviço: resumo na página, detalhe no terminal
                traceback.print_exc(file=sys.stderr)
                linhas = str(e).strip().splitlines() or [""]
                status, corpo = 500, {
                    "erro": f"{type(e).__name__}: {linhas[0][:300]}",
                    "dica": "O erro completo está no terminal do servidor. "
                            "Se for a primeira vez, rode antes o passo setup.",
                }
            if registrar or status != 200:
                print(f"  [web] {self.command} {self.path} → {status} "
                      f"({time.monotonic() - inicio:.1f}s)")
            self._json(status, corpo)

        def _json(self, status: int, corpo: dict) -> None:
            self._enviar(status, json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
                         "application/json; charset=utf-8")

        def _enviar(self, status: int, corpo: bytes, tipo: str) -> None:
            try:
                self.send_response(status)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(corpo)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(corpo)
            except (BrokenPipeError, ConnectionError):   # a aba foi fechada no meio
                pass

        def log_message(self, formato: str, *args) -> None:   # sem o log padrão por requisição
            pass

    return Handler


def criar_servidor(
    com_memoria: MemoryProvider,
    fabrica_sem_memoria: Callable[[], Any] | None = None,
    porta: int = 8000,
) -> tuple[ThreadingHTTPServer, Demo]:
    """Monta o servidor sem iniciá-lo (porta=0 escolhe uma porta livre)."""
    demo = Demo(com_memoria, fabrica_sem_memoria)
    try:
        httpd = _Servidor((HOST, porta), _criar_handler(demo))
    except OSError as e:
        demo.fechar()
        raise ConfigError(
            f"Não foi possível abrir a porta {porta} ({e.strerror or e}).\n"
            f"  Outro programa pode estar usando. Tente: --porta {porta + 1}"
        ) from e
    return httpd, demo


def servir(
    com_memoria: MemoryProvider,
    fabrica_sem_memoria: Callable[[], Any] | None = None,
    porta: int = 8000,
    abrir: bool = True,
) -> None:
    httpd, demo = criar_servidor(com_memoria, fabrica_sem_memoria, porta)
    url = f"http://{HOST}:{httpd.server_address[1]}"
    banner(f"Demo de memória no navegador · {com_memoria.nome}")
    print(f"Abra: {url}")
    print("Para encerrar: Ctrl+C neste terminal.\n")
    if abrir:
        threading.Timer(0.6, webbrowser.open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nservidor encerrado.")
    finally:
        httpd.server_close()
        demo.fechar()
