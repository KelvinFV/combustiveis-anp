"""Exporta o modelo estrela lido pelo Power BI e confere se ele bate com os agregados.

A fato mensal guarda o preço de cada posto, e não medianas prontas, porque mediana não se
soma: com o grão posto x produto x mês, o Power BI calcula a mediana certa em qualquer filtro.
"""

from pathlib import Path

import duckdb

from combustiveis import transformar
from combustiveis.nomes import ESTADOS, REGIOES, nome_municipio

ARQUIVOS = (
    "fato_preco_posto_mes",
    "fato_preco_semana_mg",
    "dim_local",
    "dim_produto",
    "dim_bandeira",
    "dim_posto",
    "qualidade_carga",
)
# codigo -> (nome exibido, ordem no relatório)
PRODUTOS = {
    "gasolina": ("Gasolina comum", 1),
    "etanol": ("Etanol", 2),
    "diesel_s10": ("Diesel S-10", 3),
}
# Só a bandeira exata entra no grupo, como em bandeira_municipio_mes. RAIZEN MIME fica em Outras.
GRUPOS = {"VIBRA": "Vibra", "IPIRANGA": "Ipiranga", "RAIZEN": "Raízen", "BRANCA": "Branca"}
EXIBIDAS = GRUPOS | {
    "RAIZEN MIME": "Raízen Mime",
    "ATEM' S": "Atem's",
    "D`MAIS": "D'Mais",
    "TOTALENERGIES": "TotalEnergies",
}
SIGLAS = {"GP", "RDP", "RZD", "SP", "TDC"}
TOLERANCIA = 0.0001
LIMITE_BYTES = 10 * 1024 * 1024


def bandeira_exibida(bandeira: str) -> str:
    return EXIBIDAS.get(bandeira) or " ".join(
        p if p in SIGLAS else p.title() for p in bandeira.split()
    )


def _tabela(con: duckdb.DuckDBPyConnection, nome: str, colunas: str, linhas: list) -> None:
    con.execute(f"CREATE OR REPLACE TEMP TABLE {nome} ({colunas})")
    con.executemany(f"INSERT INTO {nome} VALUES ({', '.join('?' * len(linhas[0]))})", linhas)


def exportar(
    con: duckdb.DuckDBPyConnection, processados: list[Path], carga: Path, pasta: Path
) -> None:
    """Grava os arquivos de `ARQUIVOS` em `pasta`. `carga` é o carga_qualidade.parquet.

    Os ids dependem do conjunto de dados: um mês novo pode renumerá-los. Por isso todos os
    arquivos são sempre gravados juntos.
    """
    pasta.mkdir(parents=True, exist_ok=True)
    transformar.preparar_coletas(con, processados)

    locais = con.execute("SELECT DISTINCT uf, municipio, regiao FROM coleta").fetchall()
    _tabela(
        con,
        "nome_local",
        "uf VARCHAR, municipio VARCHAR, regiao VARCHAR, nome VARCHAR, estado VARCHAR, "
        "nome_regiao VARCHAR",
        [(uf, m, r, nome_municipio(m), ESTADOS[uf], REGIOES[r]) for uf, m, r in locais],
    )
    bandeiras = con.execute("SELECT DISTINCT bandeira FROM coleta").fetchall()
    _tabela(
        con,
        "nome_bandeira",
        "bandeira VARCHAR, exibida VARCHAR, grupo VARCHAR",
        [(b, bandeira_exibida(b), GRUPOS.get(b, "Outras")) for (b,) in bandeiras],
    )
    _tabela(
        con,
        "nome_produto",
        "codigo VARCHAR, produto VARCHAR, ordem INTEGER",
        [(codigo, nome, ordem) for codigo, (nome, ordem) in PRODUTOS.items()],
    )
    # id_posto_chave guarda o CNPJ e só existe em memória: nunca vai para data/bi/.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE id_local AS
        SELECT dense_rank() OVER (ORDER BY uf, municipio)::INTEGER AS id_local, * FROM nome_local;

        CREATE OR REPLACE TEMP TABLE id_produto AS
        SELECT dense_rank() OVER (ORDER BY codigo)::INTEGER AS id_produto, * FROM nome_produto;

        CREATE OR REPLACE TEMP TABLE id_bandeira AS
        SELECT dense_rank() OVER (ORDER BY bandeira)::INTEGER AS id_bandeira, * FROM nome_bandeira;

        CREATE OR REPLACE TEMP TABLE id_posto_chave AS
        SELECT dense_rank() OVER (ORDER BY cnpj)::INTEGER AS id_posto, cnpj
        FROM (SELECT DISTINCT cnpj FROM coleta);
    """)
    chaves = """
        JOIN id_posto_chave USING (cnpj)
        JOIN id_local USING (uf, municipio)
        JOIN id_produto ON id_produto.codigo = f.produto
        JOIN id_bandeira USING (bandeira)
    """
    consultas = {
        "fato_preco_posto_mes": f"""
            SELECT f.mes, id_posto, id_local, id_produto, id_bandeira, f.preco, f.coletas
            FROM posto_mes AS f {chaves}
            ORDER BY mes, id_produto, id_local, id_posto""",
        "fato_preco_semana_mg": f"""
            SELECT f.semana, id_posto, id_local, id_produto, id_bandeira, f.preco
            FROM posto_semana_mg AS f {chaves}
            ORDER BY semana, id_produto, id_local, id_posto""",
        "dim_local": """
            SELECT id_local, nome AS municipio, uf, estado, regiao AS regiao_sigla,
                   nome_regiao AS regiao, nome || ', ' || uf || ', Brasil' AS local_mapa
            FROM id_local ORDER BY id_local""",
        "dim_produto": """
            SELECT id_produto, codigo, produto, ordem FROM id_produto ORDER BY id_produto""",
        "dim_bandeira": """
            SELECT id_bandeira, bandeira, exibida AS bandeira_exibida, grupo
            FROM id_bandeira ORDER BY id_bandeira""",
        # Alguns postos mudam de nome no período: vale o da coleta mais recente.
        "dim_posto": """
            SELECT id_posto, m.nome, m.bairro
            FROM id_posto_chave
            LEFT JOIN (
                SELECT cnpj,
                       first(revenda ORDER BY data_coleta DESC, revenda, bairro) AS nome,
                       nullif(
                           first(bairro ORDER BY data_coleta DESC, revenda, bairro), ''
                       ) AS bairro
                FROM coleta WHERE uf = 'MG' GROUP BY cnpj
            ) AS m USING (cnpj)
            ORDER BY id_posto""",
        "qualidade_carga": f"""
            SELECT strptime(mes || '-01', '%Y-%m-%d')::DATE AS mes, grupo, motivo, linhas
            FROM read_parquet('{carga.as_posix()}') ORDER BY ALL""",
    }
    for nome in ARQUIVOS:
        transformar.gravar(con, consultas[nome], pasta / f"{nome}.parquet")


def checar(con: duckdb.DuckDBPyConnection, pasta: Path, agregados: Path) -> list[str]:
    """Recalcula Brasil e estados a partir da fato e compara com os agregados."""
    if faltam := [n for n in ARQUIVOS if not (pasta / f"{n}.parquet").exists()]:
        return [f"falta {nome}.parquet em data/bi/" for nome in faltam]

    def ler(origem: Path, nome: str) -> str:
        return f"read_parquet('{(origem / f'{nome}.parquet').as_posix()}')"

    problemas = []
    for nome, nivel in (("brasil_mes", ()), ("estado_mes", ("uf",))):
        if not (agregados / f"{nome}.parquet").exists():
            continue  # checar_agregados já acusa a falta
        chave = ", ".join(("mes", *nivel, "produto"))
        grupo = ", ".join(("f.mes", *(f"l.{c}" for c in nivel), "p.codigo"))
        (diferentes,) = con.execute(f"""
            WITH recalculado AS (
                SELECT {grupo.replace("p.codigo", "p.codigo AS produto")},
                       count(*) AS postos, median(f.preco) AS preco
                FROM {ler(pasta, "fato_preco_posto_mes")} AS f
                JOIN {ler(pasta, "dim_local")} AS l USING (id_local)
                JOIN {ler(pasta, "dim_produto")} AS p USING (id_produto)
                GROUP BY {grupo}
            )
            SELECT count(*)
            FROM recalculado AS r
            FULL JOIN {ler(agregados, nome)} AS a USING ({chave})
            WHERE r.postos IS DISTINCT FROM a.postos
               OR abs(r.preco - a.preco_mediano) > {TOLERANCIA}
        """).fetchone()
        if diferentes:
            problemas.append(f"data/bi/ difere de {nome} em {diferentes} linhas")

    coletas, validas = con.execute(f"""
        SELECT (SELECT sum(coletas) FROM {ler(pasta, "fato_preco_posto_mes")}),
               (SELECT sum(linhas) FROM {ler(pasta, "qualidade_carga")} WHERE motivo = 'valida')
    """).fetchone()
    if coletas != validas:
        problemas.append(f"data/bi/ tem {coletas} coletas, mas a carga tem {validas} válidas")

    tamanho = sum(p.stat().st_size for p in pasta.glob("*.parquet"))
    if tamanho >= LIMITE_BYTES:
        problemas.append(f"data/bi/ soma {tamanho / 1024**2:.1f} MB (limite: 10 MB)")
    if problemas:
        problemas.append("se os dados foram atualizados, rode exportar-bi de novo")
    return problemas
