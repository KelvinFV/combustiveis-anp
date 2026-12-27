"""Painel dos preços de combustíveis da ANP. Lê só os Parquets de data/agregados."""

import sys
from pathlib import Path

import altair as alt
import duckdb
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from combustiveis import consultas, transformar  # noqa: E402

PRODUTOS = {"gasolina": "Gasolina comum", "etanol": "Etanol", "diesel_s10": "Diesel S-10"}
BANDEIRAS = {"VIBRA": "Vibra", "IPIRANGA": "Ipiranga", "RAIZEN": "Raízen"}
ESTADOS = {
    "AC": "Acre",
    "AL": "Alagoas",
    "AM": "Amazonas",
    "AP": "Amapá",
    "BA": "Bahia",
    "CE": "Ceará",
    "DF": "Distrito Federal",
    "ES": "Espírito Santo",
    "GO": "Goiás",
    "MA": "Maranhão",
    "MG": "Minas Gerais",
    "MS": "Mato Grosso do Sul",
    "MT": "Mato Grosso",
    "PA": "Pará",
    "PB": "Paraíba",
    "PE": "Pernambuco",
    "PI": "Piauí",
    "PR": "Paraná",
    "RJ": "Rio de Janeiro",
    "RN": "Rio Grande do Norte",
    "RO": "Rondônia",
    "RR": "Roraima",
    "RS": "Rio Grande do Sul",
    "SC": "Santa Catarina",
    "SE": "Sergipe",
    "SP": "São Paulo",
    "TO": "Tocantins",
}
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
MESES_LONGOS = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]
DIAS = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"]
LOCALE = {
    "number": {"decimal": ",", "thousands": ".", "grouping": [3], "currency": ["R$ ", ""]},
    "time": {
        "dateTime": "%d/%m/%Y %H:%M",
        "date": "%d/%m/%Y",
        "time": "%H:%M",
        "periods": ["", ""],
        "days": DIAS,
        "shortDays": [d[:3] for d in DIAS],
        "months": MESES_LONGOS,
        "shortMonths": MESES,
    },
}
FONTE = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis"
CONSULTAS = {
    "variacao": "01_variacao_estado",
    "ranking": "02_ranking_precos",
    "razao": "03_razao_etanol_gasolina",
    "bandeira": "04_diferenca_bandeira",
    "dispersao": "05_dispersao_mg",
}

# Cinza médio: legível sobre o fundo claro e sobre o escuro.
CINZA = "#808080"


# --- Dados ---------------------------------------------------------------------------------


@st.cache_data(show_spinner="Lendo os dados...")
def carregar(versao: float) -> dict[str, pd.DataFrame]:
    """Todas as tabelas do painel. `versao` só serve para refazer o cache após uma carga."""
    con = consultas.conectar()
    dados = {chave: consultas.executar(con, nome).df() for chave, nome in CONSULTAS.items()}
    dados["brasil"] = con.sql("SELECT * FROM brasil_mes ORDER BY mes, produto").df()
    dados["carga"] = con.sql(
        "SELECT min(baixado_em) AS inicio, max(baixado_em) AS fim FROM carga_qualidade"
    ).df()
    for tabela in dados.values():
        if "uf" in tabela:
            tabela["estado"] = tabela["uf"].map(ESTADOS)
        for coluna in tabela.columns.intersection(["municipio", "bairro_minimo", "bairro_maximo"]):
            tabela[coluna] = tabela[coluna].map(nome_proprio, na_action="ignore")
    return dados


def ler_dados() -> dict[str, pd.DataFrame]:
    nomes = (*transformar.AGREGADOS, "carga_qualidade")
    parquets = [consultas.AGREGADOS / f"{nome}.parquet" for nome in nomes]
    if faltam := [p.name for p in parquets if not p.exists()]:
        st.error(
            f"Os dados do painel não foram encontrados em data/agregados: {', '.join(faltam)}. "
            "Para gerá-los, rode `python -m combustiveis atualizar --desde 2024-12`."
        )
        st.stop()
    sqls = [consultas.SQL / f"{nome}.sql" for nome in CONSULTAS.values()]
    try:
        return carregar(max(p.stat().st_mtime for p in [*parquets, *sqls]))
    except (duckdb.Error, OSError) as erro:
        st.error("Não foi possível ler os dados do painel. Rode `python -m combustiveis checar`.")
        st.caption(f"Detalhe técnico: {type(erro).__name__}")
        st.stop()


# --- Textos e números ----------------------------------------------------------------------


def nome_proprio(texto: str) -> str:
    """'SAO JOAO DEL REI' -> 'Sao Joao del Rei'. A ANP publica os nomes sem acento."""
    minusculas = {"da", "das", "de", "del", "do", "dos", "e"}
    palavras = [p if p in minusculas else p.title() for p in texto.lower().split()]
    return " ".join(palavras)


def numero(valor: float, casas: int = 2) -> str:
    return f"{valor:,.{casas}f}".translate(str.maketrans(",.", ".,"))


def reais(valor: float) -> str:
    return f"R$\u00a0{numero(valor)}"


def reais_sinal(valor: float) -> str:
    valor = round(valor, 2)
    return f"{'+' if valor > 0 else '-' if valor < 0 else ''}{reais(abs(valor))}"


def pct(valor: float) -> str:
    return f"{numero(valor, 1)}%"


def pct_sinal(valor: float) -> str:
    return f"{'+' if round(valor, 1) > 0 else ''}{pct(valor)}"


def mes_ano(data: pd.Timestamp) -> str:
    return f"{MESES[data.month - 1]}/{data.year}"


def semana_texto(inicio: pd.Timestamp) -> str:
    return f"{inicio:%d/%m} a {inicio + pd.Timedelta(days=6):%d/%m/%Y}"


def lista(nomes) -> str:
    nomes = list(nomes)
    return nomes[0] if len(nomes) == 1 else f"{', '.join(nomes[:-1])} e {nomes[-1]}"


def extremo(tabela: pd.DataFrame, coluna: str, maior: bool) -> pd.DataFrame:
    """Linhas com o maior (ou menor) valor, incluindo empates."""
    alvo = tabela[coluna].max() if maior else tabela[coluna].min()
    return tabela[tabela[coluna] == alvo]


def escrever(texto: str) -> None:
    """st.markdown em que o R$ não vira fórmula."""
    st.markdown(texto.replace("$", r"\$"))


# --- Peças da página -----------------------------------------------------------------------


def grafico(chart: alt.Chart, descricao: str) -> None:
    chart = chart.configure(locale=LOCALE).configure_view(strokeWidth=0)
    st.altair_chart(chart, width="stretch", alt=descricao)


def tabela(dados: pd.DataFrame, colunas: dict[str, tuple[str, object]]) -> None:
    """`colunas`: nome na consulta -> (título, função que formata o valor ou None)."""
    visivel = dados[list(colunas)].rename(columns={c: t for c, (t, _) in colunas.items()})
    formatos = {titulo: funcao for titulo, funcao in colunas.values() if funcao}
    with st.expander("Ver os dados em tabela"):
        st.dataframe(visivel.style.format(formatos, na_rep="-"), hide_index=True)


def escolher_produto(chave: str) -> str:
    return st.segmented_control(
        "Combustível",
        list(PRODUTOS),
        format_func=PRODUTOS.get,
        default="gasolina",
        required=True,
        key=chave,
    )


def cor_produto(**opcoes) -> alt.Color:
    """Cada produto tem sempre a mesma cor, mesmo quando aparece sozinho."""
    return alt.Color(
        "produto_nome:N", scale=alt.Scale(domain=list(PRODUTOS.values())), title=None, **opcoes
    )


def eixo_mes() -> alt.X:
    return alt.X(
        "mes:T",
        title=None,
        axis=alt.Axis(format="%b/%y", tickCount=6, grid=False, labelOverlap=True),
    )


# --- Páginas -------------------------------------------------------------------------------


def pagina_resumo() -> None:
    st.title("Preços de combustíveis no Brasil")
    escrever(
        "Quanto custam a gasolina comum, o etanol e o diesel S-10 nos postos pesquisados pela "
        "ANP, e como isso muda entre estados, cidades e bandeiras."
    )
    brasil = dados["brasil"].assign(produto_nome=lambda d: d["produto"].map(PRODUTOS))
    primeiro = brasil[brasil["mes"] == inicio].set_index("produto")
    ultimo = brasil[brasil["mes"] == fim].set_index("produto")

    st.subheader(f"Preço mediano por litro em {mes_ano(fim)}")
    for coluna, (produto, nome) in zip(st.columns(3), PRODUTOS.items(), strict=True):
        antes, agora = primeiro.preco_mediano[produto], ultimo.preco_mediano[produto]
        variacao = f"{reais_sinal(agora - antes)} ({pct_sinal(100 * (agora / antes - 1))})"
        coluna.metric(
            nome,
            reais(agora).replace("$", r"\$"),
            variacao.replace("$", r"\$"),
            delta_color="inverse",
            border=True,
        )
    st.caption(f"Variação desde {mes_ano(inicio)}.")

    st.subheader("Mês a mês")
    base = alt.Chart(brasil).encode(
        x=eixo_mes(),
        y=alt.Y(
            "preco_mediano:Q",
            title="R$ por litro",
            scale=alt.Scale(zero=False),
            axis=alt.Axis(format=".2f", tickCount=5),
        ),
        color=cor_produto(legend=alt.Legend(orient="top")),
        tooltip=[
            alt.Tooltip("produto_nome:N", title="Combustível"),
            alt.Tooltip("mes:T", title="Mês", format="%b/%Y"),
            alt.Tooltip("preco_mediano:Q", title="Preço mediano", format="$.2f"),
            alt.Tooltip("postos:Q", title="Postos", format=",d"),
        ],
    )
    pontos = base.mark_circle(size=250, opacity=0)
    finais = base.transform_filter(alt.datum.mes == alt.expr.toDate(fim.isoformat()))
    grafico(
        (
            base.mark_line(strokeWidth=2) + finais.mark_circle(size=70, opacity=1) + pontos
        ).properties(height=340),
        "Linhas com o preço mediano nacional de cada combustível por mês",
    )
    tabela(
        brasil.sort_values(["mes", "produto"], ascending=[False, True]),
        {
            "mes": ("Mês", mes_ano),
            "produto_nome": ("Combustível", None),
            "preco_mediano": ("Preço mediano", reais),
            "postos": ("Postos", lambda v: numero(v, 0)),
        },
    )

    st.subheader("As cinco perguntas, em uma linha cada")
    for pagina, achado in zip(
        paginas[1:],
        [
            achado_variacao("gasolina"),
            achado_ranking("gasolina"),
            achado_razao(),
            achado_bandeira("gasolina"),
            achado_dispersao("Belo Horizonte", "gasolina", ultima_semana_completa()),
        ],
        strict=True,
    ):
        st.page_link(pagina)
        escrever(achado)


def achado_variacao(produto: str) -> str:
    d = dados["variacao"].query("produto == @produto")
    subiu, caiu = (d["variacao_reais"] > 0).sum(), (d["variacao_reais"] < 0).sum()
    iguais = len(d) - subiu - caiu
    estavel = f" (sem mudança em {iguais})" if iguais else ""

    def item(linhas: pd.DataFrame) -> str:
        v = linhas.iloc[0]
        return (
            f"{lista(linhas['estado'])} ({reais_sinal(v['variacao_reais'])}, "
            f"{pct_sinal(v['variacao_pct'])})"
        )

    return (
        f"{PRODUTOS[produto]}, de {mes_ano(inicio)} a {mes_ano(fim)}: o preço mediano subiu em "
        f"**{subiu}** e caiu em **{caiu}** dos {len(d)} estados, contando o DF{estavel}. "
        f"{'Maior alta' if d['variacao_pct'].max() > 0 else 'Menor queda'}: "
        f"{item(extremo(d, 'variacao_pct', True))}. "
        f"{'Maior queda' if d['variacao_pct'].min() < 0 else 'Menor alta'}: "
        f"{item(extremo(d, 'variacao_pct', False))}."
    )


def pagina_variacao() -> None:
    st.title("Quanto o preço mudou em cada estado?")
    produto = escolher_produto("produto_variacao")
    escrever(achado_variacao(produto))
    d = dados["variacao"].query("produto == @produto").copy()
    medida = st.segmented_control(
        "Mostrar a variação em",
        ["variacao_pct", "variacao_reais"],
        format_func={"variacao_pct": "%", "variacao_reais": "R$ por litro"}.get,
        default="variacao_pct",
        required=True,
    )
    em_pct = medida == "variacao_pct"
    d["rotulo"] = d[medida].map(pct_sinal if em_pct else reais_sinal)
    folga = (d[medida].max() - min(d[medida].min(), 0)) * 0.22
    dominio = [
        min(d[medida].min(), 0) - (folga if d[medida].min() < 0 else 0),
        max(d[medida].max(), 0) + folga,
    ]
    base = alt.Chart(d).encode(
        x=alt.X(
            f"{medida}:Q",
            title="Variação (%)" if em_pct else "Variação (R$ por litro)",
            scale=alt.Scale(domain=dominio, nice=False),
            axis=alt.Axis(format=".0f" if em_pct else ".2f", tickCount=5),
        ),
        y=alt.Y(
            "estado:N",
            sort=d.sort_values(medida, ascending=False)["estado"].tolist(),
            title=None,
            axis=alt.Axis(labelLimit=190),
        ),
        tooltip=[
            alt.Tooltip("estado:N", title="Estado"),
            alt.Tooltip("preco_inicial:Q", title=mes_ano(inicio), format="$.2f"),
            alt.Tooltip("preco_final:Q", title=mes_ano(fim), format="$.2f"),
            alt.Tooltip("variacao_reais:Q", title="Variação em R$", format="+.2f"),
            alt.Tooltip("variacao_pct:Q", title="Variação em %", format="+.1f"),
        ],
    )
    barras = base.mark_bar(size=14, cornerRadiusEnd=4).encode(
        color=alt.condition(
            alt.datum[medida] > 0,
            alt.value("#eb6263" if escuro else "#ec4647"),
            alt.value("#338ced" if escuro else "#257de0"),
        )
    )
    positivo = alt.datum[medida] >= 0
    rotulos = base.mark_text(align="left", dx=5, color=TINTA).transform_filter(positivo)
    rotulos_neg = base.mark_text(align="right", dx=-5, color=TINTA).transform_filter(~positivo)
    grafico(
        (barras + rotulos.encode(text="rotulo:N") + rotulos_neg.encode(text="rotulo:N")).properties(
            height=27 * 23
        ),
        "Barras com a variação do preço mediano por estado",
    )
    st.caption("Vermelho: o preço subiu. Azul: o preço caiu.")
    tabela(
        d,
        {
            "estado": ("Estado", None),
            "preco_inicial": (mes_ano(inicio), reais),
            "preco_final": (mes_ano(fim), reais),
            "variacao_reais": ("Variação em R$", reais_sinal),
            "variacao_pct": ("Variação em %", pct_sinal),
        },
    )


def achado_ranking(produto: str) -> str:
    d = dados["ranking"].query("produto == @produto")
    partes = []
    for nivel, titulo in (("estado", "Estados"), ("municipio", "Municípios")):
        n = d[d["nivel"] == nivel]
        # Um estado com 4 postos ou menos não sustenta uma manchete.
        n = n[n["postos"] >= 5]
        if n.empty:
            continue
        nomes = n["estado"] if nivel == "estado" else n["municipio"] + " (" + n["uf"] + ")"
        n = n.assign(nome=nomes)
        textos = []
        for maior in (True, False):
            linhas = extremo(n, "preco_mediano", maior)
            preco = reais(linhas["preco_mediano"].iloc[0])
            quem = lista(linhas["nome"]) if len(linhas) <= 3 else f"{len(linhas)} empatados"
            textos.append(f"{quem}, {preco}")
        partes.append(f"**{titulo}:** mais caro, {textos[0]}; mais barato, {textos[1]}.")
    return f"{PRODUTOS[produto]} em {mes_ano(fim)}. " + " ".join(partes)


def grafico_ranking(d: pd.DataFrame, dominio: list[float], nacional: float, crescente: bool):
    escala = alt.Scale(domain=dominio, nice=False)
    base = alt.Chart(d).encode(
        x=alt.X(
            "preco_mediano:Q",
            title="R$ por litro",
            scale=escala,
            axis=alt.Axis(format=".2f", tickCount=5),
        ),
        y=alt.Y(
            "nome:N",
            sort=d["nome"].tolist(),
            title=None,
            axis=alt.Axis(labelLimit=190, grid=True, ticks=False),
        ),
        tooltip=[
            alt.Tooltip("nome:N", title="Local"),
            alt.Tooltip("preco_mediano:Q", title="Preço mediano", format="$.2f"),
            alt.Tooltip("postos:Q", title="Postos", format=",d"),
            alt.Tooltip(
                "posicao_mais_barato:Q" if crescente else "posicao_mais_caro:Q",
                title="Posição entre os mais baratos" if crescente else "Posição entre os caros",
            ),
        ],
    )
    referencia = (
        alt.Chart(pd.DataFrame({"x": [nacional]}))
        .mark_rule(strokeDash=[6, 4], strokeWidth=1.5, color=CINZA)
        .encode(
            x=alt.X("x:Q", scale=escala),
            tooltip=[alt.Tooltip("x:Q", title="Mediana do Brasil", format="$.2f")],
        )
    )
    # O número fica do lado de fora da linha de referência, para não cruzar com ela.
    numeros = base.encode(text=alt.Text("preco_mediano:Q", format=".2f"))
    acima = alt.datum.preco_mediano >= nacional
    return (
        referencia
        + base.mark_circle(size=110, opacity=1)
        + numeros.mark_text(align="left", dx=9, color=TINTA).transform_filter(acima)
        + numeros.mark_text(align="right", dx=-9, color=TINTA).transform_filter(~acima)
    ).properties(height=max(len(d) * 23, 60) + 40)


def pagina_ranking() -> None:
    st.title("Onde o combustível é mais caro e mais barato?")
    produto = escolher_produto("produto_ranking")
    escrever(achado_ranking(produto))
    nivel = st.segmented_control(
        "Comparar",
        ["estado", "municipio"],
        format_func={"estado": "Estados", "municipio": "Municípios"}.get,
        default="estado",
        required=True,
    )
    d = dados["ranking"].query("produto == @produto and nivel == @nivel").copy()
    d["nome"] = d["estado"] if nivel == "estado" else d["municipio"] + " (" + d["uf"] + ")"
    brasil = dados["brasil"].query("produto == @produto and mes == @fim")
    nacional = brasil["preco_mediano"].iloc[0]
    amplitude = d["preco_mediano"].max() - d["preco_mediano"].min()
    dominio = [
        d["preco_mediano"].min() - amplitude * 0.22,
        d["preco_mediano"].max() + amplitude * 0.22,
    ]
    st.caption(f"Linha tracejada: mediana do Brasil, {reais(nacional)}.".replace("$", r"\$"))

    if nivel == "estado":
        grafico(
            grafico_ranking(d, dominio, nacional, False),
            "Preço mediano por estado, do mais caro ao mais barato",
        )
        if len(poucos := d[d["postos"] < 5]):
            itens = lista(
                f"{e} ({p})" for e, p in zip(poucos["estado"], poucos["postos"], strict=True)
            )
            st.caption(
                f"Menos de 5 postos pesquisados no mês, leia com cautela: {itens}. "
                "O texto acima não considera esses casos."
            )
    else:
        lados = [
            ("Os 10 mais caros", "posicao_mais_caro", False),
            ("Os 10 mais baratos", "posicao_mais_barato", True),
        ]
        for coluna, (titulo, posicao, crescente) in zip(st.columns(2), lados, strict=True):
            ordenado = d.sort_values([posicao, "nome"])
            dez = ordenado.head(10)
            with coluna:
                st.subheader(titulo)
                grafico(grafico_ranking(dez, dominio, nacional, crescente), titulo)
                corte = dez["preco_mediano"].iloc[-1]
                fora = (ordenado["preco_mediano"] == corte).sum() - (
                    dez["preco_mediano"] == corte
                ).sum()
                if fora:
                    st.caption(
                        f"Outros {fora} municípios têm o mesmo preço do último da lista "
                        "e ficaram de fora pela ordem alfabética."
                        if fora > 1
                        else "Outro município tem o mesmo preço do último da lista "
                        "e ficou de fora pela ordem alfabética."
                    )
        st.caption(f"{len(d)} municípios com 5 postos pesquisados ou mais em {mes_ano(fim)}.")
    tabela(
        d,
        {
            "posicao_mais_caro": ("Posição (mais caro)", None),
            "posicao_mais_barato": ("Posição (mais barato)", None),
            "nome": ("Local", None),
            "preco_mediano": ("Preço mediano", reais),
            "postos": ("Postos", lambda v: numero(v, 0)),
        },
    )


def achado_razao() -> str:
    d = dados["razao"]
    agora = d[d["mes"] == fim]
    abaixo = agora[agora["abaixo_70"]].sort_values("razao")
    meses = d.groupby("estado")["abaixo_70"].sum()
    texto = (
        f"Em {mes_ano(fim)}, o etanol custava menos de 70% da gasolina em "
        f"**{len(abaixo)}** de {len(agora)} estados"
    )
    texto += f": {lista(abaixo['estado'])}. " if len(abaixo) else ". "
    if meses.max() > 0:
        campeoes = meses[meses == meses.max()].index
        texto += (
            f"No período todo, quem mais ficou abaixo desse limite foi {lista(campeoes)} "
            f"({meses.max()} de {d['mes'].nunique()} meses)."
        )
    return texto


def pagina_razao() -> None:
    st.title("Quando o etanol custou menos de 70% da gasolina?")
    escrever(achado_razao())
    st.caption(
        "Os 70% são uma regra prática: o carro flex costuma rodar menos por litro com etanol, "
        "então ele tende a compensar abaixo desse limite. O valor exato varia com o veículo."
    )
    d = dados["razao"].copy()
    d["situacao"] = d["abaixo_70"].map({True: "Sim", False: "Não"})
    d["mes_texto"] = [f"{MESES[m.month - 1]}/{m:%y}" for m in d["mes"]]
    resumo = d.groupby("uf").agg(meses=("abaixo_70", "sum"), media=("razao", "mean"))
    ordem = resumo.sort_values(["meses", "media"], ascending=[False, True]).index.tolist()

    st.subheader("Todos os estados")
    st.markdown("**●** marca os meses em que o etanol ficou abaixo de 70% do preço da gasolina.")
    base = alt.Chart(d).encode(
        x=alt.X(
            "mes_texto:O",
            sort=d["mes_texto"].drop_duplicates().tolist(),
            title=None,
            axis=alt.Axis(
                labelAngle=0, labelOverlap="greedy", labelFlush=False, ticks=False, domain=False
            ),
        ),
        y=alt.Y(
            "uf:N",
            sort=ordem,
            title=None,
            axis=alt.Axis(ticks=False, domain=False, labelOverlap=False, labelFlush=False),
        ),
        tooltip=[
            alt.Tooltip("estado:N", title="Estado"),
            alt.Tooltip("mes:T", title="Mês", format="%b/%Y"),
            alt.Tooltip("razao:Q", title="Etanol / gasolina", format=".1%"),
            alt.Tooltip("situacao:N", title="Abaixo de 70%"),
            alt.Tooltip("preco_etanol:Q", title="Etanol", format="$.2f"),
            alt.Tooltip("preco_gasolina:Q", title="Gasolina", format="$.2f"),
        ],
    )
    faixas = ["#338ced", "#383838", "#eb6263"] if escuro else ["#257de0", "#efefef", "#ec4647"]
    celulas = base.mark_rect(stroke=FUNDO, strokeWidth=2).encode(
        color=alt.Color(
            "razao:Q",
            scale=alt.Scale(domain=[0.55, 0.7, 0.85], range=faixas, clamp=True),
            legend=alt.Legend(
                title="Etanol / gasolina",
                orient="top",
                format=".0%",
                values=[0.55, 0.7, 0.85],
                gradientLength=200,
            ),
        )
    )
    marcas = base.mark_circle(size=22, opacity=1, color=MARCA).transform_filter("datum.abaixo_70")
    grafico(
        (celulas + marcas).properties(height=27 * 21),
        "Mapa de calor da razão etanol/gasolina por estado e mês, com ponto abaixo de 70%",
    )
    st.caption(
        "Estados em ordem de quantos meses ficaram abaixo de 70%. "
        "As cores param em 55% e 85%; valores além disso usam a cor da ponta. "
        "Célula vazia: nenhum preço de etanol pesquisado no mês."
    )

    st.subheader("Um estado em detalhe")
    ufs = sorted(ESTADOS, key=ESTADOS.get)
    uf = st.selectbox("Estado", ufs, index=ufs.index("MG"), format_func=ESTADOS.get)
    e = d[d["uf"] == uf]
    escrever(
        f"{ESTADOS[uf]}: abaixo de 70% em **{e['abaixo_70'].sum()}** dos {len(e)} meses com dados. "
        "A linha tracejada marca os 70%."
    )
    escala = alt.Scale(
        domain=[min(e["razao"].min(), 0.7) - 0.02, max(e["razao"].max(), 0.7) + 0.02], nice=False
    )
    linha = alt.Chart(e).encode(
        x=eixo_mes(),
        y=alt.Y(
            "razao:Q",
            title="Etanol / gasolina",
            scale=escala,
            axis=alt.Axis(format=".0%", tickCount=5),
        ),
        tooltip=base.encoding.tooltip,
    )
    limite = alt.Chart(pd.DataFrame({"y": [0.7]})).encode(y=alt.Y("y:Q", scale=escala))
    grafico(
        (
            limite.mark_rule(strokeDash=[6, 4], strokeWidth=1.5, color=CINZA)
            + linha.mark_line(strokeWidth=2)
            + linha.mark_point(size=80, filled=True, opacity=1).encode(
                shape=alt.Shape(
                    "situacao:N",
                    scale=alt.Scale(domain=["Sim", "Não"], range=["circle", "triangle-up"]),
                    title="Abaixo de 70%",
                    legend=alt.Legend(orient="top"),
                )
            )
        ).properties(height=300),
        f"Razão etanol/gasolina por mês em {ESTADOS[uf]}, com o limite de 70%",
    )
    tabela(
        d.sort_values(["mes", "estado"], ascending=[False, True]),
        {
            "mes": ("Mês", mes_ano),
            "estado": ("Estado", None),
            "preco_etanol": ("Etanol", reais),
            "preco_gasolina": ("Gasolina", reais),
            "razao": ("Etanol / gasolina", lambda v: pct(100 * v)),
            "situacao": ("Abaixo de 70%", None),
        },
    )


def diferencas_bandeira(produto: str) -> str:
    d = dados["bandeira"].query("produto == @produto").sort_values("diferenca_mediana")
    pares = zip(d["bandeira"], d["diferenca_mediana"], strict=True)
    return lista(f"{BANDEIRAS[b]} {reais_sinal(v)}" for b, v in pares)


def achado_bandeira(produto: str) -> str:
    return (
        f"{PRODUTOS[produto]}, diferença mediana por litro em relação aos postos de bandeira "
        f"branca do mesmo município: {diferencas_bandeira(produto)}."
    )


def pagina_bandeira() -> None:
    st.title("Quanto a bandeira do posto pesa no preço?")
    escrever(
        "Diferença mediana por litro em relação aos postos de bandeira branca (sem marca de "
        "distribuidora) do mesmo município:\n\n"
        + "\n".join(f"- **{nome}:** {diferencas_bandeira(p)}" for p, nome in PRODUTOS.items())
    )
    d = dados["bandeira"].copy()
    d["produto_nome"] = d["produto"].map(PRODUTOS)
    d["bandeira_nome"] = d["bandeira"].map(BANDEIRAS)
    base = alt.Chart(d).encode(
        y=alt.Y(
            "bandeira_nome:N",
            sort=list(BANDEIRAS.values()),
            title=None,
            scale=alt.Scale(paddingInner=0.25),
            axis=alt.Axis(ticks=False),
        ),
        yOffset=alt.YOffset("produto_nome:N", sort=list(PRODUTOS.values())),
        tooltip=[
            alt.Tooltip("bandeira_nome:N", title="Bandeira"),
            alt.Tooltip("produto_nome:N", title="Combustível"),
            alt.Tooltip("diferenca_mediana:Q", title="Diferença mediana (R$)", format="+.2f"),
            alt.Tooltip("diferenca_p25:Q", title="Um quarto fica abaixo de (R$)", format="+.2f"),
            alt.Tooltip("diferenca_p75:Q", title="Um quarto fica acima de (R$)", format="+.2f"),
            alt.Tooltip("comparacoes:Q", title="Comparações", format=",d"),
            alt.Tooltip("municipios:Q", title="Municípios", format=",d"),
        ],
    )
    eixo = alt.X(
        "diferenca_p25:Q",
        title="Diferença para a bandeira branca (R$ por litro)",
        scale=alt.Scale(
            domain=[min(d["diferenca_p25"].min(), 0) - 0.02, d["diferenca_p75"].max() + 0.02],
            nice=False,
        ),
        axis=alt.Axis(format=".2f", tickCount=5),
    )
    zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(
        strokeDash=[6, 4], strokeWidth=1.5, color=CINZA
    )
    grafico(
        (
            zero.encode(x="x:Q")
            + base.mark_rule(strokeWidth=3, opacity=0.45).encode(
                x=eixo,
                x2="diferenca_p75:Q",
                color=cor_produto(legend=alt.Legend(orient="top", symbolOpacity=1)),
            )
            + base.mark_circle(size=110, opacity=1).encode(
                x="diferenca_mediana:Q", color=cor_produto(legend=alt.Legend(orient="top"))
            )
            + base.mark_text(dy=-12, color=TINTA).encode(
                x="diferenca_mediana:Q", text=alt.Text("diferenca_mediana:Q", format="+.2f")
            )
        ).properties(height=440),
        "Diferença mediana de preço de cada bandeira para a bandeira branca, por combustível",
    )
    st.caption(
        "Ponto e número: diferença mediana. Traço: a metade central das comparações. "
        "Linha tracejada em zero: preço igual ao da bandeira branca. Cada comparação usa o mesmo "
        "município, mês e combustível, com 3 postos ou mais de cada lado. A diferença não prova "
        "que a bandeira seja a causa: localização e serviços também contam."
    )
    tabela(
        d,
        {
            "produto_nome": ("Combustível", None),
            "bandeira_nome": ("Bandeira", None),
            "diferenca_mediana": ("Diferença mediana", reais_sinal),
            "diferenca_p25": ("1º quartil", reais_sinal),
            "diferenca_p75": ("3º quartil", reais_sinal),
            "comparacoes": ("Comparações", lambda v: numero(v, 0)),
            "municipios": ("Municípios", lambda v: numero(v, 0)),
        },
    )


def semana_parcial(semana: pd.Timestamp) -> bool:
    """A semana continua no mês seguinte, que ainda não foi carregado."""
    return semana + pd.Timedelta(days=6) > fim + pd.offsets.MonthEnd(1)


def rotulo_semana(semana: pd.Timestamp) -> str:
    return semana_texto(semana) + (" (parcial)" if semana_parcial(semana) else "")


def ultima_semana_completa() -> pd.Timestamp:
    return max(s for s in dados["dispersao"]["semana"].unique() if not semana_parcial(s))


def achado_dispersao(municipio: str, produto: str, semana: pd.Timestamp) -> str:
    d = dados["dispersao"].query(
        "municipio == @municipio and produto == @produto and semana == @semana"
    )
    if d.empty:
        return f"{municipio} não teve 5 postos pesquisados na semana de {semana_texto(semana)}."
    v = d.iloc[0]
    return (
        f"{municipio}, {PRODUTOS[produto].lower()}, semana de {semana_texto(semana)}: "
        f"**{reais(v['diferenca'])}** por litro ({pct(v['diferenca_pct'])}) separavam o posto "
        f"mais caro do mais barato, entre {v['postos']} pesquisados."
    )


def pagina_dispersao() -> None:
    st.title("Quanto o preço varia entre postos da mesma cidade?")
    st.caption("Só Minas Gerais: semanas e cidades com 5 postos pesquisados ou mais.")
    d = dados["dispersao"]
    cidades = sorted(d["municipio"].unique())
    c1, c2, c3 = st.columns(3)
    with c1:
        municipio = st.selectbox("Cidade", cidades, index=cidades.index("Belo Horizonte"))
    with c2:
        produto = st.selectbox("Combustível", list(PRODUTOS), format_func=PRODUTOS.get)
    local = d.query("municipio == @municipio and produto == @produto")
    if local.empty:
        st.info("Não há semanas com 5 postos pesquisados para essa combinação.")
        return
    semanas = sorted(local["semana"], reverse=True)
    padrao = next((i for i, s in enumerate(semanas) if not semana_parcial(s)), 0)
    with c3:
        semana = st.selectbox(
            "Semana",
            semanas,
            index=padrao,
            format_func=rotulo_semana,
        )

    escrever(achado_dispersao(municipio, produto, semana))
    v = local[local["semana"] == semana].iloc[0]
    for coluna, titulo, lado in zip(
        st.columns(2), ["Mais barato", "Mais caro"], ["minimo", "maximo"], strict=True
    ):
        with coluna.container(border=True):
            st.metric(titulo, reais(v[f"preco_{lado}"]).replace("$", r"\$"))
            st.text(v[f"posto_{lado}"])
            st.caption(f"Bairro: {v[f'bairro_{lado}'] or 'não informado'}")
    st.caption("Em caso de empate no preço, aparece o primeiro posto em ordem alfabética.")

    st.subheader("Do mais barato ao mais caro, semana a semana")
    historico = local.assign(
        produto_nome=PRODUTOS[produto],
        semana_nome=local["semana"].map(rotulo_semana),
        escolhida=local["semana"] == semana,
    )
    grafico(
        alt.Chart(historico)
        .mark_rule(strokeWidth=2)
        .encode(
            x=alt.X(
                "semana:T",
                title=None,
                axis=alt.Axis(format="%b/%y", tickCount=6, grid=False, labelOverlap=True),
            ),
            y=alt.Y(
                "preco_minimo:Q",
                title="R$ por litro",
                scale=alt.Scale(zero=False),
                axis=alt.Axis(format=".2f", tickCount=5),
            ),
            y2="preco_maximo:Q",
            color=cor_produto(legend=None),
            opacity=alt.condition("datum.escolhida", alt.value(1), alt.value(0.45)),
            tooltip=[
                alt.Tooltip("semana_nome:N", title="Semana"),
                alt.Tooltip("preco_minimo:Q", title="Mais barato", format="$.2f"),
                alt.Tooltip("preco_maximo:Q", title="Mais caro", format="$.2f"),
                alt.Tooltip("diferenca:Q", title="Diferença", format="$.2f"),
                alt.Tooltip("postos:Q", title="Postos", format=",d"),
            ],
        )
        .properties(height=300),
        f"Faixa semanal entre o menor e o maior preço em {municipio}",
    )
    st.caption(
        "Cada traço vai do menor ao maior preço da semana; o mais forte é a semana escolhida. "
        "Semanas sem traço não tiveram 5 postos pesquisados. Semana parcial: termina depois do "
        "último mês carregado."
    )
    tabela(
        local.sort_values("semana", ascending=False),
        {
            "semana": ("Semana", rotulo_semana),
            "postos": ("Postos", None),
            "preco_minimo": ("Menor preço", reais),
            "posto_minimo": ("Posto mais barato", None),
            "bairro_minimo": ("Bairro do mais barato", None),
            "preco_maximo": ("Maior preço", reais),
            "posto_maximo": ("Posto mais caro", None),
            "bairro_maximo": ("Bairro do mais caro", None),
            "diferenca": ("Diferença", reais),
            "diferenca_pct": ("Diferença em %", pct),
        },
    )

    st.subheader("A mesma semana nas outras cidades de Minas")
    cidades_semana = d.query("produto == @produto and semana == @semana").assign(
        produto_nome=PRODUTOS[produto]
    )
    base = alt.Chart(cidades_semana).encode(
        x=alt.X(
            "diferenca:Q",
            title="Diferença entre o mais caro e o mais barato (R$ por litro)",
            scale=alt.Scale(
                domain=[0, max(cidades_semana["diferenca"].max(), 0.1) * 1.15], nice=False
            ),
            axis=alt.Axis(format=".2f", tickCount=5),
        ),
        y=alt.Y(
            "municipio:N",
            sort=cidades_semana.sort_values("diferenca", ascending=False)["municipio"].tolist(),
            title=None,
            axis=alt.Axis(labelLimit=190),
        ),
        tooltip=[
            alt.Tooltip("municipio:N", title="Cidade"),
            alt.Tooltip("diferenca:Q", title="Diferença", format="$.2f"),
            alt.Tooltip("preco_minimo:Q", title="Mais barato", format="$.2f"),
            alt.Tooltip("preco_maximo:Q", title="Mais caro", format="$.2f"),
            alt.Tooltip("postos:Q", title="Postos", format=",d"),
        ],
    )
    grafico(
        (
            base.mark_bar(size=14, cornerRadiusEnd=4).encode(
                color=cor_produto(legend=None),
                opacity=alt.condition(
                    alt.datum.municipio == municipio, alt.value(1), alt.value(0.45)
                ),
            )
            + base.mark_text(align="left", dx=5, color=TINTA).encode(
                text=alt.Text("diferenca:Q", format=".2f")
            )
        ).properties(height=len(cidades_semana) * 23 + 40),
        "Diferença entre o posto mais caro e o mais barato por cidade na semana escolhida",
    )
    st.caption(
        f"{len(cidades_semana)} cidades na semana de {semana_texto(semana)}. "
        "Cidades com mais postos pesquisados tendem a mostrar diferenças maiores."
    )


# --- Aplicação -----------------------------------------------------------------------------

st.set_page_config(page_title="Preços de combustíveis no Brasil", layout="centered")

# O Streamlit declara a página em inglês. O navegador então "traduz" o texto que já está em
# português, troca palavras (mediano vira médio) e quebra a tela com NotFoundError: removeChild.
st.html(
    """<script>
    document.documentElement.lang = "pt-BR";
    document.documentElement.translate = false;
    if (!document.querySelector('meta[name="google"]')) {
        const meta = document.createElement("meta");
        meta.name = "google";
        meta.content = "notranslate";
        document.head.append(meta);
    }
    </script>""",
    unsafe_allow_javascript=True,
)

dados = ler_dados()
inicio, fim = dados["brasil"]["mes"].min(), dados["brasil"]["mes"].max()
escuro = st.context.theme.type == "dark"
# Trocar o tema com a página aberta não roda o app de novo. Estes cinzas continuam visíveis
# sobre o outro fundo até a próxima interação.
TINTA = "#9c9c9c" if escuro else "#666666"
MARCA = "#efefef" if escuro else "#191919"
FUNDO = "#191919" if escuro else "#ffffff"

paginas = [
    st.Page(pagina_resumo, title="Resumo", url_path="resumo", default=True),
    st.Page(pagina_variacao, title="1. Variação por estado", url_path="variacao"),
    st.Page(pagina_ranking, title="2. Mais caros e mais baratos", url_path="ranking"),
    st.Page(pagina_razao, title="3. Etanol ou gasolina", url_path="etanol-gasolina"),
    st.Page(pagina_bandeira, title="4. Bandeira do posto", url_path="bandeira"),
    st.Page(pagina_dispersao, title="5. Postos da mesma cidade (MG)", url_path="cidades-mg"),
]
pagina = st.navigation(paginas)

coleta = [f"{d:%d/%m/%Y}" for d in dados["carga"].iloc[0]]
st.caption(
    f"Período: {mes_ano(inicio)} a {mes_ano(fim)}. Fonte: [ANP, Série Histórica de Preços de "
    f"Combustíveis]({FONTE}), dados baixados "
    + (f"em {coleta[1]}." if coleta[0] == coleta[1] else f"de {coleta[0]} a {coleta[1]}.")
)

pagina.run()

st.divider()
st.caption(
    "**Limitações.** A ANP pesquisa uma amostra de municípios e postos, não todos. O preço é o "
    "anunciado na bomba, não o que cada cliente pagou com desconto ou aplicativo. As medianas "
    "são simples: cada posto pesa igual, sem ponderar pelo volume vendido. Os nomes de cidades "
    "aparecem sem acento, como a ANP publica."
)
