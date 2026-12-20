"""Importação pelo terminal. A API e o terminal usam as mesmas regras."""

import argparse
import asyncio
import calendar
import shutil
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

from psycopg import Error

from vendas.arquivos import (
    carregar_configuracoes,
    enviar_email,
    exportar_mes,
    fazer_backup,
    ler_csv,
)
from vendas.banco import banco, importar, preparar, relatorio
from vendas.modelos import Relatorio, Venda


def resumo(dia: Relatorio, mes: Relatorio) -> str:
    primeiro = dia.produtos[0]
    ultimo = dia.produtos[-1]
    maior = max(dia.produtos, key=lambda p: p.receita)
    return (
        f"{dia.inicio} | {dia.unidades} itens | R$ {dia.faturamento:.2f}\n"
        f"Acumulado de {mes.inicio:%m/%Y} | {mes.unidades} itens | R$ {mes.faturamento:.2f}\n"
        f"Mais vendido: {primeiro.nome} ({primeiro.unidades})\n"
        f"Menos vendido: {ultimo.nome} ({ultimo.unidades})\n"
        f"Maior receita: {maior.nome} (R$ {maior.receita:.2f})"
    )


async def processar(url: str, vendas: list[Venda]) -> str:
    await preparar(url)
    resultado = await importar(url, vendas)
    partes = [f"Novas: {resultado.inseridas} | Repetidas: {resultado.repetidas}"]
    for data in sorted({v.data for v in vendas}):
        dia = await relatorio(url, data, data)
        ultimo = calendar.monthrange(data.year, data.month)[1]
        mes = await relatorio(url, data.replace(day=1), data.replace(day=ultimo))
        exportar_mes(mes)
        partes.append(resumo(dia, mes))
    return "\n\n".join(partes)


def executar(arquivo: Path | None, data: date | None, email: bool) -> str:
    config = carregar_configuracoes()
    origem = Path(config.get("pasta_origem", "dados_vendas"))
    destino = Path(config.get("pasta_destino", "backups_salvos"))
    if arquivo is None:
        arquivo = origem / config.get("nome_arquivo_vendas", "vendas_hoje.csv")
        copia = fazer_backup(origem, destino)
        arquivo = copia / arquivo.relative_to(origem)
    else:
        # Um caminho explícito não deve copiar a pasta inteira (ex.: Downloads).
        destino.mkdir(parents=True, exist_ok=True)
        copia = Path(mkdtemp(prefix="backup_", dir=destino))
        arquivo = Path(shutil.copy2(arquivo, copia))
    vendas = ler_csv(arquivo.read_text(encoding="utf-8"), data)
    with banco() as url:
        mensagem = asyncio.run(processar(url, vendas))
    if email:
        enviar_email(mensagem)
    return mensagem


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Importar vendas e gerar relatório")
    parser.add_argument(
        "arquivo", nargs="?", type=Path, help="CSV opcional, substitui config.txt"
    )
    parser.add_argument("--data", type=date.fromisoformat, help="Data do CSV antigo")
    parser.add_argument(
        "--enviar-email",
        action="store_true",
        help="Enviar o resumo para a conta configurada",
    )
    args = parser.parse_args()
    try:
        print(executar(args.arquivo, args.data, args.enviar_email))
    except (OSError, ValueError, Error) as erro:
        parser.exit(1, f"Erro: {erro}\n")
