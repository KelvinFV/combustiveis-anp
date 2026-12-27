from datetime import date
from decimal import Decimal

import pytest
from conftest import FIXTURES

from combustiveis import qualidade, transformar

GASOLINA = FIXTURES / "gasolina-etanol.csv"
DIESEL = FIXTURES / "diesel-gnv.csv"
LIDAS, VALIDAS, FORA = 9, 7, 2  # conteúdo de gasolina-etanol.csv


def limpar(con, csv, tmp_path, grupo="gasolina-etanol"):
    destino = tmp_path / f"{grupo}.parquet"
    return transformar.transformar(con, csv, "2025-01", grupo, destino), destino


def linha(**campos) -> str:
    padrao = {
        "regiao": "SE",
        "uf": "MG",
        "municipio": "CONTAGEM",
        "revenda": "POSTO FICTICIO EXTRA",
        "cnpj": " 00.000.009/0001-09",
        "rua": "RUA INVENTADA",
        "numero": "9",
        "complemento": "",
        "bairro": "CENTRO",
        "cep": "32000-009",
        "produto": "GASOLINA",
        "data_coleta": "20/01/2025",
        "valor_venda": "6,09",
        "valor_compra": "",
        "unidade_medida": "R$ / litro",
        "bandeira": "BRANCA",
    }
    assert list(padrao) == list(transformar.COLUNAS.values())
    return ";".join((padrao | campos).values()) + "\r\n"


def com_linhas(tmp_path, *linhas):
    csv = tmp_path / "entrada.csv"
    csv.write_bytes(GASOLINA.read_bytes() + "".join(linhas).encode())
    return csv


def test_fixtures_no_formato_da_anp():
    for csv in (GASOLINA, DIESEL):
        conteudo = csv.read_bytes()
        assert conteudo.startswith(b"\xef\xbb\xbf")
        assert conteudo.count(b"\n") == conteudo.count(b"\r\n") > 1


def test_colunas_tipos_e_valores_limpos(con, tmp_path):
    resumo, destino = limpar(con, GASOLINA, tmp_path)

    limpo = con.read_parquet(str(destino))
    assert dict(zip(limpo.columns, map(str, limpo.types), strict=True)) == {
        "regiao": "VARCHAR",
        "uf": "VARCHAR",
        "municipio": "VARCHAR",
        "revenda": "VARCHAR",
        "cnpj": "VARCHAR",
        "bairro": "VARCHAR",
        "produto": "VARCHAR",
        "data_coleta": "DATE",
        "preco": "DECIMAL(8,3)",
        "unidade_medida": "VARCHAR",
        "bandeira": "VARCHAR",
    }
    assert limpo.filter("produto = 'etanol' AND bandeira = 'VIBRA'").fetchall() == [
        (
            "SE",
            "MG",
            "BELO HORIZONTE",
            "POSTO FICTICIO AURORA LTDA",
            "00000001000101",
            "SANTA EFIGÊNIA",
            "etanol",
            date(2025, 1, 6),
            Decimal("4.290"),
            "R$ / litro",
            "VIBRA",
        )
    ]
    assert resumo == {
        "codificacao": "utf-8",
        "linhas_lidas": LIDAS,
        "fora_do_escopo": FORA,
        "linhas_validas": VALIDAS,
        "descartes": {},
    }


def test_diesel_comum_e_gnv_ficam_fora_do_escopo(con, tmp_path):
    resumo, destino = limpar(con, DIESEL, tmp_path, "diesel-gnv")

    produtos = con.read_parquet(str(destino)).project("produto").distinct().fetchall()
    assert produtos == [("diesel_s10",)]
    assert (resumo["linhas_lidas"], resumo["fora_do_escopo"], resumo["linhas_validas"]) == (4, 2, 2)
    assert resumo["descartes"] == {}


def test_latin1_da_o_mesmo_resultado(con, tmp_path):
    latin1 = tmp_path / "latin1.csv"
    latin1.write_bytes(GASOLINA.read_text(encoding="utf-8-sig", newline="").encode("latin-1"))
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()

    _, esperado = limpar(con, GASOLINA, tmp_path / "a")
    resumo, obtido = limpar(con, latin1, tmp_path / "b")

    assert resumo["codificacao"] == "latin-1"
    linhas = con.read_parquet(str(obtido)).fetchall()
    assert linhas == con.read_parquet(str(esperado)).fetchall()


def test_cabecalho_inesperado(con, tmp_path):
    csv = tmp_path / "mudou.csv"
    csv.write_bytes(GASOLINA.read_bytes().replace(b"Valor de Venda", b"Preco de Venda"))
    with pytest.raises(transformar.ErroFormato, match="Colunas inesperadas"):
        limpar(con, csv, tmp_path)


def test_arquivo_do_grupo_errado(con, tmp_path):
    with pytest.raises(transformar.ErroFormato, match="nenhuma linha válida"):
        limpar(con, DIESEL, tmp_path, "gasolina-etanol")
    assert list(tmp_path.iterdir()) == []


DESCARTES = [
    ("cnpj_invalido", {"cnpj": " 00.000.009/0001"}),
    ("cnpj_invalido", {"cnpj": ""}),
    ("data_invalida", {"data_coleta": "31/02/2025"}),
    ("data_fora_do_mes", {"data_coleta": "01/02/2025"}),
    ("unidade_invalida", {"unidade_medida": "R$ / m³"}),
    ("preco_invalido", {"valor_venda": ""}),
    ("preco_invalido", {"valor_venda": "abc"}),
    ("preco_nao_positivo", {"valor_venda": "0"}),
    ("preco_nao_positivo", {"valor_venda": "-6,09"}),
    ("preco_fora_da_faixa", {"valor_venda": "62,9"}),
    ("preco_fora_da_faixa", {"valor_venda": "0,629"}),
]


@pytest.mark.parametrize(("motivo", "campos"), DESCARTES)
def test_motivo_de_descarte(con, tmp_path, motivo, campos):
    resumo, _ = limpar(con, com_linhas(tmp_path, linha(**campos)), tmp_path)
    assert resumo["descartes"] == {motivo: 1}
    assert resumo["linhas_validas"] == VALIDAS


def test_limites_da_faixa_sao_validos(con, tmp_path):
    minimo, maximo = qualidade.FAIXAS["gasolina"]
    linhas = [
        linha(valor_venda=str(minimo).replace(".", ","), data_coleta="20/01/2025"),
        linha(valor_venda=str(maximo).replace(".", ","), data_coleta="21/01/2025"),
    ]
    resumo, _ = limpar(con, com_linhas(tmp_path, *linhas), tmp_path)
    assert resumo["linhas_validas"] == VALIDAS + 2


def test_duplicata_so_conta_entre_linhas_validas(con, tmp_path):
    csv = com_linhas(
        tmp_path,
        linha(valor_venda="0"),  # inválida: não pode eliminar as seguintes
        linha(valor_venda="6,09"),
        linha(valor_venda="6,09"),
        linha(valor_venda="6,19"),
        linha(data_coleta="21/01/2025"),  # outro dia
        linha(produto="ETANOL", valor_venda="4,09"),  # outro produto
    )
    resumo, destino = limpar(con, csv, tmp_path)

    assert resumo["descartes"] == {"preco_nao_positivo": 1, "duplicata": 2}
    assert resumo["linhas_validas"] == VALIDAS + 3
    assert qualidade.checar_processado(con, destino, "2025-01") == []


def test_a_conta_das_linhas_fecha(con, tmp_path):
    ruins = [linha(**campos) for _, campos in DESCARTES]
    csv = com_linhas(tmp_path, *ruins, linha(), linha(), linha(produto="GASOLINA ADITIVADA"))
    resumo, _ = limpar(con, csv, tmp_path)

    assert resumo["linhas_lidas"] == LIDAS + 14
    assert resumo["fora_do_escopo"] == FORA + 1
    assert resumo["linhas_validas"] == VALIDAS + 1
    assert resumo["descartes"] == {
        "cnpj_invalido": 2,
        "data_invalida": 1,
        "data_fora_do_mes": 1,
        "unidade_invalida": 1,
        "preco_invalido": 2,
        "preco_nao_positivo": 2,
        "preco_fora_da_faixa": 2,
        "duplicata": 1,
    }
    assert resumo["linhas_lidas"] == (
        resumo["fora_do_escopo"] + resumo["linhas_validas"] + sum(resumo["descartes"].values())
    )


def test_agregados(con, tmp_path):
    _, limpo = limpar(con, GASOLINA, tmp_path)
    pasta = tmp_path / "agregados"
    transformar.agregar(con, [limpo], pasta)

    def ler(nome, filtro="produto = 'gasolina'"):
        return con.read_parquet(str(pasta / f"{nome}.parquet")).filter(filtro)

    jan = date(2025, 1, 1)
    # Aurora foi visitada duas vezes (6,19 e 6,29) e pesa uma vez só, com 6,24.
    assert ler("brasil_mes").fetchall() == [(jan, "gasolina", 3, 5.99)]
    assert ler("estado_mes").fetchall() == [
        (jan, "SE", "MG", "gasolina", 2, 6.115),
        (jan, "SE", "SP", "gasolina", 1, 5.89),
    ]
    assert ler("municipio_mes", "produto = 'gasolina' AND uf = 'MG'").fetchall() == [
        (jan, "MG", "BELO HORIZONTE", "gasolina", 2, 6.115)
    ]
    assert ler("bandeira_municipio_mes", "produto = 'gasolina' AND uf = 'MG'").fetchall() == [
        (jan, "MG", "BELO HORIZONTE", "gasolina", "BRANCA", 1, 5.99),
        (jan, "MG", "BELO HORIZONTE", "gasolina", "VIBRA", 1, 6.24),
    ]
    semanal = ler("mg_posto_semana")
    assert semanal.columns == [
        "semana",
        "municipio",
        "revenda",
        "bairro",
        "bandeira",
        "produto",
        "preco",
    ]
    assert semanal.project("semana, bairro, preco").fetchall() == [
        (date(2025, 1, 6), "FUNCIONÁRIOS", 5.99),
        (date(2025, 1, 6), "SANTA EFIGÊNIA", 6.19),
        (date(2025, 1, 13), "SANTA EFIGÊNIA", 6.29),
    ]
