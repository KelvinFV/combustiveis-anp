"""Nomes de exibição de lugares, usados pelo painel e pela exportação para o Power BI."""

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
REGIOES = {
    "N": "Norte",
    "NE": "Nordeste",
    "CO": "Centro-Oeste",
    "SE": "Sudeste",
    "S": "Sul",
}
MINUSCULAS = {"da", "das", "de", "del", "do", "dos"}


def nome_municipio(texto: str) -> str:
    """'SAO JOAO DEL REI' -> 'Sao Joao del Rei'. A ANP não usa acento, e nenhum é inventado."""
    palavras = texto.lower().split()
    return " ".join(p if i and p in MINUSCULAS else p.title() for i, p in enumerate(palavras))
