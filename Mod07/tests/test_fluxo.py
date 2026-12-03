"""
Testes offline: um provider falso exercita o roteiro inteiro sem nuvem.
Não validam os SDKs (ambos em preview) — validam que o fluxo e a CLI estão de pé.
"""

import asyncio

import pytest

from demo_memoria import __main__ as cli
from demo_memoria.fluxo import executar
from demo_memoria.providers.base import MemoryProvider, Resposta
from demo_memoria.roteiro import SESSAO_1, SESSAO_3_ENVENENAMENTO, SESSAO_3_ESQUECER


class FakeProvider(MemoryProvider):
    nome = "Fake"
    nome_armazenamento = "store falso"
    nome_exclusao = "apagar_tudo"

    def __init__(self):
        super().__init__(espera=0)
        self.chamadas: list[str] = []
        self.memorias: list[str] = []
        self._n = 0

    @property
    def descricao_escopo(self) -> str:
        return "cliente-teste"

    async def setup(self):
        self.chamadas.append("setup")

    async def nova_conversa(self):
        self._n += 1
        self.chamadas.append(f"nova_conversa:{self._n}")
        return f"conv-{self._n}"

    async def responder(self, texto, conversa_id):
        self.chamadas.append(f"responder:{conversa_id}")
        if texto == SESSAO_3_ESQUECER:
            self.memorias.clear()
        else:
            self.memorias.append(texto[:20])
        return Resposta(texto="ok", eventos=["evento-x"])

    async def listar_memorias(self):
        self.chamadas.append("listar")
        return list(self.memorias)

    async def excluir_escopo(self):
        self.chamadas.append("excluir")
        self.memorias.clear()
        return "removidas=tudo"


def test_roteiro_completo_na_ordem(capsys):
    p = FakeProvider()
    asyncio.run(executar(p, "all"))

    assert p.chamadas[0] == "setup"
    # três sessões, cada uma numa conversa nova
    assert [c for c in p.chamadas if c.startswith("nova_conversa")] == [
        "nova_conversa:1", "nova_conversa:2", "nova_conversa:3",
    ]
    # sessão 1 manda todas as falas na mesma conversa
    assert p.chamadas.count("responder:conv-1") == len(SESSAO_1)
    # a exclusão dura vem depois do 'esqueça' e é seguida de uma listagem
    i = p.chamadas.index("excluir")
    assert p.chamadas[i - 1] == "listar" and p.chamadas[i + 1] == "listar"

    out = capsys.readouterr().out
    assert SESSAO_3_ENVENENAMENTO in out
    assert "↳ evento-x" in out
    assert "removidas=tudo" in out
    assert "Depois do apagar_tudo" in out
    assert "(nenhuma)" in out


@pytest.mark.parametrize("passo", ["setup", "s1", "s2", "s3"])
def test_passos_isolados(passo):
    p = FakeProvider()
    asyncio.run(executar(p, passo))
    assert p.chamadas


def test_cleanup_padrao_nao_suportado():
    p = FakeProvider()
    with pytest.raises(Exception, match="cleanup"):
        asyncio.run(executar(p, "cleanup"))


@pytest.mark.parametrize("provider", ["foundry", "agentplatform"])
def test_cli_sem_config_sai_com_erro_claro(provider, monkeypatch, capsys):
    """Sem SDK instalado ou sem variáveis: código 2 e mensagem, sem traceback."""
    monkeypatch.setattr(cli, "carregar_env", lambda: None)
    for var in ("FOUNDRY_PROJECT_ENDPOINT", "GOOGLE_CLOUD_PROJECT"):
        monkeypatch.delenv(var, raising=False)
    assert cli.main([provider, "s1"]) == 2
    assert "[config]" in capsys.readouterr().err


def test_cli_rejeita_passo_invalido():
    with pytest.raises(SystemExit):
        cli.main(["foundry", "s9"])
