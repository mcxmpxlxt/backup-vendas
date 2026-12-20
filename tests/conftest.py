from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from pgserver import get_server

from vendas.banco import preparar


@pytest.fixture(scope="session")
def postgres(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    # Ignorar sempre o DATABASE_URL real. Somente o cluster descartável é limpo.
    pasta: Path = tmp_path_factory.mktemp("postgres")
    with get_server(pasta) as pg:
        yield pg.get_uri()


@pytest.fixture
async def url(postgres: str, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("DATABASE_URL", postgres)
    await preparar(postgres)
    async with await psycopg.AsyncConnection.connect(postgres) as conn:
        await conn.execute("TRUNCATE itens_venda, vendas, produtos")
    return postgres
