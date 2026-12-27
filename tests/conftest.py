import io
import ipaddress
import socket
from pathlib import Path

import duckdb
import pytest
import requests

from combustiveis import baixar

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def sem_internet(monkeypatch):
    """Recusa conexões externas. Loopback continua livre (o asyncio do Windows usa)."""

    def local(host) -> bool:
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return host in ("localhost", "", None)

    def proteger(nome):
        original = getattr(socket.socket, nome)

        def conectar(self, endereco):
            if self.family in (socket.AF_INET, socket.AF_INET6) and not local(endereco[0]):
                raise RuntimeError(f"Teste tentou acessar a rede: {endereco}")
            return original(self, endereco)

        monkeypatch.setattr(socket.socket, nome, conectar)

    proteger("connect")
    proteger("connect_ex")
    resolver = socket.getaddrinfo

    def getaddrinfo(host, *args, **kwargs):
        if not local(host):
            raise RuntimeError(f"Teste tentou acessar a rede: {host}")
        return resolver(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.fixture
def con():
    with duckdb.connect() as conexao:
        yield conexao


@pytest.fixture
def esperas(monkeypatch):
    """Troca time.sleep por uma lista com os tempos pedidos."""
    pedidas = []
    monkeypatch.setattr(baixar.time, "sleep", pedidas.append)
    return pedidas


@pytest.fixture
def servidor(monkeypatch, esperas):
    """requests.get simulado.

    `servidor.respostas[url]` é um item ou uma lista consumida a cada chamada; cada item é
    bytes (200), um status HTTP, uma exceção ou uma requests.Response.
    """

    class Servidor:
        def __init__(self):
            self.respostas = {}
            self.chamadas = []

        def get(self, url, **kwargs):
            self.chamadas.append(url)
            item = self.respostas[url]
            if isinstance(item, list):
                item = item.pop(0)
            if isinstance(item, Exception):
                raise item
            if isinstance(item, requests.Response):
                return item
            return resposta(b"", item) if isinstance(item, int) else resposta(item)

    simulado = Servidor()
    monkeypatch.setattr(requests, "get", simulado.get)
    return simulado


def resposta(corpo: bytes, status: int = 200, tipo: str = "text/csv") -> requests.Response:
    r = requests.Response()
    r.status_code = status
    r.headers["Content-Type"] = tipo
    r.raw = io.BytesIO(corpo)
    return r
