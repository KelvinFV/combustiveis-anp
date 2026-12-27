"""Leitura do manifesto e download dos CSVs da ANP."""

import csv
import hashlib
import re
import time
from dataclasses import dataclass
from pathlib import Path

import requests

GRUPOS = ("gasolina-etanol", "diesel-gnv")
TENTATIVAS = 4


class ErroDownload(RuntimeError):
    pass


@dataclass(frozen=True)
class Fonte:
    mes: str  # AAAA-MM
    grupo: str
    url: str

    @property
    def chave(self) -> str:
        return f"{self.mes}_{self.grupo}"


def ler_manifesto(caminho: Path) -> list[Fonte]:
    with open(caminho, encoding="utf-8-sig", newline="") as arquivo:
        fontes = [
            Fonte(linha["mes"].strip(), linha["grupo"].strip(), linha["url"].strip())
            for linha in csv.DictReader(arquivo)
        ]
    vistas = set()
    for fonte in fontes:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", fonte.mes):
            raise ValueError(f"Mês inválido no manifesto: {fonte.mes!r} (use AAAA-MM)")
        if fonte.grupo not in GRUPOS:
            raise ValueError(f"Grupo inválido no manifesto: {fonte.grupo!r} (use {GRUPOS})")
        if not fonte.url.startswith("https://"):
            raise ValueError(f"URL inválida no manifesto para {fonte.chave}: {fonte.url!r}")
        if fonte.chave in vistas:
            raise ValueError(f"Manifesto repete {fonte.chave}")
        vistas.add(fonte.chave)
    return sorted(fontes, key=lambda f: (f.mes, f.grupo))


def baixar(url: str, destino: Path, tentativas: int = TENTATIVAS, espera: float = 2.0) -> str:
    """Baixa `url` em `destino` e devolve o SHA-256.

    Repete em falha de rede, 429 e 5xx, com espera crescente. Outros erros HTTP
    (link errado no manifesto) falham na hora.
    """
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".part")
    try:
        for tentativa in range(1, tentativas + 1):
            try:
                return _baixar_uma_vez(url, destino, parcial)
            except requests.RequestException as erro:
                resposta = getattr(erro, "response", None)
                status = resposta.status_code if resposta is not None else None
                definitivo = status is not None and status != 429 and status < 500
                if definitivo or tentativa == tentativas:
                    raise ErroDownload(f"Falha ao baixar {url}: {erro}") from erro
                time.sleep(espera * 2 ** (tentativa - 1))
        raise ValueError("tentativas deve ser pelo menos 1")
    finally:
        parcial.unlink(missing_ok=True)


def _baixar_uma_vez(url: str, destino: Path, parcial: Path) -> str:
    resumo = hashlib.sha256()
    with requests.get(url, stream=True, timeout=(10, 60)) as resposta:
        resposta.raise_for_status()
        if "html" in resposta.headers.get("Content-Type", "").lower():
            raise ErroDownload(f"O link devolveu uma página HTML em vez do CSV: {url}")
        with open(parcial, "wb") as arquivo:
            for bloco in resposta.iter_content(1 << 16):
                resumo.update(bloco)
                arquivo.write(bloco)
    parcial.replace(destino)
    return resumo.hexdigest()
