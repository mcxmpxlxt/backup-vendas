# Backup Vendas

Ferramenta de fechamento de vendas em Python. Importa CSV ou JSON, valida os dados com Pydantic e calcula o faturamento por período no PostgreSQL. O terminal também faz backup dos arquivos de entrada e pode enviar um resumo por e-mail. Uma API FastAPI e duas ferramentas MCP consultam os mesmos registros.

## Demonstração local

Com Python 3.12 e [uv](https://docs.astral.sh/uv/) disponíveis, abra o terminal na raiz do repositório. O fluxo abaixo foi testado em macOS com Apple Silicon. Use uma conta comum e dados fictícios.

```sh
uv sync --locked
uv run python main.py exemplos/vendas.csv
uv run python main.py exemplos/vendas.csv
uv run python -m vendas.assistente "Quanto faturamos?" 2026-12-01 2026-12-31
uv run python -m vendas.assistente "Qual o produto mais vendido?" 2026-12-01 2026-12-31
```

Em uma base nova, a primeira execução importa duas vendas. A segunda informa `Novas: 0 | Repetidas: 2`. O total permanece em **R$ 25,00**, com quatro unidades vendidas. A caneta lidera com três unidades. As consultas MCP retornam JSON.

Sem `DATABASE_URL`, a dependência de desenvolvimento `pgserver` inicializa o PostgreSQL em `.pgdata/` e encerra o processo depois do uso. Os dados permanecem entre execuções. Para usar outra instalação, defina `DATABASE_URL` apontando para um banco PostgreSQL dedicado e vazio. A API e o terminal criam tabelas na primeira execução. O assistente pressupõe que o esquema já existe.

## Como a importação funciona

Use CSV em UTF-8 com cabeçalho e preço unitário em reais. Separe as colunas por vírgula e os centavos por ponto.

```csv
IdVenda,Data,Produto,Quantidade,Valor
A1,2026-12-10,Caderno,1,10.00
A2,2026-12-10,Caneta,3,5.00
```

- Cada ID identifica uma compra de forma permanente. Linhas com o mesmo ID no CSV compõem os itens da mesma venda e devem ter a mesma data. Cada linha conta como um item, inclusive se o arquivo tiver duas linhas iguais. Envie sempre a compra inteira.
- Um reenvio com o mesmo ID, data e itens é ignorado, mesmo com a ordem dos itens invertida. Compras iguais com IDs diferentes continuam distintas.
- Se o conteúdo mudar para um ID existente, a transação inteira é desfeita. O programa não substitui uma venda já registrada.
- O preço usa `Decimal` no Python e `numeric(12,2)` no PostgreSQL. A quantidade deve ser inteira e positiva. O preço pode ser zero. A soma usa o preço que constava no item no momento da venda.
- Os totais usam a data da venda e incluem o primeiro e o último dia do intervalo. O programa não depende da data do computador para calcular o mês.

O [esquema SQL](vendas/schema.sql) separa produtos, vendas e itens. Em [banco.py](vendas/banco.py), a chave primária e a instrução `ON CONFLICT` tratam reenvios concorrentes. A comparação dos itens distingue repetição de conflito. A consulta com `GROUPING SETS` produz os totais gerais e por produto em uma única leitura.

## API REST

```sh
uv run uvicorn vendas.api:app --host 127.0.0.1 --port 8000
```

Abra [a documentação interativa](http://127.0.0.1:8000/docs) ou, em outro terminal na raiz do projeto, execute os exemplos a seguir.

```sh
curl -sS -H 'Content-Type: text/csv' --data-binary @exemplos/vendas.csv http://127.0.0.1:8000/vendas/csv
curl -sS -H 'Content-Type: application/json' -d '[{"id":"A1","data":"2026-12-10","itens":[{"produto":"Caderno","quantidade":1,"preco":"10.00"}]}]' http://127.0.0.1:8000/vendas
curl -sS 'http://127.0.0.1:8000/relatorios?inicio=2026-12-01&fim=2026-12-31'
```

| Método e rota | Entrada | Resposta |
| --- | --- | --- |
| POST /vendas | Lista JSON de 1 a 1.000 vendas | Quantas foram inseridas ou repetidas |
| POST /vendas/csv | Corpo CSV de até 2 MB com ID e data | Mesmo resultado da importação JSON |
| GET /relatorios | Datas inicio e fim em AAAA-MM-DD | Vendas, unidades, faturamento e produtos |

O código 200 indica sucesso, 409 indica um ID já usado com dados divergentes e 422 indica entrada inválida. O processamento de banco usa o driver assíncrono Psycopg. A API é local e não tem autenticação. Mantenha-a em 127.0.0.1. A API não faz cópias de arquivos nem envia mensagens.

## Compatibilidade com o programa original

- Com `uv run python main.py`, o terminal usa os caminhos de `config.txt` e copia a pasta de origem para `backups_salvos/`. Com um caminho explícito, copia apenas o CSV indicado. Esse backup protege a entrada e não substitui um backup do PostgreSQL.
- Para o CSV antigo com `Produto,Quantidade,Valor`, use `uv run python main.py --data 2026-12-10` com a data real do arquivo. Como ele não tem IDs, toda a planilha vira uma única venda com ID `legado-2026-12-10`. Reserve esse prefixo. Só é possível um fechamento antigo por dia. Não importe as mesmas compras nos dois formatos.
- O antigo `historico_mensal.json` permanece intacto. Ele contém acumulados sem IDs e não é importado automaticamente. Para reconstruir um período, importe os CSVs originais uma vez por data. O novo `relatorio_mensal.json` resume o último mês do arquivo processado pelo terminal. O banco conserva todos os períodos.
- O envio para a própria conta do Gmail é opcional. Use `--enviar-email` apenas quando quiser enviar. Configure `SMTP_USUARIO` e `SMTP_SENHA` no ambiente ou use o antigo `credenciais.txt` local de duas linhas. Nunca publique segredos. A opção envia um resumo mesmo em reenvios. Se falhar, as vendas já importadas permanecem no banco.

## Consultas pelo Model Context Protocol

O [cliente](vendas/assistente.py) abre o [servidor MCP](vendas/servidor_mcp.py) por stdio. Uma lista de frases em português seleciona a ferramenta. A resposta contém nome da ferramenta, estado e dados estruturados. A seleção é determinística e não usa LLM. Não há execução de SQL enviado pelo usuário.

| Pergunta | Ferramenta ou comportamento |
| --- | --- |
| Quanto faturamos? | `faturamento` retorna vendas, unidades e receita |
| Qual o produto mais vendido? | `mais_vendidos` retorna os líderes, incluindo empates |
| Apague as vendas | `pergunta_nao_suportada`, sem chamar ferramenta |
| Consulta sem registros | `sem_dados`, distinto de uma venda de valor zero |

O servidor pode ser iniciado separadamente com `uv run python -m vendas.servidor_mcp` para clientes MCP via stdio. Suas duas ferramentas usam transações de leitura. Para um banco externo, prefira uma conta com permissões apenas de leitura para esse processo.

## Testes

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```

A suíte cria um PostgreSQL temporário separado do banco de desenvolvimento. O SMTP é simulado. Há testes de regressão do CSV antigo, erros de validação, precisão, virada de mês, concorrência, reversão de lote, rotas HTTP e comunicação entre cliente e servidor MCP. A demonstração não depende de APIs pagas.
