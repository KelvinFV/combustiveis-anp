-- Pergunta 1: quanto o preço de cada produto variou por estado no período?
-- Regra: compara o primeiro e o último mês do conjunto todo, iguais para todas as UFs.
-- UF sem preço do produto em um dos dois meses fica fora.
WITH periodo AS (
    SELECT min(mes) AS mes_inicial, max(mes) AS mes_final FROM estado_mes
)
SELECT
    ini.produto,
    ini.uf,
    ini.regiao,
    p.mes_inicial,
    p.mes_final,
    ini.preco_mediano AS preco_inicial,
    fim.preco_mediano AS preco_final,
    round(fim.preco_mediano - ini.preco_mediano, 4) AS variacao_reais,
    round(100 * (fim.preco_mediano - ini.preco_mediano) / ini.preco_mediano, 2) AS variacao_pct
FROM periodo AS p
JOIN estado_mes AS ini ON ini.mes = p.mes_inicial
JOIN estado_mes AS fim
    ON fim.mes = p.mes_final AND fim.uf = ini.uf AND fim.produto = ini.produto
ORDER BY ini.produto, variacao_pct DESC, ini.uf
