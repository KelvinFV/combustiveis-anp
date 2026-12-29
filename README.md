# Preços de combustíveis no Brasil

Painel e pipeline de dados sobre os preços de gasolina comum, etanol e diesel S-10 pesquisados pela ANP em postos de todo o país, de dezembro de 2024 a novembro de 2026.

O painel mostra como os preços variaram em cada estado, onde se paga mais e menos, quando o etanol custou menos de 70% da gasolina, quanto a bandeira do posto pesa no preço e quanto se economiza escolhendo o posto certo em cidades de Minas Gerais.

São duas versões com os mesmos dados: um painel em Streamlit, nas imagens abaixo, e um [painel em Power BI](#painel-no-power-bi).

![Resumo do painel, com o preço mediano de cada combustível e a evolução mês a mês](docs/capturas/resumo.jpg)

![Meses em que o etanol custou menos de 70% da gasolina, por estado](docs/capturas/etanol-gasolina.jpg)

![Posto mais barato e mais caro de Belo Horizonte na mesma semana](docs/capturas/cidades-mg.jpg)

## O que os dados mostram

Todos os preços são medianas entre os postos pesquisados, em R$ por litro.

### 1. Quanto o preço variou por estado?

O diesel S-10 subiu nas 27 unidades da federação. No país, a mediana foi de R$ 6,08 em dez/2024 para R$ 7,25 em nov/2026.

| Produto | Brasil, dez/2024 | Brasil, nov/2026 | UFs com alta | Maior variação | Menor variação |
|---|---|---|---|---|---|
| Gasolina comum | 6,09 | 6,49 | 24 de 27 | MT: +0,74 (+12,2%) | RN: −0,20 (−3,0%) |
| Etanol | 4,22 | 4,42 | 20 de 27 | SE: +0,76 (+17,5%) | AC: −0,42 (−7,9%) |
| Diesel S-10 | 6,08 | 7,25 | 27 de 27 | MA: +1,46 (+24,8%) | AC: +0,30 (+3,9%) |

Consulta: [sql/01_variacao_estado.sql](sql/01_variacao_estado.sql)

### 2. Onde é mais caro e mais barato?

Em nov/2026, Goiatuba (GO) teve o menor preço dos três produtos entre os municípios com pelo menos 5 postos pesquisados.

| Produto | Estado mais caro | Estado mais barato | Município mais caro | Município mais barato |
|---|---|---|---|---|
| Gasolina comum | RR: 7,57 | RS: 6,10 | Parintins (AM): 8,99 | Goiatuba (GO): 5,59 |
| Etanol | AP: 5,59 (só 1 posto) | SP: 4,05 | Caicó (RN): 5,99 | Goiatuba (GO): 3,57 |
| Diesel S-10 | AC: 7,99 | ES: 6,89 | Porto Seguro (BA): 8,74 | Goiatuba (GO): 6,59 |

Consulta: [sql/02_ranking_precos.sql](sql/02_ranking_precos.sql)

### 3. Onde o etanol custou menos de 70% da gasolina?

Mato Grosso do Sul ficou abaixo de 70% nos 24 meses. Em seguida vêm São Paulo (22), Mato Grosso (20), Paraná (18), Goiás (14) e Minas Gerais (12). Dez unidades da federação não ficaram abaixo em nenhum mês. Em nov/2026, 11 das 27 estavam abaixo, e a menor razão era a de Mato Grosso (61,1%).

Os 70% são uma regra prática baseada no rendimento médio do etanol. O ponto de equilíbrio muda de um carro para outro.

Consulta: [sql/03_razao_etanol_gasolina.sql](sql/03_razao_etanol_gasolina.sql)

### 4. Quanto a bandeira pesa no preço?

Dentro do mesmo município e mês, postos Vibra, Ipiranga e Raízen custaram mais que os de bandeira branca, com diferença mediana de R$ 0,10 a R$ 0,18 por litro.

| Bandeira | Gasolina comum | Etanol | Diesel S-10 |
|---|---|---|---|
| Vibra | +0,10 | +0,12 | +0,11 |
| Ipiranga | +0,12 | +0,15 | +0,15 |
| Raízen | +0,15 | +0,18 | +0,11 |

Só entram municípios com pelo menos 3 postos da bandeira e 3 de bandeira branca no mês. Isso não prova que a bandeira causa a diferença: localização e serviços também contam.

Consulta: [sql/04_diferenca_bandeira.sql](sql/04_diferenca_bandeira.sql)

### 5. Quanto varia o preço na mesma cidade e semana?

Em Belo Horizonte, a diferença entre a gasolina mais cara e a mais barata foi de R$ 1,03 por litro na semana mediana, quase o triplo da de Contagem.

| Município | Gasolina comum | Etanol | Diesel S-10 |
|---|---|---|---|
| Belo Horizonte | 1,03 | 0,71 | 0,80 |
| Betim | 0,43 | 0,40 | 0,34 |
| Uberlândia | 0,40 | 0,50 | 0,50 |
| Contagem | 0,35 | 0,34 | 0,34 |

A maior diferença da gasolina em BH foi de R$ 1,45, na semana de 25/05/2026: R$ 5,54 no Padre Eustáquio e R$ 6,99 no Belvedere. O painel mostra o nome e o bairro dos postos e inclui as outras cidades mineiras pesquisadas.

Consulta: [sql/05_dispersao_mg.sql](sql/05_dispersao_mg.sql)

## Painel no Power BI

O relatório tem sete páginas, sobre um modelo estrela com 27 medidas em DAX. As medianas são calculadas a partir do preço de cada posto, e não de medianas prontas.

### Resumo

![Resumo no Power BI: preço atual dos três combustíveis e evolução mês a mês](docs/capturas/powerbi/resumo.jpg)

### Etanol ou gasolina

![Razão entre etanol e gasolina por mês e número de meses abaixo de 70% em cada estado](docs/capturas/powerbi/etanol-gasolina.jpg)

### Bandeira

![Diferença de preço de Ipiranga, Raízen e Vibra para os postos de bandeira branca](docs/capturas/powerbi/bandeira.jpg)

### Minas Gerais

![Diferença entre o posto mais caro e o mais barato por semana e por município de Minas Gerais](docs/capturas/powerbi/minas-gerais.jpg)

<details>
<summary><b>Ver as outras páginas e exemplos com filtros</b></summary>

**Estados: variação da gasolina**

![Variação do preço da gasolina por estado](docs/capturas/powerbi/estados-gasolina.jpg)

**Estados: variação do diesel S-10**

![Variação do preço do diesel S-10 por estado](docs/capturas/powerbi/estados-diesel.jpg)

**Mais caros e mais baratos**

![Preço da gasolina por estado e por município em novembro de 2026](docs/capturas/powerbi/ranking.jpg)

**Resumo filtrado pela região Sudeste**

![Resumo filtrado pela região Sudeste](docs/capturas/powerbi/resumo-sudeste.jpg)

**Minas Gerais filtrado por Belo Horizonte**

![Diferença semanal de preço da gasolina e postos de Belo Horizonte](docs/capturas/powerbi/belo-horizonte.jpg)

**Qualidade dos dados**

![Linhas lidas, válidas, fora do escopo e descartadas por mês](docs/capturas/powerbi/qualidade.jpg)

</details>

### Modelo de dados

Duas tabelas fato (preço por posto e mês no país, e por posto e semana em Minas Gerais) compartilham as dimensões de local, produto, bandeira, posto e calendário.

![Modelo estrela no Power BI, com as tabelas fato, as dimensões e as relações](docs/capturas/powerbi/modelo.jpg)

As medidas estão em [_Medidas.tmdl](powerbi/combustiveis-anp.SemanticModel/definition/tables/_Medidas.tmdl). Para abrir o relatório, veja [Como rodar](#power-bi).

## Arquitetura

```mermaid
flowchart LR
    M[manifesto/fontes.csv] --> B[baixar.py<br/>CSV da ANP]
    B --> T[transformar.py + qualidade.py<br/>SQL no DuckDB]
    T --> P[(data/processado<br/>Parquet por posto<br/>só local)]
    P --> A[(data/agregados<br/>Parquets pequenos<br/>no repositório)]
    A --> S[Streamlit + sql/*.sql]
    P --> E[(data/bi<br/>modelo estrela<br/>no repositório)]
    E --> W[Power BI<br/>projeto .pbip]
```

| Pasta | Conteúdo |
|---|---|
| `src/combustiveis/` | download, transformação, qualidade e linha de comando |
| `sql/` | uma consulta por pergunta |
| `data/agregados/` | dados que o painel lê (cerca de 0,6 MB) |
| `data/bi/` | dados que o Power BI lê (cerca de 1,4 MB) |
| `powerbi/` | projeto do Power BI: modelo, medidas, páginas e tema |
| `manifesto/fontes.csv` | mês, grupo e link de cada arquivo da ANP |
| `tests/` | testes com uma amostra fictícia, sem internet |

## Como rodar

Requer Python 3.11 ou mais recente. O painel funciona logo após a instalação, porque os agregados estão no repositório.

**Windows (PowerShell)**

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
```

**Linux e macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m streamlit run streamlit_app.py
```

Os comandos abaixo usam o Python do ambiente virtual, como acima:

```text
python -m combustiveis atualizar --desde 2024-12   # baixa o que falta e refaz os agregados
python -m combustiveis checar                      # confere a qualidade dos dados
python -m combustiveis exportar-bi                 # grava em data/bi/ os arquivos para o Power BI
python -m pytest                                   # testes
```

Para incluir um mês novo, acrescente os dois links ao manifesto e rode `atualizar`. Num clone novo, a primeira execução precisa recarregar todos os meses. O comando se recusa a publicar agregados com menos meses do que os que já estão no repositório.

### Power BI

Requer o Power BI Desktop, que só existe para Windows. Os dados já estão em `data/bi/`.

1. Abra `powerbi/combustiveis-anp.pbip`.
2. Em **Transformar dados > Editar parâmetros**, troque `PastaDados` pelo caminho completo da pasta `data\bi\` no seu computador, com a barra no final.
3. Clique em **Aplicar alterações** e, se os gráficos continuarem vazios, em **Atualizar**.

## Decisões técnicas

- **DuckDB e Parquet, sem servidor.** O volume (1,67 milhão de linhas lidas) cabe com folga em um computador comum.
- **Pouco disco.** Só os CSVs de um mês ficam no disco por vez, e são apagados após a conversão. Os dados limpos dos 24 meses ocupam cerca de 10 MB.
- **Carga repetível.** Cada arquivo gera um Parquet próprio, que é substituído por inteiro. Rodar duas vezes não duplica dados nem baixa de novo o que já foi processado. O SHA-256 de cada arquivo fica registrado.
- **Mediana, com cada posto contando uma vez por mês.** Um posto visitado quatro vezes não pesa mais que um visitado uma vez, e valores extremos distorcem menos.
- **Bandeiras comparadas dentro do município.** Comparar médias nacionais misturaria o efeito da bandeira com o da região.
- **Codificação detectada em cada arquivo.** A ANP não a documenta. Os arquivos conferidos são UTF-8 com BOM, e Latin-1 também é aceito.

### Qualidade dos dados

| Situação | Linhas |
|---|---|
| Lidas | 1.667.506 |
| Fora do escopo (gasolina aditivada, diesel S-500 e GNV) | 556.318 |
| Descartadas por duplicata (CNPJ + produto + data) | 6 |
| Válidas | 1.111.182 |

Também são verificados CNPJ, data dentro do mês do arquivo, unidade "R$ / litro", preço maior que zero e faixa plausível (gasolina de R$ 3 a 12, etanol de R$ 2 a 10, diesel de R$ 3 a 13). Nenhuma linha falhou nessas regras. As contagens por arquivo estão em `data/agregados/carga_qualidade.parquet`.

## Limitações

- A ANP pesquisa uma amostra de municípios e postos (419 municípios aparecem nestes dados). A amostra muda ao longo do tempo, e parte da variação de um estado pode vir disso.
- Alguns estados têm poucos postos em certos produtos. No etanol do Amapá, é um só em nov/2026.
- O preço é o anunciado pelo posto, não necessariamente o pago, que pode ter desconto de aplicativo ou de forma de pagamento.
- As medianas não são ponderadas por volume vendido e podem diferir das médias publicadas pela ANP.
- Os nomes dos arquivos da ANP mudam de um mês para outro. Por isso, os links ficam num manifesto mantido à mão.

## Fonte

Agência Nacional do Petróleo, Gás Natural e Biocombustíveis (ANP), [Série Histórica de Preços de Combustíveis e de GLP](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis). Arquivos coletados em 27/12/2026.

## Licença

Código sob a licença [MIT](LICENSE).
