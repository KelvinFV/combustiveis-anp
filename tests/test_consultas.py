"""As cinco consultas de sql/ sobre tabelas pequenas, com respostas calculadas à mão."""

from datetime import date

import pytest

from combustiveis import consultas

JAN, FEV, MAR = date(2025, 1, 1), date(2025, 2, 1), date(2025, 3, 1)
ESQUEMAS = {
    "brasil_mes": "mes DATE, produto VARCHAR, postos INTEGER, preco_mediano DOUBLE",
    "estado_mes": "mes DATE, regiao VARCHAR, uf VARCHAR, produto VARCHAR, postos INTEGER, "
    "preco_mediano DOUBLE",
    "municipio_mes": "mes DATE, uf VARCHAR, municipio VARCHAR, produto VARCHAR, postos INTEGER, "
    "preco_mediano DOUBLE",
    "bandeira_municipio_mes": "mes DATE, uf VARCHAR, municipio VARCHAR, produto VARCHAR, "
    "bandeira VARCHAR, postos INTEGER, preco_mediano DOUBLE",
    "mg_posto_semana": "semana DATE, municipio VARCHAR, revenda VARCHAR, bairro VARCHAR, "
    "bandeira VARCHAR, produto VARCHAR, preco DOUBLE",
}


@pytest.fixture
def consultar(con):
    def _consultar(nome, **tabelas):
        for tabela, esquema in ESQUEMAS.items():
            con.execute(f"CREATE TABLE {tabela} ({esquema})")
            for linha in tabelas.get(tabela, []):
                marcas = ", ".join("?" * len(linha))
                con.execute(f"INSERT INTO {tabela} VALUES ({marcas})", linha)
        relacao = consultas.executar(con, nome)
        return relacao.columns, [
            dict(zip(relacao.columns, linha, strict=True)) for linha in relacao.fetchall()
        ]

    return _consultar


def test_01_variacao_estado(consultar):
    colunas, linhas = consultar(
        "01_variacao_estado",
        estado_mes=[
            (JAN, "SE", "MG", "gasolina", 10, 5.0),
            (FEV, "SE", "MG", "gasolina", 10, 9.0),
            (MAR, "SE", "MG", "gasolina", 10, 5.5),
            (JAN, "SE", "SP", "etanol", 10, 4.0),
            (MAR, "SE", "SP", "etanol", 10, 3.0),
            (JAN, "SE", "RJ", "gasolina", 10, 6.0),  # sem o último mês
            (FEV, "SE", "RJ", "gasolina", 10, 6.5),
            (FEV, "N", "AC", "gasolina", 10, 7.0),  # sem o primeiro
            (MAR, "N", "AC", "gasolina", 10, 7.5),
        ],
    )
    assert colunas == [
        "produto",
        "uf",
        "regiao",
        "mes_inicial",
        "mes_final",
        "preco_inicial",
        "preco_final",
        "variacao_reais",
        "variacao_pct",
    ]
    por_uf = {linha["uf"]: linha for linha in linhas}
    assert len(linhas) == 2
    assert por_uf["MG"] == pytest.approx(
        {
            "produto": "gasolina",
            "uf": "MG",
            "regiao": "SE",
            "mes_inicial": JAN,
            "mes_final": MAR,
            "preco_inicial": 5.0,
            "preco_final": 5.5,
            "variacao_reais": 0.5,
            "variacao_pct": 10.0,
        }
    )
    assert por_uf["SP"]["variacao_reais"] == pytest.approx(-1.0)
    assert por_uf["SP"]["variacao_pct"] == pytest.approx(-25.0)


def test_02_ranking_precos(consultar):
    colunas, linhas = consultar(
        "02_ranking_precos",
        estado_mes=[
            (FEV, "SE", "SP", "gasolina", 50, 9.0),  # mês antigo
            (MAR, "SE", "SP", "gasolina", 50, 5.5),
            (MAR, "SE", "MG", "gasolina", 50, 6.0),
            (MAR, "SE", "RJ", "gasolina", 50, 6.5),
            (MAR, "SE", "RJ", "etanol", 50, 4.5),
        ],
        municipio_mes=[
            (FEV, "MG", "UBERABA", "gasolina", 20, 9.0),  # mês antigo
            (MAR, "MG", "BETIM", "gasolina", 4, 7.0),  # postos de menos
            (MAR, "MG", "BELO HORIZONTE", "gasolina", 10, 6.1),
            (MAR, "MG", "CONTAGEM", "gasolina", 5, 5.9),  # no limite
            (MAR, "SP", "SAO PAULO", "gasolina", 30, 5.4),
        ],
    )
    assert colunas == [
        "mes",
        "nivel",
        "uf",
        "municipio",
        "produto",
        "postos",
        "preco_mediano",
        "posicao_mais_caro",
        "posicao_mais_barato",
    ]
    assert {linha["mes"] for linha in linhas} == {MAR}
    assert {tuple(linha.values())[1:] for linha in linhas} == {
        ("estado", "RJ", None, "gasolina", 50, 6.5, 1, 3),
        ("estado", "MG", None, "gasolina", 50, 6.0, 2, 2),
        ("estado", "SP", None, "gasolina", 50, 5.5, 3, 1),
        ("estado", "RJ", None, "etanol", 50, 4.5, 1, 1),
        ("municipio", "MG", "BELO HORIZONTE", "gasolina", 10, 6.1, 1, 3),
        ("municipio", "MG", "CONTAGEM", "gasolina", 5, 5.9, 2, 2),
        ("municipio", "SP", "SAO PAULO", "gasolina", 30, 5.4, 3, 1),
    }
    assert len(linhas) == 7


@pytest.mark.parametrize(
    ("etanol", "gasolina", "razao", "abaixo"),
    [
        (4.0, 5.0, 0.8, False),
        (3.0, 5.0, 0.6, True),
        (4.1999, 6.0, 0.69998, True),
        # Exatamente 70%; em ponto flutuante estas divisões podem cair um pouco abaixo.
        (3.5, 5.0, 0.7, False),
        (4.13, 5.9, 0.7, False),
        (4.27, 6.1, 0.7, False),
        (3.99, 5.7, 0.7, False),
        (4.41, 6.3, 0.7, False),
    ],
)
def test_03_razao_etanol_gasolina(consultar, etanol, gasolina, razao, abaixo):
    colunas, linhas = consultar(
        "03_razao_etanol_gasolina",
        estado_mes=[
            (JAN, "SE", "MG", "etanol", 10, etanol),
            (JAN, "SE", "MG", "gasolina", 10, gasolina),
            (JAN, "SE", "MG", "diesel_s10", 10, 1.0),
            (FEV, "SE", "MG", "gasolina", 10, 99.0),  # outro mês e outra UF não se misturam
            (JAN, "SE", "SP", "gasolina", 10, 99.0),
        ],
    )
    assert colunas == ["mes", "uf", "preco_etanol", "preco_gasolina", "razao", "abaixo_70"]
    (linha,) = [li for li in linhas if (li["mes"], li["uf"]) == (JAN, "MG")]
    assert (linha["preco_etanol"], linha["preco_gasolina"]) == (etanol, gasolina)
    assert linha["razao"] == pytest.approx(razao, abs=5e-5)
    assert linha["abaixo_70"] is abaixo


def test_04_diferenca_bandeira(consultar):
    def cidade(mes, uf, municipio, bandeira, postos, preco):
        return (mes, uf, municipio, "gasolina", bandeira, postos, preco)

    colunas, linhas = consultar(
        "04_diferenca_bandeira",
        bandeira_municipio_mes=[
            # Homônimos em UFs diferentes: dois municípios, cada um com sua referência.
            cidade(JAN, "PI", "BOM JESUS", "BRANCA", 3, 6.0),
            cidade(JAN, "PI", "BOM JESUS", "VIBRA", 3, 6.3),  # +0,30
            cidade(FEV, "PI", "BOM JESUS", "BRANCA", 5, 6.0),
            cidade(FEV, "PI", "BOM JESUS", "VIBRA", 5, 6.5),  # +0,50
            cidade(JAN, "RN", "BOM JESUS", "BRANCA", 3, 5.0),
            cidade(JAN, "RN", "BOM JESUS", "VIBRA", 3, 5.1),  # +0,10
            cidade(JAN, "PI", "BOM JESUS", "RAIZEN", 4, 5.8),  # -0,20
            cidade(JAN, "PI", "BOM JESUS", "IPIRANGA", 2, 9.0),  # postos de menos
            cidade(JAN, "MG", "BETIM", "BRANCA", 2, 1.0),  # referência com postos de menos
            cidade(JAN, "MG", "BETIM", "VIBRA", 9, 9.0),
            cidade(MAR, "PI", "BOM JESUS", "VIBRA", 9, 9.0),  # sem BRANCA no mês
        ],
    )
    assert colunas == [
        "produto",
        "bandeira",
        "comparacoes",
        "municipios",
        "diferenca_mediana",
        "diferenca_p25",
        "diferenca_p75",
    ]
    por_bandeira = {linha["bandeira"]: list(linha.values())[2:] for linha in linhas}
    assert set(por_bandeira) == {"VIBRA", "RAIZEN"}
    assert por_bandeira["VIBRA"] == pytest.approx([3, 2, 0.30, 0.20, 0.40])
    assert por_bandeira["RAIZEN"] == pytest.approx([1, 1, -0.20, -0.20, -0.20])


def test_05_dispersao_mg(consultar):
    s1, s2 = date(2025, 1, 6), date(2025, 1, 13)

    def posto(semana, municipio, nome, bairro, preco):
        return (semana, municipio, nome, bairro, "BRANCA", "gasolina", preco)

    colunas, linhas = consultar(
        "05_dispersao_mg",
        mg_posto_semana=[
            posto(s1, "BELO HORIZONTE", "POSTO A", "CENTRO", 5.0),
            posto(s1, "BELO HORIZONTE", "POSTO B", "SAVASSI", 5.2),
            # Mesmo nome em outro bairro é outro posto.
            posto(s1, "BELO HORIZONTE", "POSTO B", "FUNCIONÁRIOS", 5.4),
            posto(s1, "BELO HORIZONTE", "POSTO C", "SERRA", 5.6),
            posto(s1, "BELO HORIZONTE", "POSTO D", "SANTA EFIGÊNIA", 6.0),
            posto(s2, "BELO HORIZONTE", "POSTO A", "CENTRO", 1.0),  # semana com um posto só
            *[posto(s1, "CONTAGEM", f"POSTO {i}", "CENTRO", 5.0 + i) for i in range(4)],
        ],
    )
    # A lista exata também garante que CNPJ e endereço não aparecem.
    assert colunas == [
        "semana",
        "municipio",
        "produto",
        "postos",
        "preco_minimo",
        "posto_minimo",
        "bairro_minimo",
        "preco_maximo",
        "posto_maximo",
        "bairro_maximo",
        "diferenca",
        "diferenca_pct",
    ]
    assert len(linhas) == 1
    assert linhas[0] == pytest.approx(
        {
            "semana": s1,
            "municipio": "BELO HORIZONTE",
            "produto": "gasolina",
            "postos": 5,
            "preco_minimo": 5.0,
            "posto_minimo": "POSTO A",
            "bairro_minimo": "CENTRO",
            "preco_maximo": 6.0,
            "posto_maximo": "POSTO D",
            "bairro_maximo": "SANTA EFIGÊNIA",
            "diferenca": 1.0,
            "diferenca_pct": 20.0,
        }
    )
