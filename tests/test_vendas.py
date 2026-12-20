import asyncio
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from main import executar
from vendas.api import app
from vendas.arquivos import ler_csv
from vendas.banco import importar, relatorio

DIA = date(2026, 12, 10)
CSV = (Path(__file__).resolve().parents[1] / "exemplos/vendas.csv").read_text()
ITENS = [{"produto": "Caderno", "quantidade": 1, "preco": "10.00"}]
VENDA = {"id": "A1", "data": DIA.isoformat(), "itens": ITENS}


def test_regressao_csv_e_email(url, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("config.txt").write_text("pasta_origem=dados_vendas\n")
    Path("dados_vendas").mkdir()
    Path("dados_vendas/vendas_hoje.csv").write_text(
        "Produto,Quantidade,Valor\nCaderno,1,10\nCaneta,3,5\n"
    )
    Path("historico_mensal.json").write_text("original")
    monkeypatch.setenv("SMTP_USUARIO", "teste@example.org")
    monkeypatch.setenv("SMTP_SENHA", "ficticia")
    with patch("vendas.arquivos.smtplib.SMTP_SSL") as smtp:
        executar(None, DIA, False)
        smtp.assert_not_called()
        mensagem = executar(None, DIA, True)
        smtp.return_value.__enter__.return_value.send_message.assert_called_once()
    assert "R$ 25.00" in mensagem
    assert Path("historico_mensal.json").read_text() == "original"
    assert len(list(Path("backups_salvos").glob("*/vendas_hoje.csv"))) == 2
    assert json.loads(Path("relatorio_mensal.json").read_text()) == {
        "mes": "2026-12",
        "faturamento_acumulado": "25.00",
        "itens_acumulados": 4,
    }


async def test_reenvio_csv_api(url):
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c,
    ):
        for esperado in [
            {"inseridas": 2, "repetidas": 0},
            {"inseridas": 0, "repetidas": 2},
        ]:
            r = await c.post(
                "/vendas/csv", content=CSV, headers={"Content-Type": "text/csv"}
            )
            assert r.json() == esperado
        assert (await c.post("/vendas", json=[VENDA])).json()["repetidas"] == 1
        d = (await c.get("/relatorios?inicio=2026-12-01&fim=2026-12-31")).json()
        assert (d["vendas"], d["unidades"], d["faturamento"]) == (2, 4, "25.00")
        assert d["produtos"][0]["nome"] == "Caneta"
        assert (
            await c.get("/relatorios?inicio=2026-12-10&fim=2026-12-09")
        ).status_code == 422
        assert (await c.get("/relatorios?inicio=2026-11-01&fim=2026-11-30")).json()[
            "vendas"
        ] == 0


async def test_conflito_desfaz_o_lote(url):
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c,
    ):
        assert (await c.post("/vendas", json=[VENDA])).status_code == 200
        nova = VENDA | {"id": "A0"}
        alterada = VENDA | {"data": "2026-12-11"}
        assert (await c.post("/vendas", json=[nova, alterada])).status_code == 409
        assert (await c.post("/vendas", json=[nova])).json()["inseridas"] == 1
        d = (await c.get("/relatorios?inicio=2026-12-10&fim=2026-12-10")).json()
        assert (d["vendas"], d["faturamento"]) == (2, "20.00")


@pytest.mark.parametrize(
    "mudanca",
    [
        {"quantidade": 0},
        {"quantidade": -1},
        {"quantidade": True},
        {"quantidade": 1.5},
        {"preco": "-0.01"},
        {"preco": "0.001"},
        {"produto": " "},
        {"preco": None},
    ],
)
async def test_entrada_invalida(url, mudanca):
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c,
    ):
        venda = VENDA | {"itens": [ITENS[0] | mudanca]}
        assert (await c.post("/vendas", json=[venda])).status_code == 422


@pytest.mark.parametrize(
    "texto",
    [
        "",
        "Produto,Quantidade,Valor\na,1,2",
        CSV.replace(",3,5.00", ",3"),
        CSV.replace("A2,2026-12-10", "A1,2026-12-11"),
        CSV.replace("5.00", "-1"),
    ],
)
def test_csv_invalido(texto):
    with pytest.raises(ValueError):
        ler_csv(texto)


async def test_simultaneo_multiplos_itens(url):
    vendas = ler_csv(CSV.replace("A2", "A1"))
    resultados = await asyncio.gather(importar(url, vendas), importar(url, vendas))
    assert sum(r.inseridas for r in resultados) == 1
    vendas[0].itens.reverse()
    assert (await importar(url, vendas)).repetidas == 1
    dia = await relatorio(url, DIA, DIA)
    assert (dia.vendas, dia.unidades, dia.faturamento) == (1, 4, Decimal("25.00"))


async def test_limite_de_mes_e_precisao(url):
    vendas = ler_csv(
        "IdVenda,Data,Produto,Quantidade,Valor\n1,2026-12-31,Café,3,0.10\n2,2027-01-01,Café,1,0.20"
    )
    await importar(url, vendas)
    dia = await relatorio(url, date(2026, 12, 1), date(2026, 12, 31))
    geral = await relatorio(url, date(2026, 12, 31), date(2027, 1, 1))
    assert (dia.faturamento, geral.faturamento) == (Decimal("0.30"), Decimal("0.50"))


async def test_sem_gravacao_parcial(url):
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c,
    ):
        invalida = {"itens": [{"produto": "Caneta", "quantidade": 1}]}
        for falha in [
            invalida,
            {"id": ""},
            {"data": "2026-02-30"},
            {"itens": []},
            {"id": "a\x00b"},
        ]:
            assert (
                await c.post("/vendas", json=[VENDA, VENDA | falha])
            ).status_code == 422
        assert (
            await c.post(
                "/vendas/csv",
                content=CSV.replace("5.00", "-1"),
                headers={"Content-Type": "text/csv"},
            )
        ).status_code == 422
        assert (await c.get("/relatorios?inicio=2026-12-01&fim=2026-12-31")).json()[
            "vendas"
        ] == 0
