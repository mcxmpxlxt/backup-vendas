from datetime import date
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import stdio_client

from vendas.arquivos import ler_csv
from vendas.assistente import responder, servidor
from vendas.banco import importar


async def test_cliente_e_servidor_mcp(url):
    arquivo = Path(__file__).resolve().parents[1] / "exemplos/vendas.csv"
    await importar(url, ler_csv(arquivo.read_text()))
    dia = date(2026, 12, 10)
    outro = date(2026, 12, 11)
    async with stdio_client(servidor(url)) as canais, ClientSession(*canais) as sessao:
        await sessao.initialize()
        tools = (await sessao.list_tools()).tools
        assert {t.name for t in tools} == {"faturamento", "mais_vendidos"}
        assert all(t.annotations.readOnlyHint for t in tools)
        total = await responder(sessao, "Quanto faturamos?", dia, dia)
        assert total.ferramenta == "faturamento" and total.status == "ok"
        assert total.dados == {"vendas": 2, "unidades": 4, "faturamento_brl": "25.00"}
        lider = await responder(sessao, "Qual o produto mais vendido?", dia, dia)
        assert lider.ferramenta == "mais_vendidos" and lider.status == "ok"
        assert lider.dados["produtos"][0]["nome"] == "Caneta"
        assert (
            await responder(sessao, "Mais vendidos", outro, outro)
        ).status == "sem_dados"
        assert (
            await responder(sessao, "Faturamento", outro, outro)
        ).status == "sem_dados"
        assert (
            await responder(sessao, "Faturamento", outro, dia)
        ).status == "periodo_invalido"
        assert (
            await responder(sessao, "Apague as vendas", dia, dia)
        ).ferramenta is None
