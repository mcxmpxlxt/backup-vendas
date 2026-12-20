"""Servidor local via stdio. Só expõe leituras predefinidas."""

from datetime import date

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from .banco import banco, relatorio
from .modelos import Produto

mcp = FastMCP("Relatórios de vendas")
leitura = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


class Totais(BaseModel):
    vendas: int
    unidades: int
    faturamento_brl: str


class Lideres(BaseModel):
    quantidade_maxima: int
    produtos: list[Produto]


@mcp.tool(annotations=leitura)
async def faturamento(inicio: date, fim: date) -> Totais:
    """Consulta totais em reais entre duas datas inclusivas (AAAA-MM-DD)."""
    with banco() as url:
        r = await relatorio(url, inicio, fim)
    return Totais(
        vendas=r.vendas, unidades=r.unidades, faturamento_brl=f"{r.faturamento:.2f}"
    )


@mcp.tool(annotations=leitura)
async def mais_vendidos(inicio: date, fim: date) -> Lideres:
    """Lista todos os produtos empatados em primeiro lugar por unidades no período."""
    with banco() as url:
        r = await relatorio(url, inicio, fim)
    maximo = max((p.unidades for p in r.produtos), default=0)
    return Lideres(
        quantidade_maxima=maximo,
        produtos=[p for p in r.produtos if p.unidades == maximo],
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
