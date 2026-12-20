import csv
import io
import json
import os
import shutil
import smtplib
import ssl
from datetime import date, datetime
from email.message import EmailMessage
from pathlib import Path

from pydantic import ValidationError

from .modelos import Item, Relatorio, Venda


def ler_csv(conteudo: str, dia_legado: date | None = None) -> list[Venda]:
    """Cada IdVenda agrupa as linhas de uma compra. CSV antigo = um fechamento."""
    leitor = csv.DictReader(io.StringIO(conteudo.lstrip("\ufeff")), strict=True)
    antigo = {"Produto", "Quantidade", "Valor"}
    atual = antigo | {"IdVenda", "Data"}
    grupos: dict[str, Venda] = {}
    try:
        nomes = leitor.fieldnames or []
        if set(nomes) not in (antigo, atual) or len(set(nomes)) != len(nomes):
            raise ValueError(
                "Cabeçalho esperado: IdVenda,Data,Produto,Quantidade,Valor"
            )
        legado = set(nomes) == antigo
        if legado and dia_legado is None:
            raise ValueError(
                "CSV antigo sem data. Informe --data AAAA-MM-DD no terminal."
            )
        for linha in leitor:
            if None in linha or None in linha.values():
                raise ValueError(
                    f"Linha {leitor.line_num} com número incorreto de campos"
                )
            item = Item.model_validate(
                {
                    "produto": linha["Produto"],
                    "quantidade": linha["Quantidade"],
                    "preco": linha["Valor"],
                }
            )
            chave = f"legado-{dia_legado}" if legado else linha["IdVenda"].strip()
            venda = Venda.model_validate(
                {
                    "id": chave,
                    "data": dia_legado if legado else linha["Data"],
                    "itens": [item],
                }
            )
            if chave in grupos:
                grupo = grupos[chave]
                if venda.data != grupo.data:
                    raise ValueError(f"Datas diferentes para a venda {chave}")
                if len(grupo.itens) >= 1000:
                    raise ValueError("Máximo de 1000 itens por venda")
                grupo.itens.append(item)
            else:
                grupos[chave] = venda
    except ValidationError as erro:
        motivo = erro.errors()[0]
        raise ValueError(
            f"Linha {leitor.line_num}, campo {motivo['loc'][0]}: {motivo['msg']}"
        ) from erro
    except csv.Error as erro:
        raise ValueError(f"CSV inválido na linha {leitor.line_num}") from erro
    if not grupos:
        raise ValueError("Nenhuma venda no arquivo")
    return list(grupos.values())


def carregar_configuracoes() -> dict[str, str]:
    config = {}
    for linha in Path("config.txt").read_text(encoding="utf-8").splitlines():
        if "=" in linha:
            chave, valor = linha.split("=", 1)
            config[chave.strip()] = valor.strip()
    return config


def fazer_backup(origem: Path, destino: Path) -> Path:
    if destino.resolve().is_relative_to(origem.resolve()):
        raise ValueError("A pasta de backup deve ficar fora da origem")
    pasta = destino / datetime.now().strftime("backup_%Y-%m-%d_%H-%M-%S_%f")
    return shutil.copytree(origem, pasta, symlinks=True)


def exportar_mes(mes: Relatorio) -> None:
    # Não sobrescrever o histórico anterior à migração.
    dados = {
        "mes": mes.inicio.strftime("%Y-%m"),
        "itens_acumulados": mes.unidades,
        "faturamento_acumulado": str(mes.faturamento),
    }
    Path("relatorio_mensal.json").write_text(
        json.dumps(dados, indent=2), encoding="utf-8"
    )


def enviar_email(resumo: str) -> None:
    usuario, senha = os.getenv("SMTP_USUARIO"), os.getenv("SMTP_SENHA")
    if not usuario or not senha:
        usuario, senha = (
            Path("credenciais.txt").read_text(encoding="utf-8").strip().splitlines()
        )
    msg = EmailMessage()
    msg["Subject"] = "Relatório de vendas e backup"
    msg["From"] = msg["To"] = usuario
    msg.set_content(resumo)
    with smtplib.SMTP_SSL(
        "smtp.gmail.com", 465, timeout=15, context=ssl.create_default_context()
    ) as smtp:
        smtp.login(usuario, senha)
        smtp.send_message(msg)
