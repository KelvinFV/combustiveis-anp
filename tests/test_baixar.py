import hashlib
import io

import pytest
import requests
from conftest import resposta

from combustiveis import baixar

URL = "https://exemplo.test/precos.csv"
CORPO = b"a;b\r\n1;2\r\n"


def test_internet_bloqueada():
    with pytest.raises(RuntimeError, match="acessar a rede"):
        requests.get("https://example.com", timeout=1)


def test_grava_e_devolve_sha256(servidor, tmp_path):
    servidor.respostas[URL] = CORPO
    destino = tmp_path / "raw" / "mes.csv"

    assert baixar.baixar(URL, destino) == hashlib.sha256(CORPO).hexdigest()
    assert destino.read_bytes() == CORPO
    assert list(destino.parent.iterdir()) == [destino]


@pytest.mark.parametrize("falha", [500, 503, 429, requests.ConnectionError("caiu")])
def test_tenta_de_novo_em_falha_passageira(servidor, esperas, tmp_path, falha):
    servidor.respostas[URL] = [falha, falha, CORPO]

    baixar.baixar(URL, tmp_path / "mes.csv")

    assert len(servidor.chamadas) == 3
    assert esperas == [2.0, 4.0]


def test_queda_no_meio_recomeca_do_zero(servidor, tmp_path):
    class Interrompida(requests.Response):
        def iter_content(self, *args):
            yield b"pedaco perdido"
            raise requests.exceptions.ChunkedEncodingError("conexão interrompida")

    interrompida = Interrompida()
    interrompida.status_code = 200
    interrompida.raw = io.BytesIO()
    servidor.respostas[URL] = [interrompida, CORPO]
    destino = tmp_path / "mes.csv"

    assert baixar.baixar(URL, destino) == hashlib.sha256(CORPO).hexdigest()
    assert destino.read_bytes() == CORPO


def test_desiste_depois_do_limite_sem_deixar_arquivo(servidor, esperas, tmp_path):
    servidor.respostas[URL] = 503

    with pytest.raises(baixar.ErroDownload):
        baixar.baixar(URL, tmp_path / "mes.csv", tentativas=3)

    assert len(servidor.chamadas) == 3
    assert len(esperas) == 2
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "definitiva", [404, resposta(b"<html></html>", tipo="text/html; charset=utf-8")]
)
def test_link_errado_falha_na_hora(servidor, esperas, tmp_path, definitiva):
    servidor.respostas[URL] = definitiva

    with pytest.raises(baixar.ErroDownload):
        baixar.baixar(URL, tmp_path / "mes.csv")

    assert len(servidor.chamadas) == 1
    assert esperas == []
    assert list(tmp_path.iterdir()) == []


def test_manifesto_valido_sai_ordenado(tmp_path):
    caminho = tmp_path / "fontes.csv"
    caminho.write_text(
        f"mes,grupo,url\n2025-02,diesel-gnv,{URL}\n 2025-01 ,gasolina-etanol,{URL}\n",
        encoding="utf-8-sig",
    )
    assert [f.chave for f in baixar.ler_manifesto(caminho)] == [
        "2025-01_gasolina-etanol",
        "2025-02_diesel-gnv",
    ]


@pytest.mark.parametrize(
    ("linhas", "mensagem"),
    [
        (f"2025-13,diesel-gnv,{URL}", "Mês inválido"),
        (f"2025-01,querosene,{URL}", "Grupo inválido"),
        ("2025-01,diesel-gnv,http://exemplo.test/a.csv", "URL inválida"),
        (f"2025-01,diesel-gnv,{URL}\n2025-01,diesel-gnv,{URL}?v=2", "repete"),
    ],
)
def test_manifesto_invalido(tmp_path, linhas, mensagem):
    caminho = tmp_path / "fontes.csv"
    caminho.write_text(f"mes,grupo,url\n{linhas}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=mensagem):
        baixar.ler_manifesto(caminho)
