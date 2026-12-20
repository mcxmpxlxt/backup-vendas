from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException, Request

from .arquivos import ler_csv
from .banco import Conflito, banco, importar, preparar, relatorio
from .modelos import Relatorio, Resultado, Venda


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    with banco() as url:
        await preparar(url)
        app.state.url = url
        yield


app = FastAPI(title="Backup Vendas", version="2.0", lifespan=lifespan)


@app.post("/vendas")
async def registrar(
    request: Request,
    vendas: Annotated[list[Venda], Body(min_length=1, max_length=1000)],
) -> Resultado:
    """Importa um lote JSON em uma única transação."""
    try:
        return await importar(request.app.state.url, vendas)
    except Conflito as erro:
        raise HTTPException(409, str(erro)) from erro


@app.post("/vendas/csv")
async def importar_csv(
    request: Request,
    arquivo: Annotated[bytes, Body(media_type="text/csv", max_length=2_000_000)],
) -> Resultado:
    """Recebe um CSV UTF-8 com identificadores estáveis."""
    try:
        vendas = ler_csv(arquivo.decode("utf-8"))
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from erro
    return await registrar(request, vendas)


@app.get("/relatorios")
async def consultar(request: Request, inicio: date, fim: date) -> Relatorio:
    """Os dois limites do período estão incluídos."""
    try:
        return await relatorio(request.app.state.url, inicio, fim)
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from erro
