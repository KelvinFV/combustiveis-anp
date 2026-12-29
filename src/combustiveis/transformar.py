"""CSV bruto -> Parquet limpo por posto -> Parquets agregados, tudo com SQL no DuckDB."""

import codecs
from pathlib import Path

import duckdb

from combustiveis.qualidade import MOTIVOS, sql_motivo

COLUNAS = {
    "Regiao - Sigla": "regiao",
    "Estado - Sigla": "uf",
    "Municipio": "municipio",
    "Revenda": "revenda",
    "CNPJ da Revenda": "cnpj",
    "Nome da Rua": "rua",
    "Numero Rua": "numero",
    "Complemento": "complemento",
    "Bairro": "bairro",
    "Cep": "cep",
    "Produto": "produto",
    "Data da Coleta": "data_coleta",
    "Valor de Venda": "valor_venda",
    "Valor de Compra": "valor_compra",
    "Unidade de Medida": "unidade_medida",
    "Bandeira": "bandeira",
}
PRODUTOS = {"GASOLINA": "gasolina", "ETANOL": "etanol", "DIESEL S10": "diesel_s10"}
PRODUTOS_DO_GRUPO = {"gasolina-etanol": {"gasolina", "etanol"}, "diesel-gnv": {"diesel_s10"}}
AGREGADOS = (
    "brasil_mes",
    "estado_mes",
    "municipio_mes",
    "bandeira_municipio_mes",
    "mg_posto_semana",
)


class ErroFormato(ValueError):
    """O arquivo da ANP não tem o formato esperado."""


def detectar_codificacao(csv: Path) -> str:
    """Os arquivos conferidos são UTF-8 com BOM; Latin-1 fica como alternativa."""
    decodificador = codecs.getincrementaldecoder("utf-8")()
    with open(csv, "rb") as arquivo:
        try:
            while bloco := arquivo.read(1 << 20):
                decodificador.decode(bloco)
            decodificador.decode(b"", final=True)
        except UnicodeDecodeError:
            return "latin-1"
    return "utf-8"


def _conferir_cabecalho(csv: Path, codificacao: str) -> None:
    with open(csv, encoding="utf-8-sig" if codificacao == "utf-8" else codificacao) as arquivo:
        cabecalho = [c.strip().strip('"') for c in arquivo.readline().rstrip("\r\n").split(";")]
    if cabecalho != list(COLUNAS):
        raise ErroFormato(f"Colunas inesperadas em {csv.name}: {cabecalho}")


def transformar(
    con: duckdb.DuckDBPyConnection, csv: Path, mes: str, grupo: str, destino: Path
) -> dict:
    """Limpa um CSV, grava `destino` (substituindo o anterior) e devolve as contagens."""
    codificacao = detectar_codificacao(csv)
    _conferir_cabecalho(csv, codificacao)
    colunas = ", ".join(f"'{nome}': 'VARCHAR'" for nome in COLUNAS.values())
    produtos = " ".join(f"WHEN '{anp}' THEN '{nosso}'" for anp, nosso in PRODUTOS.items())

    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE bruto AS
        SELECT * FROM read_csv(
            '{csv.as_posix()}', delim = ';', quote = '"', header = true, auto_detect = false,
            encoding = '{codificacao}', columns = {{{colunas}}}
        )
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE limpo AS
        SELECT
            trim(regiao) AS regiao,
            trim(uf) AS uf,
            upper(trim(municipio)) AS municipio,
            trim(revenda) AS revenda,
            regexp_replace(cnpj, '[^0-9]', '', 'g') AS cnpj,
            coalesce(trim(bairro), '') AS bairro,
            CASE upper(trim(produto)) {produtos} END AS produto,
            try_strptime(trim(data_coleta), '%d/%m/%Y')::DATE AS data_coleta,
            try_cast(replace(trim(valor_venda), ',', '.') AS DECIMAL(8, 3)) AS preco,
            trim(unidade_medida) AS unidade_medida,
            coalesce(upper(trim(bandeira)), '') AS bandeira
        FROM bruto
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE avaliado AS
        WITH regras AS (
            SELECT *, {sql_motivo(mes)} AS motivo FROM limpo WHERE produto IS NOT NULL
        )
        SELECT * REPLACE (
            CASE
                WHEN motivo IS NULL AND row_number() OVER (
                    PARTITION BY cnpj, produto, data_coleta, motivo IS NULL
                    ORDER BY preco, revenda, bairro, bandeira
                ) > 1 THEN 'duplicata'
                ELSE motivo
            END AS motivo
        )
        FROM regras
    """)

    lidas = con.execute("SELECT count(*) FROM bruto").fetchone()[0]
    por_motivo = dict(
        con.execute(
            "SELECT coalesce(motivo, 'valida'), count(*) FROM avaliado GROUP BY 1"
        ).fetchall()
    )
    encontrados = {
        p
        for (p,) in con.execute(
            "SELECT DISTINCT produto FROM avaliado WHERE motivo IS NULL"
        ).fetchall()
    }
    if faltam := PRODUTOS_DO_GRUPO[grupo] - encontrados:
        raise ErroFormato(f"{csv.name} não tem nenhuma linha válida de {sorted(faltam)} em {mes}")

    destino.parent.mkdir(parents=True, exist_ok=True)
    gravar(
        con,
        "SELECT * EXCLUDE (motivo) FROM avaliado WHERE motivo IS NULL "
        "ORDER BY uf, municipio, cnpj, produto, data_coleta",
        destino,
    )
    return {
        "codificacao": codificacao,
        "linhas_lidas": lidas,
        "fora_do_escopo": lidas - sum(por_motivo.values()),
        "linhas_validas": por_motivo["valida"],
        "descartes": {m: por_motivo[m] for m in MOTIVOS if m in por_motivo},
    }


def gravar(con: duckdb.DuckDBPyConnection, consulta: str, destino: Path) -> None:
    """Grava num temporário e troca no fim, para nunca deixar Parquet pela metade."""
    temporario = destino.with_name(destino.name + ".tmp")
    con.execute(
        f"COPY ({consulta}) TO '{temporario.as_posix()}' (FORMAT parquet, COMPRESSION zstd)"
    )
    temporario.replace(destino)


def preparar_coletas(con: duckdb.DuckDBPyConnection, processados: list[Path]) -> None:
    """Cria as tabelas temporárias usadas pelos agregados e pela exportação para o Power BI."""
    arquivos = ", ".join(f"'{p.as_posix()}'" for p in processados)
    # posto_mes: cada posto pesa uma vez por mês, não importa quantas semanas foi visitado.
    # posto_semana_mg: a última coleta de cada posto na semana.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE coleta AS
        SELECT *, date_trunc('month', data_coleta)::DATE AS mes FROM read_parquet([{arquivos}]);

        CREATE OR REPLACE TEMP TABLE posto_mes AS
        SELECT mes, regiao, uf, municipio, cnpj, produto,
               arg_max(bandeira, data_coleta) AS bandeira,
               median(preco::DOUBLE) AS preco,
               count(*)::INTEGER AS coletas
        FROM coleta GROUP BY ALL;

        CREATE OR REPLACE TEMP TABLE posto_semana_mg AS
        SELECT date_trunc('week', data_coleta)::DATE AS semana, uf, municipio, cnpj, revenda,
               bairro, bandeira, produto, preco::DOUBLE AS preco
        FROM coleta WHERE uf = 'MG'
        QUALIFY row_number() OVER (
            PARTITION BY semana, cnpj, produto ORDER BY data_coleta DESC
        ) = 1;
    """)


def agregar(con: duckdb.DuckDBPyConnection, processados: list[Path], pasta: Path) -> None:
    """Recria todos os agregados a partir dos Parquets limpos."""
    pasta.mkdir(parents=True, exist_ok=True)
    preparar_coletas(con, processados)
    medidas = "count(*)::INTEGER AS postos, round(median(preco), 4) AS preco_mediano"
    consultas = {
        "brasil_mes": f"SELECT mes, produto, {medidas} FROM posto_mes GROUP BY ALL ORDER BY ALL",
        "estado_mes": f"""
            SELECT mes, regiao, uf, produto, {medidas} FROM posto_mes GROUP BY ALL ORDER BY ALL""",
        "municipio_mes": f"""
            SELECT mes, uf, municipio, produto, {medidas}
            FROM posto_mes GROUP BY ALL ORDER BY ALL""",
        "bandeira_municipio_mes": f"""
            SELECT mes, uf, municipio, produto, bandeira, {medidas} FROM posto_mes
            WHERE bandeira IN ('VIBRA', 'IPIRANGA', 'RAIZEN', 'BRANCA')
            GROUP BY ALL ORDER BY ALL""",
        # Sem CNPJ nem endereço: o painel só mostra nome e bairro.
        "mg_posto_semana": """
            SELECT semana, municipio, revenda, bairro, bandeira, produto, preco
            FROM posto_semana_mg
            ORDER BY semana, municipio, produto, preco, revenda, bairro, bandeira""",
    }
    for nome in AGREGADOS:
        gravar(con, consultas[nome], pasta / f"{nome}.parquet")
