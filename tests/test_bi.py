import re
from datetime import date

import pytest
from test_cli import GRUPOS, conteudo, escrever_manifesto, url

from combustiveis import bi
from combustiveis.cli import main
from combustiveis.nomes import nome_municipio

ESQUEMAS = {
    "fato_preco_posto_mes": {
        "mes": "DATE",
        "id_posto": "INTEGER",
        "id_local": "INTEGER",
        "id_produto": "INTEGER",
        "id_bandeira": "INTEGER",
        "preco": "DOUBLE",
        "coletas": "INTEGER",
    },
    "fato_preco_semana_mg": {
        "semana": "DATE",
        "id_posto": "INTEGER",
        "id_local": "INTEGER",
        "id_produto": "INTEGER",
        "id_bandeira": "INTEGER",
        "preco": "DOUBLE",
    },
    "dim_local": {
        "id_local": "INTEGER",
        "municipio": "VARCHAR",
        "uf": "VARCHAR",
        "estado": "VARCHAR",
        "regiao_sigla": "VARCHAR",
        "regiao": "VARCHAR",
        "local_mapa": "VARCHAR",
    },
    "dim_produto": {
        "id_produto": "INTEGER",
        "codigo": "VARCHAR",
        "produto": "VARCHAR",
        "ordem": "INTEGER",
    },
    "dim_bandeira": {
        "id_bandeira": "INTEGER",
        "bandeira": "VARCHAR",
        "bandeira_exibida": "VARCHAR",
        "grupo": "VARCHAR",
    },
    "dim_posto": {"id_posto": "INTEGER", "nome": "VARCHAR", "bairro": "VARCHAR"},
    "qualidade_carga": {
        "mes": "DATE",
        "grupo": "VARCHAR",
        "motivo": "VARCHAR",
        "linhas": "INTEGER",
    },
}
DIMENSOES = ("local", "produto", "bandeira", "posto")


@pytest.fixture
def carregada(tmp_path, servidor):
    """Projeto temporário com dois meses já processados, sem data/bi/."""
    fontes = {(mes, g): url(mes, g) for mes in ("2025-01", "2025-02") for g in GRUPOS}
    escrever_manifesto(tmp_path, fontes)
    servidor.respostas = {link: conteudo(*chave) for chave, link in fontes.items()}
    assert main(["atualizar", "--desde", "2025-01"], tmp_path) == 0
    return tmp_path


@pytest.fixture
def exportada(carregada):
    assert main(["exportar-bi"], carregada) == 0
    return carregada


@pytest.fixture
def modelo(exportada, con):
    """Conexão com uma view para cada arquivo de data/bi/."""
    for nome in bi.ARQUIVOS:
        arquivo = (exportada / "data" / "bi" / f"{nome}.parquet").as_posix()
        con.execute(f"CREATE VIEW {nome} AS FROM read_parquet('{arquivo}')")
    return con


def test_esquema_e_tipos(exportada, modelo):
    assert {p.stem for p in (exportada / "data" / "bi").iterdir()} == set(ESQUEMAS)
    for nome, esperado in ESQUEMAS.items():
        relacao = modelo.table(nome)
        assert dict(zip(relacao.columns, map(str, relacao.types), strict=True)) == esperado


def test_chaves_unicas_e_sem_nulos(modelo):
    for dimensao in DIMENSOES:
        linhas, ids, maior = modelo.execute(
            f"SELECT count(*), count(DISTINCT id_{dimensao}), max(id_{dimensao}) "
            f"FROM dim_{dimensao}"
        ).fetchone()
        assert linhas == ids == maior > 0
    for fato in ("fato_preco_posto_mes", "fato_preco_semana_mg"):
        for dimensao in DIMENSOES:
            orfas = modelo.execute(
                f"SELECT count(*) FROM {fato} ANTI JOIN dim_{dimensao} USING (id_{dimensao})"
            ).fetchone()
            assert orfas == (0,), f"{fato}.id_{dimensao}"


def test_fato_mensal(modelo):
    linhas = modelo.execute("""
        SELECT l.uf, b.bandeira, f.preco, f.coletas
        FROM fato_preco_posto_mes AS f
        JOIN dim_local AS l USING (id_local)
        JOIN dim_bandeira AS b USING (id_bandeira)
        JOIN dim_produto AS p USING (id_produto)
        WHERE p.codigo = 'gasolina' AND f.mes = DATE '2025-01-01'
        ORDER BY ALL
    """).fetchall()
    # O posto Vibra foi visitado duas vezes (6,19 e 6,29).
    assert linhas == [
        ("MG", "BRANCA", 5.99, 1),
        ("MG", "VIBRA", 6.24, 2),
        ("SP", "IPIRANGA", 5.89, 1),
    ]


def test_fato_semanal_igual_a_mg_posto_semana(exportada, modelo):
    agregado = (exportada / "data" / "agregados" / "mg_posto_semana.parquet").as_posix()
    semanal = modelo.execute("""
        SELECT f.semana, s.nome, s.bairro, b.bandeira, p.codigo, f.preco
        FROM fato_preco_semana_mg AS f
        JOIN dim_posto AS s USING (id_posto)
        JOIN dim_bandeira AS b USING (id_bandeira)
        JOIN dim_produto AS p USING (id_produto)
        ORDER BY ALL
    """).fetchall()
    esperado = modelo.execute(
        f"SELECT semana, revenda, bairro, bandeira, produto, preco FROM '{agregado}' ORDER BY ALL"
    ).fetchall()
    assert semanal == esperado
    assert all(semana.weekday() == 0 for semana, *_ in semanal)


def test_dimensoes(modelo):
    assert modelo.execute("FROM dim_local").fetchall() == [
        (1, "Belo Horizonte", "MG", "Minas Gerais", "SE", "Sudeste", "Belo Horizonte, MG, Brasil"),
        (2, "Sao Paulo", "SP", "São Paulo", "SE", "Sudeste", "Sao Paulo, SP, Brasil"),
    ]
    assert modelo.execute("SELECT codigo, produto FROM dim_produto ORDER BY ordem").fetchall() == [
        ("gasolina", "Gasolina comum"),
        ("etanol", "Etanol"),
        ("diesel_s10", "Diesel S-10"),
    ]
    assert modelo.execute("SELECT nome, bairro FROM dim_posto ORDER BY id_posto").fetchall() == [
        ("POSTO FICTICIO AURORA LTDA", "SANTA EFIGÊNIA"),
        ("POSTO FICTICIO SERENO LTDA", "FUNCIONÁRIOS"),
        (None, None),  # São Paulo: só MG tem nome e bairro
    ]
    assert modelo.execute("SELECT DISTINCT mes FROM qualidade_carga ORDER BY 1").fetchall() == [
        (date(2025, 1, 1),),
        (date(2025, 2, 1),),
    ]


def test_dim_posto_usa_o_nome_mais_recente(carregada, con):
    parquet = (carregada / "data" / "processado" / "2025-02_gasolina-etanol.parquet").as_posix()
    con.execute(f"CREATE TABLE t AS FROM '{parquet}'")
    con.execute("UPDATE t SET revenda = 'POSTO DE NOME NOVO' WHERE bandeira = 'VIBRA'")
    con.execute(f"COPY t TO '{parquet}' (FORMAT parquet)")
    assert main(["exportar-bi"], carregada) == 0
    arquivo = (carregada / "data" / "bi" / "dim_posto.parquet").as_posix()
    assert con.execute(f"SELECT nome FROM '{arquivo}' WHERE id_posto = 1").fetchone() == (
        "POSTO DE NOME NOVO",
    )


@pytest.mark.parametrize(
    ("anp", "exibido"),
    [
        ("SAO JOAO DEL REI", "Sao Joao del Rei"),
        ("SANTO ANTONIO DE JESUS", "Santo Antonio de Jesus"),
        ("JI-PARANA", "Ji-Parana"),
    ],
)
def test_nome_municipio(anp, exibido):
    assert nome_municipio(anp) == exibido


@pytest.mark.parametrize(
    ("anp", "exibida"),
    [("RAIZEN", "Raízen"), ("TDC DISTRIBUIDORA", "TDC Distribuidora"), ("SABBÁ", "Sabbá")],
)
def test_bandeira_exibida(anp, exibida):
    assert bi.bandeira_exibida(anp) == exibida


def test_nenhum_cnpj_nem_endereco(modelo):
    for nome in bi.ARQUIVOS:
        relacao = modelo.table(nome)
        assert not {"cnpj", "rua", "numero", "complemento", "cep"} & set(relacao.columns)
        for valor in (v for linha in relacao.fetchall() for v in linha if isinstance(v, str)):
            digitos = re.sub(r"\D", "", valor)
            assert len(digitos) < 11, f"{nome}: {valor}"
            assert "INVENTADA" not in valor and "IMAGINARIA" not in valor


def test_duas_execucoes_dao_o_mesmo_arquivo(exportada):
    pasta = exportada / "data" / "bi"
    antes = {p.name: p.read_bytes() for p in pasta.iterdir()}
    assert main(["exportar-bi"], exportada) == 0
    assert {p.name: p.read_bytes() for p in pasta.iterdir()} == antes


def test_sem_processado_pede_para_atualizar(tmp_path, capsys):
    assert main(["exportar-bi"], tmp_path) == 1
    assert "atualizar" in capsys.readouterr().err
    assert not (tmp_path / "data" / "bi").exists()


def test_checar_confere_mesmo_sem_processado(exportada, capsys):
    for arquivo in (exportada / "data" / "processado").iterdir():
        arquivo.unlink()
    assert main(["checar"], exportada) == 0
    assert "PROBLEMA" not in capsys.readouterr().err


@pytest.mark.parametrize(
    ("alteracao", "mensagem"),
    [
        ("UPDATE t SET preco = preco + 0.01", "difere de estado_mes"),
        ("DELETE FROM t WHERE id_posto = 1", "difere de brasil_mes"),
        ("UPDATE t SET coletas = coletas + 1", "coletas, mas a carga tem"),
    ],
)
def test_checar_acusa_fato_alterada(exportada, con, capsys, alteracao, mensagem):
    fato = (exportada / "data" / "bi" / "fato_preco_posto_mes.parquet").as_posix()
    con.execute(f"CREATE TABLE t AS FROM '{fato}'")
    con.execute(alteracao)
    con.execute(f"COPY t TO '{fato}' (FORMAT parquet)")
    assert main(["checar"], exportada) == 1
    assert mensagem in capsys.readouterr().err


def test_checar_acusa_arquivo_ausente(exportada, capsys):
    (exportada / "data" / "bi" / "dim_local.parquet").unlink()
    assert main(["checar"], exportada) == 1
    assert "falta dim_local.parquet" in capsys.readouterr().err
