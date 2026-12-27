"""Regras de qualidade: por que uma linha é descartada e como conferir o que ficou."""

from pathlib import Path

import duckdb

# Faixa plausível por produto, em R$/litro. Larga de propósito: serve para pegar
# erro de digitação (62,9 ou 0,629), não para cortar preço alto de verdade.
FAIXAS = {
    "gasolina": (3.0, 12.0),
    "etanol": (2.0, 10.0),
    "diesel_s10": (3.0, 13.0),
}
UNIDADE = "R$ / litro"
LIMITE_AGREGADOS_BYTES = 20 * 1024 * 1024

MOTIVOS = (
    "cnpj_invalido",
    "data_invalida",
    "data_fora_do_mes",
    "unidade_invalida",
    "preco_invalido",
    "preco_nao_positivo",
    "preco_fora_da_faixa",
    "duplicata",
)


def _fora_da_faixa() -> str:
    casos = " ".join(
        f"WHEN '{produto}' THEN preco NOT BETWEEN {minimo} AND {maximo}"
        for produto, (minimo, maximo) in FAIXAS.items()
    )
    return f"CASE produto {casos} ELSE true END"


def sql_motivo(mes: str) -> str:
    """Expressão SQL com o primeiro motivo de descarte da linha, ou NULL se ela é válida.

    Duplicatas são tratadas depois, só entre as linhas que passam aqui.
    """
    return f"""
        CASE
            WHEN cnpj IS NULL OR length(cnpj) <> 14 THEN 'cnpj_invalido'
            WHEN data_coleta IS NULL THEN 'data_invalida'
            WHEN strftime(data_coleta, '%Y-%m') <> '{mes}' THEN 'data_fora_do_mes'
            WHEN unidade_medida IS DISTINCT FROM '{UNIDADE}' THEN 'unidade_invalida'
            WHEN preco IS NULL THEN 'preco_invalido'
            WHEN preco <= 0 THEN 'preco_nao_positivo'
            WHEN {_fora_da_faixa()} THEN 'preco_fora_da_faixa'
        END
    """


def checar_processado(con: duckdb.DuckDBPyConnection, parquet: Path, mes: str) -> list[str]:
    """Reaplica as regras a um Parquet limpo. Devolve a lista de problemas."""
    origem = f"read_parquet('{parquet.as_posix()}')"
    problemas = [
        f"{parquet.name}: {n} linhas com {motivo}"
        for motivo, n in con.execute(
            f"SELECT {sql_motivo(mes)} AS motivo, count(*) FROM {origem} "
            "GROUP BY 1 HAVING motivo IS NOT NULL ORDER BY 1"
        ).fetchall()
    ]
    total, chaves = con.execute(
        f"SELECT count(*), count(DISTINCT (cnpj, produto, data_coleta)) FROM {origem}"
    ).fetchone()
    if total == 0:
        problemas.append(f"{parquet.name}: sem linhas")
    if total != chaves:
        problemas.append(f"{parquet.name}: {total - chaves} linhas duplicadas")
    return problemas


def checar_agregados(pasta: Path, nomes: tuple[str, ...]) -> list[str]:
    problemas = [
        f"falta {nome}.parquet" for nome in nomes if not (pasta / f"{nome}.parquet").exists()
    ]
    tamanho = sum(p.stat().st_size for p in pasta.glob("*.parquet"))
    if tamanho >= LIMITE_AGREGADOS_BYTES:
        problemas.append(f"agregados somam {tamanho / 1024**2:.1f} MB (limite: 20 MB)")
    return problemas
