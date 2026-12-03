"""
Testes offline do front de navegador: servidor de verdade (porta efêmera) e
providers falsos. Validam as rotas, as travas de origem e o laço único — não
os SDKs, que só são exercitados contra os ambientes.
"""

import asyncio
import json
import threading
import urllib.error
import urllib.request

import pytest

from demo_memoria import __main__ as cli
from demo_memoria import web
from demo_memoria.config import ConfigError
from demo_memoria.providers.base import MemoryProvider, Resposta
from demo_memoria.roteiro import SESSAO_1


class FakeProvider(MemoryProvider):
    nome = "Fake"
    nome_armazenamento = "store falso"
    nome_exclusao = "apagar_tudo"

    def __init__(self):
        super().__init__(espera=0)
        self.memorias: list[str] = []
        self.lacos: list[int] = []     # em qual laço de eventos cada chamada rodou
        self.falhar_com: Exception | None = None
        self._n = 0

    def _registrar(self):
        self.lacos.append(id(asyncio.get_running_loop()))
        if self.falhar_com is not None:
            raise self.falhar_com

    @property
    def descricao_escopo(self) -> str:
        return "cliente-teste"

    async def setup(self):
        pass

    async def nova_conversa(self):
        self._registrar()
        self._n += 1
        return f"conv-{self._n}"

    async def responder(self, texto, conversa_id):
        self._registrar()
        self.memorias.append(f"[user_profile] {texto[:20]}")
        return Resposta(texto=f"eco em {conversa_id}: {texto}", eventos=["evento-x"])

    async def listar_memorias(self):
        self._registrar()
        return list(self.memorias)

    async def excluir_escopo(self):
        self._registrar()
        self.memorias.clear()
        return "removidas=tudo"


class FakeSemMemoria:
    criados = 0

    def __init__(self):
        type(self).criados += 1

    async def nova_conversa(self):
        return "sem-1"

    async def responder(self, texto, conversa_id):
        return Resposta(texto=f"sem memória: {texto}")


@pytest.fixture
def servidor():
    FakeSemMemoria.criados = 0
    com = FakeProvider()
    httpd, demo = web.criar_servidor(com, FakeSemMemoria, porta=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", com
    httpd.shutdown()
    httpd.server_close()
    demo.fechar()
    thread.join(timeout=5)


def chamar(base, caminho, corpo=None, cabecalhos=None, bruto=None):
    """→ (status, corpo). Corpo JSON vira dict; a página vira str."""
    dados = bruto
    cab = dict(cabecalhos or {})
    if corpo is not None:
        dados = json.dumps(corpo).encode("utf-8")
        cab.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(base + caminho, data=dados, headers=cab)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            status, texto, tipo = r.status, r.read().decode("utf-8"), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        status, texto, tipo = e.code, e.read().decode("utf-8"), e.headers.get("Content-Type", "")
    return status, (json.loads(texto) if tipo.startswith("application/json") else texto)


def test_pagina_e_info(servidor):
    base, _ = servidor
    status, pagina = chamar(base, "/")
    assert status == 200 and "<title>Demo de memória</title>" in pagina

    status, info = chamar(base, "/api/info")
    assert status == 200
    assert info["fornecedor"] == "Fake" and info["escopo"] == "cliente-teste"
    assert info["armazenamento"] == "store falso" and info["exclusao"] == "apagar_tudo"
    assert info["sem_memoria"] is True
    assert info["falas"][0]["texto"] == SESSAO_1[0]


def test_roteiro_pela_pagina(servidor):
    base, _ = servidor
    assert chamar(base, "/api/memorias") == (200, {"memorias": []})

    status, r = chamar(base, "/api/conversa", {"modo": "com"})
    assert status == 200 and r == {"conversa": "conv-1"}

    status, r = chamar(base, "/api/mensagem", {"modo": "com", "conversa": "conv-1", "texto": " oi "})
    assert status == 200
    assert r == {"texto": "eco em conv-1: oi", "eventos": ["evento-x"]}
    assert chamar(base, "/api/memorias")[1] == {"memorias": ["[user_profile] oi"]}

    # conversa NOVA: outro id; a memória continua lá
    assert chamar(base, "/api/conversa", {"modo": "com"})[1] == {"conversa": "conv-2"}
    assert len(chamar(base, "/api/memorias")[1]["memorias"]) == 1

    status, r = chamar(base, "/api/excluir", {})
    assert status == 200 and r == {"resumo": "removidas=tudo", "memorias": []}


def test_modo_sem_memoria_nao_toca_no_store(servidor):
    base, com = servidor
    assert FakeSemMemoria.criados == 0          # só nasce quando alguém usa
    assert chamar(base, "/api/conversa", {"modo": "sem"})[1] == {"conversa": "sem-1"}
    status, r = chamar(base, "/api/mensagem", {"modo": "sem", "conversa": "sem-1", "texto": "oi"})
    assert status == 200 and r == {"texto": "sem memória: oi", "eventos": []}
    chamar(base, "/api/mensagem", {"modo": "sem", "conversa": "sem-1", "texto": "de novo"})
    assert FakeSemMemoria.criados == 1          # e é criado uma vez só
    assert com.memorias == []


def test_um_laco_so_para_todas_as_requisicoes(servidor):
    """O provider do ADK guarda runner e serviços: tudo precisa rodar no MESMO laço."""
    base, com = servidor
    conversa = chamar(base, "/api/conversa", {"modo": "com"})[1]["conversa"]
    for _ in range(3):
        chamar(base, "/api/mensagem", {"modo": "com", "conversa": conversa, "texto": "oi"})
        chamar(base, "/api/memorias")
    chamar(base, "/api/excluir", {})
    assert len(com.lacos) >= 8
    assert len(set(com.lacos)) == 1


@pytest.mark.parametrize("corpo, trecho", [
    ({"modo": "com", "conversa": "c", "texto": "   "}, "texto"),
    ({"modo": "com", "texto": "oi"}, "conversa"),
    ({"modo": "outro", "conversa": "c", "texto": "oi"}, "modo desconhecido"),
    ({"modo": "com", "conversa": "c", "texto": "x" * (web.LIMITE_TEXTO + 1)}, "longa demais"),
])
def test_pedido_invalido_vira_400(servidor, corpo, trecho):
    base, _ = servidor
    status, r = chamar(base, "/api/mensagem", corpo)
    assert status == 400 and trecho in r["erro"]


def test_erros_do_provider_chegam_legiveis(servidor, capsys):
    base, com = servidor
    com.falhar_com = ConfigError("MEMORY_BANK_NAME não definido.")
    status, r = chamar(base, "/api/memorias")
    assert status == 400 and r == {"erro": "MEMORY_BANK_NAME não definido."}

    com.falhar_com = RuntimeError("Memory Tool is not supported in this region.\ndetalhe longo")
    status, r = chamar(base, "/api/memorias")
    assert status == 500
    assert r["erro"] == "RuntimeError: Memory Tool is not supported in this region."
    assert "setup" in r["dica"]
    assert "detalhe longo" in capsys.readouterr().err   # o erro completo fica no terminal


def test_so_atende_a_propria_pagina(servidor):
    base, com = servidor
    # outro Host (DNS rebinding) e outra origem (página de terceiros) são recusados
    assert chamar(base, "/api/memorias", cabecalhos={"Host": "exemplo.invalid"})[0] == 403
    assert chamar(base, "/api/excluir", {}, cabecalhos={"Origin": "http://exemplo.invalid"})[0] == 403
    # formulário comum (sem JSON) não dispara nada
    status, _ = chamar(base, "/api/excluir", bruto=b"x=1",
                       cabecalhos={"Content-Type": "application/x-www-form-urlencoded"})
    assert status == 415
    assert chamar(base, "/api/excluir", bruto=b"[1]",
                  cabecalhos={"Content-Type": "application/json"})[0] == 400
    assert chamar(base, "/api/nada")[0] == 404
    assert com.lacos == []                       # nenhuma dessas chegou ao provider
    # a própria página, pelo nome localhost, passa
    porta = base.rsplit(":", 1)[1]
    assert chamar(base, "/api/memorias", cabecalhos={"Host": f"localhost:{porta}"})[0] == 200


def test_porta_ocupada_da_erro_claro(servidor):
    base, _ = servidor
    porta = int(base.rsplit(":", 1)[1])
    with pytest.raises(ConfigError, match="--porta"):
        web.criar_servidor(FakeProvider(), None, porta=porta)


@pytest.mark.parametrize("provider", ["foundry", "agentplatform"])
def test_cli_web_sem_config_sai_com_erro_claro(provider, monkeypatch, capsys):
    monkeypatch.setattr(cli, "carregar_env", lambda: None)
    for var in ("FOUNDRY_PROJECT_ENDPOINT", "GOOGLE_CLOUD_PROJECT"):
        monkeypatch.delenv(var, raising=False)
    assert cli.main([provider, "web", "--sem-abrir"]) == 2
    assert "[config]" in capsys.readouterr().err
