-- Pergunta 2: quais estados e municípios são os mais caros e os mais baratos?
-- Regra: só o último mês; municípios só com 5 postos pesquisados ou mais.
-- Empate de preço divide a posição (rank), separadamente por nível e produto.
WITH ultimo AS (
    SELECT max(mes) AS mes FROM estado_mes
),
locais AS (
    SELECT mes, 'estado' AS nivel, uf, NULL::VARCHAR AS municipio, produto, postos, preco_mediano
    FROM estado_mes
    UNION ALL
    SELECT mes, 'municipio' AS nivel, uf, municipio, produto, postos, preco_mediano
    FROM municipio_mes
    WHERE postos >= 5
)
SELECT
    mes,
    nivel,
    uf,
    municipio,
    produto,
    postos,
    preco_mediano,
    rank() OVER (PARTITION BY nivel, produto ORDER BY preco_mediano DESC) AS posicao_mais_caro,
    rank() OVER (PARTITION BY nivel, produto ORDER BY preco_mediano) AS posicao_mais_barato
FROM locais
JOIN ultimo USING (mes)
ORDER BY nivel, produto, posicao_mais_caro, uf, municipio
