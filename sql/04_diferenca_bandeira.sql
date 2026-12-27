-- Pergunta 4: quanto cada bandeira custa a mais ou a menos que os postos de bandeira branca?
-- Regra: preço mediano da bandeira menos o da branca (R$/litro) no mesmo município, mês e
-- produto, só com 3 postos ou mais de cada lado. Cada par município-mês tem o mesmo peso.
WITH pares AS (
    SELECT
        b.produto,
        b.bandeira,
        b.uf,
        b.municipio,
        b.preco_mediano - branca.preco_mediano AS diferenca
    FROM bandeira_municipio_mes AS b
    JOIN bandeira_municipio_mes AS branca
        ON branca.mes = b.mes
        AND branca.uf = b.uf
        AND branca.municipio = b.municipio
        AND branca.produto = b.produto
        AND branca.bandeira = 'BRANCA'
    WHERE b.bandeira IN ('VIBRA', 'IPIRANGA', 'RAIZEN')
        AND b.postos >= 3
        AND branca.postos >= 3
)
SELECT
    produto,
    bandeira,
    count(*) AS comparacoes,
    count(DISTINCT (uf, municipio)) AS municipios,
    round(median(diferenca), 4) AS diferenca_mediana,
    round(quantile_cont(diferenca, 0.25), 4) AS diferenca_p25,
    round(quantile_cont(diferenca, 0.75), 4) AS diferenca_p75
FROM pares
GROUP BY produto, bandeira
ORDER BY produto, bandeira
