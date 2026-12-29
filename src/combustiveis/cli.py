"""Comandos `atualizar`, `checar` e `exportar-bi`."""

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from itertools import groupby
from pathlib import Path

import duckdb

from combustiveis import baixar, bi, qualidade, transformar
from combustiveis.consultas import RAIZ

TABELA_QUALIDADE = "carga_qualidade"


class Projeto:
    """Caminhos do projeto. Os testes usam uma pasta temporária."""

    def __init__(self, raiz: Path):
        self.manifesto = raiz / "manifesto" / "fontes.csv"
        self.bruto = raiz / "data" / "raw"
        self.processado = raiz / "data" / "processado"
        self.agregados = raiz / "data" / "agregados"
        self.bi = raiz / "data" / "bi"
        self.controle = self.processado / "controle.json"

    def ler_controle(self) -> dict:
        if not self.controle.exists():
            return {}
        return json.loads(self.controle.read_text(encoding="utf-8"))

    def gravar_controle(self, controle: dict) -> None:
        self.processado.mkdir(parents=True, exist_ok=True)
        temporario = self.controle.with_suffix(".tmp")
        temporario.write_text(
            json.dumps(controle, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        temporario.replace(self.controle)

    def parquet(self, chave: str) -> Path:
        return self.processado / f"{chave}.parquet"


def _mes(texto: str) -> str:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", texto):
        raise argparse.ArgumentTypeError("use o formato AAAA-MM, por exemplo 2024-12")
    return texto


def atualizar(projeto: Projeto, desde: str, ate: str | None = None) -> int:
    fontes = [
        f
        for f in baixar.ler_manifesto(projeto.manifesto)
        if f.mes >= desde and (ate is None or f.mes <= ate)
    ]
    if not fontes:
        print("Nenhum mês do manifesto está no período pedido.", file=sys.stderr)
        return 1

    controle = projeto.ler_controle()
    con = duckdb.connect()
    for mes, do_mes in groupby(fontes, key=lambda f: f.mes):
        pendentes = [
            f
            for f in do_mes
            # Uma URL nova no manifesto significa que a ANP republicou o arquivo.
            if controle.get(f.chave, {}).get("url") != f.url
            or not projeto.parquet(f.chave).exists()
        ]
        if not pendentes:
            print(f"{mes}: já processado")
            continue
        brutos = {f: projeto.bruto / f"{f.chave}.csv" for f in pendentes}
        try:
            # No máximo os dois arquivos do mês ocupam disco ao mesmo tempo.
            with ThreadPoolExecutor(max_workers=2) as executor:
                urls = [f.url for f in pendentes]
                hashes = list(executor.map(baixar.baixar, urls, brutos.values()))
            for fonte, sha256 in zip(pendentes, hashes, strict=True):
                resumo = transformar.transformar(
                    con, brutos[fonte], fonte.mes, fonte.grupo, projeto.parquet(fonte.chave)
                )
                controle[fonte.chave] = {
                    "mes": fonte.mes,
                    "grupo": fonte.grupo,
                    "url": fonte.url,
                    "sha256": sha256,
                    "baixado_em": datetime.now().isoformat(timespec="seconds"),
                    **resumo,
                }
                projeto.gravar_controle(controle)
                print(
                    f"{mes} {fonte.grupo}: {resumo['linhas_validas']} válidas, "
                    f"{sum(resumo['descartes'].values())} descartadas {resumo['descartes'] or ''}"
                )
        finally:
            for csv in brutos.values():
                csv.unlink(missing_ok=True)

    return _publicar(con, projeto, controle)


def _publicar(con: duckdb.DuckDBPyConnection, projeto: Projeto, controle: dict) -> int:
    chaves = sorted(c for c in controle if projeto.parquet(c).exists())
    meses = {controle[c]["mes"] for c in chaves}
    tabela = projeto.agregados / f"{TABELA_QUALIDADE}.parquet"
    if tabela.exists():
        # Num clone novo não há data/processado/: publicar só o mês pedido apagaria os demais.
        publicados = {
            m
            for (m,) in con.execute(
                f"SELECT DISTINCT mes FROM read_parquet('{tabela.as_posix()}')"
            ).fetchall()
        }
        if perdidos := sorted(publicados - meses):
            print(
                f"Os agregados atuais têm {len(perdidos)} meses que não estão em data/processado/. "
                f"Nada foi publicado. Rode com --desde {perdidos[0]} para recarregá-los.",
                file=sys.stderr,
            )
            return 1

    transformar.agregar(con, [projeto.parquet(c) for c in chaves], projeto.agregados)
    con.execute(
        "CREATE OR REPLACE TEMP TABLE carga (mes VARCHAR, grupo VARCHAR, sha256 VARCHAR, "
        "baixado_em TIMESTAMP, motivo VARCHAR, linhas INTEGER)"
    )
    linhas = []
    for chave in chaves:
        c = controle[chave]
        contagens = {
            "lida": c["linhas_lidas"],
            "fora_do_escopo": c["fora_do_escopo"],
            "valida": c["linhas_validas"],
            **{f"descartada: {m}": c["descartes"].get(m, 0) for m in qualidade.MOTIVOS},
        }
        linhas += [
            (c["mes"], c["grupo"], c["sha256"], c["baixado_em"], motivo, n)
            for motivo, n in contagens.items()
        ]
    con.executemany("INSERT INTO carga VALUES (?, ?, ?, ?, ?, ?)", linhas)
    transformar.gravar(con, "SELECT * FROM carga ORDER BY ALL", tabela)
    print(f"Agregados publicados: {len(meses)} meses, de {min(meses)} a {max(meses)}")
    return 0


def checar(projeto: Projeto) -> int:
    con = duckdb.connect()
    controle = projeto.ler_controle()
    problemas = []
    for chave, registro in sorted(controle.items()):
        parquet = projeto.parquet(chave)
        if parquet.exists():
            problemas += qualidade.checar_processado(con, parquet, registro["mes"])
        else:
            problemas.append(f"falta {parquet.name}")
    if not controle:
        print("Sem data/processado/: conferindo só os agregados.")
    problemas += qualidade.checar_agregados(
        projeto.agregados, (*transformar.AGREGADOS, TABELA_QUALIDADE)
    )

    if projeto.bi.exists():
        problemas += bi.checar(con, projeto.bi, projeto.agregados)
    else:
        print("Sem data/bi/: rode exportar-bi para gerar os arquivos do Power BI.")

    tabela = projeto.agregados / f"{TABELA_QUALIDADE}.parquet"
    if tabela.exists():
        print("Linhas por situação, somando todos os arquivos:")
        for motivo, n in con.execute(
            f"SELECT motivo, sum(linhas) FROM read_parquet('{tabela.as_posix()}') "
            "GROUP BY 1 ORDER BY 2 DESC, 1"
        ).fetchall():
            print(f"  {motivo:<34}{n:>10}")
    for problema in problemas:
        print(f"PROBLEMA: {problema}", file=sys.stderr)
    print("Checagem com problemas." if problemas else "Checagem sem problemas.")
    return 1 if problemas else 0


def exportar_bi(projeto: Projeto) -> int:
    processados = sorted(projeto.processado.glob("*.parquet"))
    carga = projeto.agregados / f"{TABELA_QUALIDADE}.parquet"
    if not processados or not carga.exists():
        print(
            "Faltam os dados processados. Rode antes: "
            "python -m combustiveis atualizar --desde 2024-12",
            file=sys.stderr,
        )
        return 1
    con = duckdb.connect()
    bi.exportar(con, processados, carga, projeto.bi)
    for nome in bi.ARQUIVOS:
        arquivo = projeto.bi / f"{nome}.parquet"
        (linhas,) = con.execute(
            f"SELECT count(*) FROM read_parquet('{arquivo.as_posix()}')"
        ).fetchone()
        print(f"  {arquivo.name:<30}{linhas:>9} linhas{arquivo.stat().st_size / 1024:>9.1f} KB")
    problemas = bi.checar(con, projeto.bi, projeto.agregados)
    for problema in problemas:
        print(f"PROBLEMA: {problema}", file=sys.stderr)
    if not problemas:
        print("Exportação confere com os agregados.")
    return 1 if problemas else 0


def main(argv: list[str] | None = None, raiz: Path = RAIZ) -> int:
    parser = argparse.ArgumentParser(prog="python -m combustiveis")
    comandos = parser.add_subparsers(dest="comando", required=True)
    cmd = comandos.add_parser("atualizar", help="baixa os meses que faltam e refaz os agregados")
    cmd.add_argument("--desde", type=_mes, required=True, metavar="AAAA-MM")
    cmd.add_argument("--ate", type=_mes, metavar="AAAA-MM")
    comandos.add_parser("checar", help="confere a qualidade dos dados processados")
    comandos.add_parser("exportar-bi", help="grava o modelo estrela do Power BI em data/bi/")
    args = parser.parse_args(argv)

    projeto = Projeto(raiz)
    if args.comando == "checar":
        return checar(projeto)
    if args.comando == "exportar-bi":
        return exportar_bi(projeto)
    try:
        return atualizar(projeto, args.desde, args.ate)
    except (baixar.ErroDownload, transformar.ErroFormato, ValueError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
