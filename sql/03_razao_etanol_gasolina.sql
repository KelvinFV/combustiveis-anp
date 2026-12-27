-- Pergunta 3: em quais estados e meses o etanol custou menos de 70% da gasolina?
-- Regra: razão entre os preços medianos do estado no mês; exatamente 70% não conta como abaixo.
-- A marca compara em DECIMAL (etanol * 10 < gasolina * 7) para não depender de arredondamento;
-- por isso uma razão exibida como 0.7 pode estar marcada como abaixo.
SELECT
    e.mes,
    e.uf,
    e.preco_mediano AS preco_etanol,
    g.preco_mediano AS preco_gasolina,
    round(e.preco_mediano / g.preco_mediano, 4) AS razao,
    e.preco_mediano::DECIMAL(10, 4) * 10 < g.preco_mediano::DECIMAL(10, 4) * 7 AS abaixo_70
FROM estado_mes AS e
JOIN estado_mes AS g ON g.mes = e.mes AND g.uf = e.uf AND g.produto = 'gasolina'
WHERE e.produto = 'etanol'
ORDER BY e.mes, e.uf
