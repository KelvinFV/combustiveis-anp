"""Executa os arquivos de sql/ sobre os Parquets agregados. Usado pelo painel e pelos testes."""

from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parents[2]
SQL = RAIZ / "sql"
AGREGADOS = RAIZ / "data" / "agregados"


def conectar(pasta: Path = AGREGADOS) -> duckdb.DuckDBPyConnection:
    """Conexão em memória com uma view para cada Parquet de `pasta`."""
    con = duckdb.connect()
    for parquet in sorted(pasta.glob("*.parquet")):
        con.execute(
            f"CREATE VIEW {parquet.stem} AS SELECT * FROM read_parquet('{parquet.as_posix()}')"
        )
    return con


def executar(con: duckdb.DuckDBPyConnection, nome: str) -> duckdb.DuckDBPyRelation:
    return con.sql((SQL / f"{nome}.sql").read_text(encoding="utf-8"))
