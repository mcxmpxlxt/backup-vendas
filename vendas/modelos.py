from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Texto = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=120,
        pattern=r"^[^\x00-\x1F\x7F]+$",
    ),
]


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Item(Entrada):
    produto: Texto
    quantidade: int = Field(gt=0, le=1_000_000)
    preco: Decimal = Field(ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False)

    @field_validator("quantidade", mode="before")
    @classmethod
    def validar_inteiro(cls, valor: object) -> int:
        if type(valor) is int or (isinstance(valor, str) and valor.strip().isdecimal()):
            return int(valor)
        raise ValueError("Quantidade deve ser um número inteiro")


class Venda(Entrada):
    id: Texto
    data: date
    itens: list[Item] = Field(min_length=1, max_length=1000)

    @field_validator("data", mode="before")
    @classmethod
    def validar_data(cls, valor: object) -> date:
        if type(valor) is date:
            return valor
        if isinstance(valor, str) and len(valor) == 10:
            return date.fromisoformat(valor)
        raise ValueError("Use uma data AAAA-MM-DD")


class Resultado(BaseModel):
    inseridas: int = 0
    repetidas: int = 0


class Produto(BaseModel):
    nome: str
    unidades: int
    receita: Decimal


class Relatorio(BaseModel):
    inicio: date
    fim: date
    vendas: int
    unidades: int
    faturamento: Decimal
    produtos: list[Produto]
