import hashlib
import json

import duckdb
import pytest
from conftest import FIXTURES

from combustiveis import consultas, transformar
from combustiveis.cli import TABELA_QUALIDADE, main

GRUPOS = ("gasolina-etanol", "diesel-gnv")
TABELAS = (*transformar.AGREGADOS, TABELA_QUALIDADE)


def url(mes, grupo, versao=1):
    return f"https://exemplo.test/v{versao}/{mes}/{grupo}.csv"


def conteudo(mes, grupo):
    ano, numero = mes.split("-")
    original = (FIXTURES / f"{grupo}.csv").read_bytes()
    return original.replace(b"/01/2025;", f"/{numero}/{ano};".encode())


def escrever_manifesto(raiz, fontes):
    caminho = raiz / "manifesto" / "fontes.csv"
    caminho.parent.mkdir(exist_ok=True)
    linhas = [f"{mes},{grupo},{link}" for (mes, grupo), link in fontes.items()]
    caminho.write_text("\n".join(["mes,grupo,url", *linhas]) + "\n", encoding="utf-8")


def publicados(raiz):
    pasta = raiz / "data" / "agregados"
    return {
        nome: duckdb.sql(f"FROM '{(pasta / nome).as_posix()}.parquet' ORDER BY ALL").fetchall()
        for nome in TABELAS
    }


@pytest.fixture
def raiz(tmp_path, servidor):
    """Projeto temporário com dois meses no manifesto e no servidor simulado."""
    fontes = {(mes, g): url(mes, g) for mes in ("2025-01", "2025-02") for g in GRUPOS}
    escrever_manifesto(tmp_path, fontes)
    servidor.respostas = {link: conteudo(*chave) for chave, link in fontes.items()}
    return tmp_path


@pytest.fixture
def carregada(raiz, servidor):
    assert main(["atualizar", "--desde", "2025-01"], raiz) == 0
    servidor.chamadas.clear()
    return raiz


def test_atualizar_publica_e_apaga_o_csv(carregada):
    assert list((carregada / "data" / "raw").iterdir()) == []
    assert {p.stem for p in (carregada / "data" / "agregados").iterdir()} == set(TABELAS)

    controle = json.loads((carregada / "data/processado/controle.json").read_text("utf-8"))
    assert len(controle) == 4
    registro = controle["2025-01_diesel-gnv"]
    esperado = hashlib.sha256(conteudo("2025-01", "diesel-gnv")).hexdigest()
    assert registro["sha256"] == esperado

    situacoes = duckdb.sql(
        f"SELECT motivo, sum(linhas) FROM '{(carregada / 'data/agregados').as_posix()}"
        f"/{TABELA_QUALIDADE}.parquet' GROUP BY 1 HAVING sum(linhas) > 0 ORDER BY 1"
    ).fetchall()
    assert situacoes == [("fora_do_escopo", 8), ("lida", 26), ("valida", 18)]


def test_segunda_execucao_nao_baixa_nem_muda_nada(carregada, servidor):
    antes = publicados(carregada)
    assert main(["atualizar", "--desde", "2025-01"], carregada) == 0
    assert servidor.chamadas == []
    assert publicados(carregada) == antes


def test_periodo_limita_os_meses(raiz, servidor):
    assert main(["atualizar", "--desde", "2025-01", "--ate", "2025-01"], raiz) == 0
    assert sorted(servidor.chamadas) == sorted(url("2025-01", g) for g in GRUPOS)
    assert main(["atualizar", "--desde", "2026-01"], raiz) == 1


def test_url_nova_substitui_o_mes(carregada, servidor):
    antes = publicados(carregada)
    chave = ("2025-01", "gasolina-etanol")
    nova = url(*chave, versao=2)
    fontes = {(m, g): url(m, g) for m in ("2025-01", "2025-02") for g in GRUPOS} | {chave: nova}
    escrever_manifesto(carregada, fontes)
    servidor.respostas[nova] = conteudo(*chave).replace(b";5,99;", b";5,95;")

    assert main(["atualizar", "--desde", "2025-01"], carregada) == 0

    assert servidor.chamadas == [nova]
    depois = publicados(carregada)

    def gasolina(tabelas):
        return [(str(m), n, p) for m, produto, n, p in tabelas["brasil_mes"] if produto[0] == "g"]

    assert gasolina(antes) == [("2025-01-01", 3, 5.99), ("2025-02-01", 3, 5.99)]
    assert gasolina(depois) == [("2025-01-01", 3, 5.95), ("2025-02-01", 3, 5.99)]
    assert len(depois["mg_posto_semana"]) == len(antes["mg_posto_semana"])


def test_nao_publica_se_perderia_meses(carregada, capsys):
    antes = publicados(carregada)
    for arquivo in (carregada / "data" / "processado").iterdir():
        arquivo.unlink()

    assert main(["atualizar", "--desde", "2025-02"], carregada) == 1
    assert "--desde 2025-01" in capsys.readouterr().err
    assert publicados(carregada) == antes

    assert main(["atualizar", "--desde", "2025-01"], carregada) == 0


@pytest.mark.parametrize("ruim", [404, b"coluna;errada\r\n1;2\r\n"])
def test_falha_nao_publica_nem_deixa_csv_e_pode_ser_retomada(raiz, servidor, ruim):
    link = url("2025-02", "diesel-gnv")
    bom, servidor.respostas[link] = servidor.respostas[link], ruim

    assert main(["atualizar", "--desde", "2025-01"], raiz) == 1
    assert list((raiz / "data" / "raw").iterdir()) == []
    assert not (raiz / "data" / "agregados").exists()

    servidor.respostas[link] = bom
    servidor.chamadas.clear()
    assert main(["atualizar", "--desde", "2025-01"], raiz) == 0
    assert link in servidor.chamadas
    assert url("2025-01", "diesel-gnv") not in servidor.chamadas


def test_checar_sem_problemas(carregada, capsys):
    assert main(["checar"], carregada) == 0
    assert "Checagem sem problemas" in capsys.readouterr().out

    # Num clone novo só existem os agregados.
    for arquivo in (carregada / "data" / "processado").iterdir():
        arquivo.unlink()
    assert main(["checar"], carregada) == 0


def test_checar_acusa_agregado_ausente(carregada, capsys):
    (carregada / "data" / "agregados" / "estado_mes.parquet").unlink()
    assert main(["checar"], carregada) == 1
    assert "falta estado_mes.parquet" in capsys.readouterr().err


def test_checar_acusa_linhas_ruins_no_processado(carregada, capsys):
    parquet = carregada / "data" / "processado" / "2025-01_diesel-gnv.parquet"
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t AS FROM '{parquet.as_posix()}'")
    con.execute("INSERT INTO t FROM t")
    con.execute("UPDATE t SET preco = 0 WHERE bandeira = 'VIBRA'")
    con.execute(f"COPY t TO '{parquet.as_posix()}' (FORMAT parquet)")

    assert main(["checar"], carregada) == 1
    erros = capsys.readouterr().err
    assert "2 linhas com preco_nao_positivo" in erros
    assert "2 linhas duplicadas" in erros


def test_consultas_rodam_sobre_os_parquets_publicados(carregada):
    con = consultas.conectar(carregada / "data" / "agregados")
    linhas = {
        nome: len(consultas.executar(con, nome).fetchall())
        for nome in (
            "01_variacao_estado",
            "02_ranking_precos",
            "03_razao_etanol_gasolina",
            "04_diferenca_bandeira",
            "05_dispersao_mg",
        )
    }
    # Dois postos em MG e um em SP: nenhum município alcança os mínimos de 02, 04 e 05.
    # 01 e o nível estado de 02: gasolina e etanol nas duas UFs, diesel só em MG.
    assert linhas == {
        "01_variacao_estado": 5,
        "02_ranking_precos": 5,
        "03_razao_etanol_gasolina": 4,
        "04_diferenca_bandeira": 0,
        "05_dispersao_mg": 0,
    }
