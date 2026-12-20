"""Protótipo determinístico de seleção de ferramentas. Sem LLM ou chave de API."""

import argparse
import asyncio
import sys
from datetime import date
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import BaseModel

from .banco import banco


class Resposta(BaseModel):
    ferramenta: str | None
    status: str
    dados: dict[str, Any] | None = None


def escolher(pergunta: str) -> str | None:
    # Vocabulário restrito: não fingir que entendemos filtros ou ações não suportados.
    texto = " ".join(pergunta.lower().rstrip(" ?!").split())
    if texto in {
        "faturamento",
        "qual o faturamento",
        "quanto vendemos",
        "quanto faturamos",
    }:
        return "faturamento"
    if texto in {
        "mais vendidos",
        "qual o produto mais vendido",
        "quais os produtos mais vendidos",
    }:
        return "mais_vendidos"
    return None


def servidor(url: str) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "vendas.servidor_mcp"],
        env={"DATABASE_URL": url, "PYTHONUTF8": "1"},
    )


async def responder(
    sessao: ClientSession, pergunta: str, inicio: date, fim: date
) -> Resposta:
    nome = escolher(pergunta)
    if not nome:
        return Resposta(ferramenta=None, status="pergunta_nao_suportada")
    if inicio > fim:
        return Resposta(ferramenta=None, status="periodo_invalido")
    resultado = await sessao.call_tool(
        nome, {"inicio": inicio.isoformat(), "fim": fim.isoformat()}
    )
    dados = resultado.structuredContent
    if resultado.isError or dados is None:
        return Resposta(ferramenta=nome, status="erro_na_consulta")
    chave = "vendas" if nome == "faturamento" else "produtos"
    return Resposta(
        ferramenta=nome, status="ok" if dados[chave] else "sem_dados", dados=dados
    )


async def executar(pergunta: str, inicio: date, fim: date) -> None:
    with banco() as url:
        async with (
            stdio_client(servidor(url)) as canais,
            ClientSession(*canais) as sessao,
        ):
            await sessao.initialize()
            resposta = await responder(sessao, pergunta, inicio, fim)
            print(resposta.model_dump_json(indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Consultar vendas por MCP")
    parser.add_argument("pergunta")
    parser.add_argument("inicio", type=date.fromisoformat)
    parser.add_argument("fim", type=date.fromisoformat)
    args = parser.parse_args()
    asyncio.run(executar(args.pergunta, args.inicio, args.fim))
