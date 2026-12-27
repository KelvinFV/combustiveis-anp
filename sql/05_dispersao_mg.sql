-- Pergunta 5: qual a diferença entre o posto mais caro e o mais barato na mesma semana em MG?
-- Regra: só município, produto e semana com 5 postos ou mais; a semana começa na segunda-feira.
-- Empate de preço: fica o primeiro posto em ordem alfabética de nome e bairro.
WITH extremos AS (
    SELECT
        semana,
        municipio,
        produto,
        count(*) AS postos,
        min(preco) AS preco_minimo,
        first(revenda ORDER BY preco, revenda, bairro) AS posto_minimo,
        first(bairro ORDER BY preco, revenda, bairro) AS bairro_minimo,
        max(preco) AS preco_maximo,
        first(revenda ORDER BY preco DESC, revenda, bairro) AS posto_maximo,
        first(bairro ORDER BY preco DESC, revenda, bairro) AS bairro_maximo
    FROM mg_posto_semana
    GROUP BY semana, municipio, produto
    HAVING count(*) >= 5
)
SELECT
    *,
    round(preco_maximo - preco_minimo, 4) AS diferenca,
    round(100 * (preco_maximo - preco_minimo) / preco_minimo, 2) AS diferenca_pct
FROM extremos
ORDER BY semana, municipio, produto
