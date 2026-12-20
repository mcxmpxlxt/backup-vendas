CREATE TABLE IF NOT EXISTS produtos (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome text NOT NULL UNIQUE CHECK (btrim(nome) <> '')
);

CREATE TABLE IF NOT EXISTS vendas (
    id text PRIMARY KEY CHECK (btrim(id) <> ''),
    data date NOT NULL
);
CREATE INDEX IF NOT EXISTS vendas_data ON vendas (data);

CREATE TABLE IF NOT EXISTS itens_venda (
    venda_id text NOT NULL REFERENCES vendas(id),
    linha integer NOT NULL CHECK (linha > 0),
    produto_id bigint NOT NULL REFERENCES produtos(id),
    quantidade integer NOT NULL CHECK (quantidade > 0),
    preco numeric(12,2) NOT NULL CHECK (preco >= 0 AND preco <> 'NaN'),
    PRIMARY KEY (venda_id, linha)
);
