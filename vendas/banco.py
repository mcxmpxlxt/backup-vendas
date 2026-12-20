"""Uma transação por lote. O ID vem do sistema que originou a venda."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path

from psycopg import AsyncConnection

from .modelos import Produto, Relatorio, Resultado, Venda


class Conflito(ValueError):
    """O ID já existe, mas os dados não são os mesmos."""


@contextmanager
def banco() -> Iterator[str]:
    url = os.getenv("DATABASE_URL")
    if url:
        yield url
    else:
        from pgserver import get_server

        with get_server(Path(__file__).resolve().parents[1] / ".pgdata") as pg:
            yield pg.get_uri()


async def preparar(url: str) -> None:
    ddl = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    async with await AsyncConnection.connect(url) as conn:
        await conn.execute(ddl)


async def _inserir(conn: AsyncConnection, venda: Venda) -> bool:
    # ON CONFLICT também protege contra dois importadores simultâneos.
    nova = await conn.execute(
        "INSERT INTO vendas (id, data) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING RETURNING id",
        (venda.id, venda.data),
    )
    itens = sorted((i.produto, i.quantidade, i.preco) for i in venda.itens)
    if not await nova.fetchone():
        consulta = await conn.execute(
            """SELECT v.data, p.nome, i.quantidade, i.preco
               FROM vendas v JOIN itens_venda i ON i.venda_id = v.id
               JOIN produtos p ON p.id = i.produto_id WHERE v.id = %s""",
            (venda.id,),
        )
        anteriores = sorted(await consulta.fetchall())
        if anteriores != [(venda.data, *item) for item in itens]:
            raise Conflito(f"Venda {venda.id} já existe com outros dados")
        return False

    for linha, (nome, quantidade, preco) in enumerate(itens, 1):
        await conn.execute(
            """INSERT INTO itens_venda (venda_id, linha, produto_id, quantidade, preco)
               VALUES (%s, %s, (SELECT id FROM produtos WHERE nome = %s), %s, %s)""",
            (venda.id, linha, nome, quantidade, preco),
        )
    return True


async def importar(url: str, vendas: list[Venda]) -> Resultado:
    if not vendas:
        raise ValueError("Lote vazio")
    resultado = Resultado()
    async with await AsyncConnection.connect(url) as conn:
        # Bloqueios sempre na mesma ordem, mesmo quando os lotes se sobrepõem.
        nomes = sorted({i.produto for v in vendas for i in v.itens})
        await conn.execute(
            """INSERT INTO produtos (nome) SELECT unnest(%s::text[])
               ON CONFLICT (nome) DO NOTHING""",
            (nomes,),
        )
        for venda in sorted(vendas, key=lambda v: v.id):
            if await _inserir(conn, venda):
                resultado.inseridas += 1
            else:
                resultado.repetidas += 1
    return resultado


async def relatorio(url: str, inicio: date, fim: date) -> Relatorio:
    if inicio > fim:
        raise ValueError("O início deve ser anterior ou igual ao fim")
    async with await AsyncConnection.connect(url) as conn:
        await conn.execute("SET TRANSACTION READ ONLY")
        cursor = await conn.execute(
            """SELECT p.nome, count(DISTINCT v.id), sum(i.quantidade),
                      sum(i.quantidade * i.preco)
               FROM vendas v JOIN itens_venda i ON i.venda_id = v.id
               JOIN produtos p ON p.id = i.produto_id
               WHERE v.data BETWEEN %s AND %s
               GROUP BY GROUPING SETS ((p.nome), ())
               ORDER BY sum(i.quantidade) DESC, p.nome""",
            (inicio, fim),
        )
        vendas = qtd = 0
        receita = Decimal("0.00")
        produtos = []
        for nome, total, unidades, valor in await cursor.fetchall():
            # O agrupamento vazio é o total geral, inclusive sem vendas.
            if nome is None:
                vendas, qtd, receita = total, unidades or 0, valor or Decimal("0.00")
            else:
                produtos.append(Produto(nome=nome, unidades=unidades, receita=valor))
    return Relatorio(
        inicio=inicio,
        fim=fim,
        vendas=vendas,
        unidades=qtd,
        faturamento=receita,
        produtos=produtos,
    )
