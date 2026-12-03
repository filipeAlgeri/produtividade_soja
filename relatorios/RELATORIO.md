# Projeção da Soja Gaúcha — Relatório de Consolidação

> **Versão visual (interativa, com gráficos):**
> https://claude.ai/code/artifact/02ed367d-3074-41af-a7f1-93608c51f6d3

Consolidação do pipeline que transforma dados 100 % públicos (IBGE/SIDRA e INMET)
em uma projeção **probabilística** da safra de soja do Rio Grande do Sul, e do que
se aprendeu construindo o modelo.

| | |
|---|---|
| Cobertura | 2008–2024 · 445 municípios · 5.529 observações município-ano |
| Alvo | rendimento (kg/ha) → produção (t) |
| Método | efeitos fixos por município + simulação de Monte Carlo |
| Validação | backtest walk-forward 2017–2024 |

---

## 1. A projeção

O modelo não devolve um número — devolve uma **distribuição**. A mediana supõe
clima próximo do normal; a faixa P10–P90 abre para os anos de seca, que no RS
chegam a cortar a produção pela metade.

| Safra | Produção mediana | P10–P90 | Rendimento | Área colhida |
|---|---|---|---|---|
| 2025 | **21,4 Mt** | 13,0 – 23,0 Mt | 3.222 kg/ha | 6,66 Mha |
| 2026 | **22,4 Mt** | 13,6 – 24,0 Mt | 3.273 kg/ha | 6,82 Mha |
| 2027 | **23,2 Mt** | 14,1 – 25,1 Mt | 3.320 kg/ha | 6,98 Mha |

Área colhida projetada por tendência log-linear amortecida; rendimento pelo
modelo climático descrito adiante. A faixa vem de 1.000 simulações Monte Carlo.

---

## 2. Como o modelo funciona

O rendimento de cada município e ano é decomposto — em **log**, o que torna a
resposta ao clima *multiplicativa* (uma seca tira uma fração da lavoura, e essa
fração pesa mais onde o potencial é maior):

```
log(rendimento_it) = efeito_fixo_municipio_i
                   + tendencia_tecnologica * ano        (+1,8 %/ano)
                   + resposta_ao_clima(features_it)
                   + residuo_it                         (~ ±25 %)
```

### A parcela do clima é não-linear

Dois detalhes fazem quase todo o trabalho, e os dois foram escolhidos por
*backtest*, não por teoria:

- **Déficit hídrico rectificado** — `máx(0, −anomalia de chuva nov–mar)`. Só a
  *falta* de chuva penaliza; chuva acima do normal não credita. É a
  não-linearidade que captura o colapso do rendimento na cauda seca.
- **Déficit × dias de calor** — seca e calor juntos derrubam mais do que a soma
  dos dois.

As variáveis de clima vêm de **janelas fenológicas** (a safra Y no RS vai de
out/Y-1 a abr/Y) e de **contagens diárias** na janela crítica de dez–fev: número
de dias com < 1 mm de chuva e número de dias com máxima > 34 °C. Um janeiro com
90 mm concentrados em dois dias "passa" como mês normal no total mensal, mas não
na contagem diária.

### Da parcela para a distribuição

Para cada ano futuro, 1.000 simulações Monte Carlo reamostram um ano de clima
histórico inteiro (preservando a estrutura espacial e as correlações reais entre
variáveis), aplicam um resíduo reamostrado por município, e agregam município →
estado ponderando pela área. Produção = rendimento × área ÷ 1000.

---

## 3. O que foi validado

Validação por *walk-forward*: treina até o ano T, prevê T com o clima
**observado** de T — isso isola a qualidade do modelo da qualidade do cenário de
clima. Erro medido no rendimento municipal (kg/ha), contra dois baselines
ingênuos.

| Modelo de rendimento | RMSE | MAE | Viés | Erro estadual 2021/22 |
|---|---|---|---|---|
| Persistência (ano anterior) | 1041 | 868 | +41 | +130 % |
| Só-tendência (sem clima) | 923 | 789 | +404 | +108 % |
| Clima anual agregado — MVP | 998 | 859 | +402 | +125 % |
| Janelas fenológicas mensais | 797 | 648 | +242 | +58 % |
| Contagens de dias diárias | 735 | 591 | +229 | +47 % |
| + déficit hídrico não-linear | 654 | 525 | +210 | +38 % |
| **+ alvo em log-rendimento** | **648** | **510** | **+117** | **+17 %** |

Rendimento médio do RS ≈ 2.700 kg/ha (últimos 10 anos). R² *within* (no
log-rendimento): 0,56.

O salto grande é ir do clima **anual** para o **intra-safra** (998 → 797): 2021
teve a *menor* chuva anual da série e o *segundo maior* rendimento — o total
anual não informa nada por si só (2024, por exemplo, bateu o recorde de chuva
anual e ainda assim teve rendimento bem acima da média). Depois, cada
refinamento — contagens diárias, déficit não-linear, alvo em log — tirou mais
alguns kg/ha e, sobretudo, cortou o **viés**: de +229 para +117 kg/ha.

### Erro na produção estadual, por ano de teste (modelo final)

| 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|
| −7,4 % | +0,5 % | +4,5 % | **+34,5 %** | −5,1 % | **+17,4 %** | −5,0 % | +15,8 % |

Fora de 2019/20 e 2021/22 (as secas de La Niña) e de 2024 (+15,8 %, ainda sem
explicação clara — não é um ano de seca), o erro anual fica abaixo de 8 %.

### Projeção de área colhida

A tendência log-linear amortecida por município bate a premissa simples de
"média dos últimos 3 anos": MAPE 16,5 % → 13,4 %, e elimina o viés estadual de
−5,3 % (a área plantada no RS cresce ~3 %/ano).

### Calibração da faixa P10–P90 (backtest probabilístico)

O backtest acima avalia o **ponto** com o clima observado. A faixa publicada
no site é outra coisa: é o Monte Carlo com clima **sorteado**, feito antes da
safra. `backtest_probabilistico()` (`projecao_clima.py`) refaz essa previsão
para cada safra de 2013 a 2024 (12 anos; treina só com as anteriores) e
verifica se o observado caiu dentro do P10–P90 — o nominal é 8 em 10.

Dois defeitos encontrados e corrigidos no Monte Carlo:

1. **Resíduo sorteado município a município.** Somados ~400 municípios, os
   choques independentes se cancelavam e o choque não-climático do *estado*
   (o ano ruim que atinge todo mundo) sumia da faixa. Agora cada simulação
   sorteia o vetor de resíduos de **um mesmo ano histórico** para todos os
   municípios. Idem para a área: o erro de área passou a ter uma parte comum
   ao estado (`RHO_AREA = 0,75`).
2. **Resíduo dentro da amostra.** O ajuste já "viu" o ano, então o resíduo
   subestima o erro de previsão (e ignora a incerteza dos coeficientes).
   Agora são resíduos **fora da amostra** (*leave-one-year-out*).

| Cultura | Cobertura rend. (antes → depois) | CRPS rend. (% do obs.) | Cobertura produção | CRPS produção |
|---|---|---|---|---|
| Soja | 67 % → 67 % | 22,1 → 21,9 | 67 % → 75 % | 22,5 → 21,8 |
| Milho | 67 % → 67 % | 24,2 → 23,2 | 42 % → 75 % | 26,8 → 22,8 |
| Trigo | **17 %** → 58 % | 31,5 → 27,1 | 25 % → 42 % | 41,7 → 34,0 |

O CRPS (erro da distribuição inteira; menor é melhor) melhora nas seis
combinações. Mas a faixa **continua estreita demais**: no rendimento, 23 das 36
safras testadas caíram dentro (64 %, contra 80 % nominais). As safras perdidas
da soja e do milho são as secas de 2019/20, 2021/22 e 2022/23, todas **abaixo**
do P10 — a cauda de quebra é curta porque o próprio modelo subestima a resposta
a seca severa (ver Limitações) e porque três secas em quatro anos é raro na
janela de cenários. O milho ainda tem viés (PIT médio ~0,31: superestima). O
site passou a mostrar essa contagem por cultura, em vez de só afirmar "80 %".

### Tendência com "joelho" e conferência com a CONAB

A tendência tecnológica linear única (+1,8 %/ano em 2008–2024) não acompanha
o achatamento recente do rendimento: ajustada só em 2016–2024 ela é ~0. Com o
**joelho** (`k_tendencia_recente=6` em `culturas.py`: os últimos 6 anos do
treino ganham inclinação própria; se ela sair negativa, a projeção congela a
tendência no último ano em vez de extrapolar queda):

| | RMSE | Viés | CRPS da faixa |
|---|---|---|---|
| Tendência linear única | 648 | +117 | 22,0 % |
| **Joelho (K=6)** | **633** | **+30** | **20,4 %** |

E nas duas safras que o modelo previu **sem ter visto** e que a CONAB já
estimou (níveis levados à escala do SIDRA pela razão média SIDRA/CONAB de
2015–2024, 0,955):

| Safra | CONAB (equiv. SIDRA) | P50 linear | P50 joelho | Faixa joelho |
|---|---|---|---|---|
| 2024/25 | 2.236 | 3.150 (+41 %) | **2.748 (+23 %)** | 1.773–3.135 ✓ |
| 2025/26 | 2.644 | 3.151 (+19 %) | **2.742 (+4 %)** | 1.791–3.137 ✓ |

Adotado na soja. **No milho o mesmo teste reprovou o joelho** (ver
`RELATORIO_milho.md`) e no trigo ele não ajuda — ficam com a tendência linear.
O site mostra essa conferência em "Previsões que já dá para conferir".

**Atualização (2026-11-26) — conferência com o IBGE.** A PAM 2025 saiu e o
LSPA (estimativa mensal do IBGE) já cobre 2025/26; a conferência passou a usar
a melhor fonte de cada ano (PAM > LSPA > CONAB), sem o ajuste de escala da
CONAB. As previsões continuam as treinadas até 2023/24:

| Safra | Fonte | Colhido | P50 | Faixa P10–P90 | Erro do P50 |
|---|---|---|---|---|---|
| Soja 2024/25 | PAM (oficial) | 2.012 | 2.748 | 1.773–3.135 ✓ | +36,6 % |
| Soja 2025/26 | LSPA (provisória) | 2.734 | 2.742 | 1.791–3.137 ✓ | +0,3 % |
| Milho 2024/25 | PAM | 7.359 | 7.234 | ✓ | −1,7 % |
| Milho 2025/26 | LSPA | 7.728 | 7.567 | ✓ | −2,1 % |
| Trigo 2025 | PAM | 2.948 | 2.708 | ✓ | −8,1 % |
| Trigo 2026 | LSPA (colheita em curso) | 2.647 | 2.732 | ✓ | +3,2 % |

As seis caem dentro da faixa. A soja 2024/25 (seca) ficou bem abaixo do mais
provável — a mesma cauda de quebra curta descrita na calibração. Para o trigo
2026, a previsão atualizada com o clima observado (nowcast) dizia 2.413
(1.682–3.064): também dentro, 8,8 % abaixo do LSPA.

### Previsão durante a safra (nowcast, `pipeline/nowcast.py`)

A projeção sorteia o clima da safra inteira. Durante a safra, cada cenário
passa a ser *clima observado até a data de corte + restante copiado de um ano
histórico*, com as mesmas funções da etapa 6. O INMET não serve (consolida só
no ano seguinte); a fonte é a **NASA POWER** diária nos pontos das estações.

Validação da fonte (mesmos município-safras, backtest 2017–2024, erro na
produção estadual com a safra inteira observada):

| | INMET | Modelo treinado na NASA | NASA traduzida → modelo INMET | Clima sorteado |
|---|---|---|---|---|
| Soja | 10,8 % | 18,6 % | 14,9 % | 35,0 % |
| Milho | 20,5 % | 22,5 % | 22,8 % | 42,4 % |
| Trigo | 17,5 % | 17,3 % | — | — |

Daí os modos: trigo usa o modelo treinado na NASA; soja e milho, o modelo do
INMET com as variáveis da NASA convertidas por regressão **por estação**
(ajustada só com safras anteriores).

Backtest do nowcast (12 safras, 2013–2024, cada uma treinada só com as
anteriores), contra o mesmo Monte Carlo com clima sorteado:

| Cultura (corte) | Erro do P50 | Cobertura P10–P90 | CRPS | Largura da faixa |
|---|---|---|---|---|
| Soja (28/02) | 24,9 → **12,8 %** | 67 → 75 % | 19,3 → **9,0 %** | 50 → 23 % |
| Milho (28/02) | 29,9 → 26,0 % | 58 → 58 % | 23,5 → 17,8 % | 65 → 47 % |
| Trigo (09/11) | 34,3 → 31,1 % | 67 → 75 % | 24,2 → 21,1 % | 76 → 72 % |

Na soja o ganho é grande justamente nas secas (2021/22: +106 % → +14 %). No
trigo a faixa quase não estreita mesmo com a safra inteira observada (corte em
31/12 dá o mesmo resultado): a incerteza que sobra é do modelo (R² *within*
0,34), não do clima. O site publica a previsão atualizada do trigo 2026 (corte
09/11/2026: P50 2.413 kg/ha, faixa 1.682–3.064, contra 2.732 da projeção
climatológica); a de soja e milho fica para quando a janela crítica começar.

### Retreino com a safra 2024/25 (2026-11-26)

Com o clima do INMET de 2025 e 2026 (até out/2026), o modelo passou a treinar
até 2024/25 e projeta a partir de 2025/26.

- **Pareamento estação → município congelado.** O INMET ampliou a rede do RS
  em 2025 (~45 → ~98 estações). Pela regra "estação mais próxima", 250 dos 497
  municípios trocariam para estações sem histórico e sairiam do treino (soja:
  445 → 226 municípios). Agora só entram estações com dado até 2024
  (`ANO_CORTE_ESTACOES`), o que reproduz o pareamento anterior. A rede nova,
  mais densa, é candidata para quando tiver alguns anos de dado.
- **Desempenho** (backtest 2018–2025; antes, 2017–2024): erro na produção
  estadual 9,9 % (antes 10,8 %); a seca de 2024/25, com o clima observado,
  saiu com erro −0 %. Faixa P10–P90 (2013–2025): 9 de 13. O joelho K=6 segue
  melhor que a tendência linear (viés +54 × +176 kg/ha).
- **Previsão de 2025/26 × LSPA (fora da amostra):** 2.597 × 2.734 kg/ha
  (−5,0 %), dentro da faixa.
- **As projeções antigas são arquivadas** (`resultados/projecao/<c>/vintages/`)
  antes de cada retreino: a conferência de cada safra usa a previsão mais
  recente feita sem ver o resultado — a 2024/25 continua conferida com a
  previsão do modelo treinado até 2023/24.

### Dias sem registro no INMET (2026-12-02)

A chuva mensal do INMET é a soma das horas com registro: hora ou dia sem
dado contava como **zero**. Até 2024 o efeito era pequeno, mas o INMET tem
falhas grandes em ago–out e dez/2025 e em jan–jul/2026. Na janela crítica
do trigo 2025 (set–out), as estações com falha registravam 79 mm (mediana),
contra 345 mm nas completas, o que parecia uma seca na floração.

- **Regra nova** (`features_intrasafra.py`, `FRACAO_MIN_DIAS = 0,9`): um mês
  só entra nas variáveis se tiver chuva válida em ≥ 90 % dos dias. Janela com
  mês faltando fica vazia, em vez de virar uma soma parcial. Os índices
  diários exigem os mesmos 90 % (antes, 45 de ~60 dias na janela crítica). O
  total anual do painel da etapa 3 só sai com os 12 meses completos. Com a
  regra, saem ~19 % dos meses-estação, também em anos antigos (2014–2022:
  10–26 % ao ano).
- **Ano sem cobertura sai do modelo** (`projecao_clima.py`,
  `FRACAO_MIN_PRODUCAO_ANO = 0,25`): sai o ano em que os municípios com clima
  completo somam < 25 % da produção. Só o **trigo 2025** cai (0 %: nenhum
  município com a janela crítica e a colheita completas). O corte é baixo de
  propósito: 2021 e 2022 ficam com 40–50 % da produção, mas centenas de
  municípios, e 50 % tirava a seca de 2022 do milho. A projeção continua
  partindo do último ano com dado oficial (2025 → projeta 2026), e a área
  projetada parte da última área oficial, mesmo de um ano fora do modelo.
- **Efeito** (antes → depois):

  | | Soja | Milho | Trigo |
  |---|---|---|---|
  | Erro na produção estadual (backtest) | 9,9 → 10,5 % | 22,3 → 19,1 % | 10,3 → 10,4 % (2018–2024) |
  | CRPS da produção | 19,5 → 18,3 % | 21,6 → 21,6 % | 32,3 → 33,5 % |
  | Nowcast, CRPS (soja/milho corte 28/02; trigo 23/11) | 8,4 → 7,9 % | 17,3 → 17,7 % | 19,8 → 19,8 % |
  | Projeção 2026, P50 (kg/ha) | 2.597 → 2.616 | 7.611 → 7.686 | 2.687 → 2.813 |
  | Prob. de quebra ≥ 20 % em 2026 | 25 → 22 % | 20 → 14 % | 13 → 7 % |

  No trigo, a probabilidade de quebra caiu porque a falsa seca de 2025 deixou
  de ser um dos climas sorteados. O nowcast do trigo 2026 não muda: ele usa
  só a NASA POWER.
- **O site** (`site/build_dados.py`) aplica a mesma regra à série anual de
  clima: só estações-ano com ≥ 90 % dos dias. Antes, 2025 aparecia com
  ~900 mm; agora são ~1.570 mm (19 estações). O ano corrente aparece como
  parcial.

---

## 4. O que não funcionou

Todas foram testadas no mesmo backtest e **descartadas**. As colunas de dados
ficam no painel para experimentação — o modelo padrão não as usa.

*No modelo de rendimento:*

| Tentativa | Veredito | Por quê |
|---|---|---|
| Índice ENSO / ONI | viés +117 → +151 | Como preditor, piora o viés; como condicionante do Monte Carlo, não muda o erro. A teleconexão ENSO → chuva de verão no RS é fraca — a seca de 2019/20 foi sob El Niño (ONI +0,7). |
| Umidade de solo (NASA POWER / MERRA-2) | RMSE 648 → 649 | Produto de modelo alimentado pela mesma precipitação que o déficit hídrico já resume; grade ~0,5° não resolve a seca localizada de 2019/20. |
| Gradient boosting nos resíduos | RMSE bem acima do modelo com déficit hídrico (hoje 654) | Árvores não extrapolam para secas mais severas que as vistas no treino — que é exatamente onde está o valor de uma projeção. |
| Spline / potência no déficit | RMSE inalterado | A retificação simples já captura a curvatura relevante. |
| Regressão pela mediana (LAD) | RMSE pior que o modelo com déficit hídrico (hoje 654) | Ao ignorar a magnitude dos grandes erros de seca, ajusta melhor os anos normais e piora os anos ruins. |

*No modelo de área:*

| Tentativa | Veredito | Por quê |
|---|---|---|
| Resposta de oferta ao preço (Nerlov) | MAPE 13,4 % → 19,6 % | Elasticidade da área ao preço real da soja é ~0,02 (curto prazo) / ~0,08 (longo prazo) no estado. A área do RS é expansão estrutural de longo prazo, com custos afundados; não reage ao preço de um ano. O termo de preço faz o modelo prever um surto de área em 2021/22 (rally de preço) que não aconteceu. |

*No cenário Monte Carlo:*

| Tentativa | Veredito | Por quê |
|---|---|---|
| Previsão sazonal (via ENSO) | MAE estadual 35 % → 35–36 % | Condicionar a reamostragem de anos de clima ao estado ENSO esperado da safra (`oni_son`, conhecido em setembro — o sinal que uma previsão sazonal traria para o RS) não melhora nada. A previsibilidade sazonal do verão gaúcho é dominada pelo ENSO, e o ENSO já se mostrou fraco aqui; 2019/20 (o erro que importa) foi sob El Niño. Uma previsão dinâmica (NMME/ECMWF) acrescentaria pouco além disso — e exige NetCDF / cadastro. |

**O padrão comum:** depois de janelas mensais, índices diários, déficit
não-linear, alvo em log, ONI, umidade de solo, preço e previsão sazonal, o
modelo parece **no teto do que os dados públicos gratuitos permitem** para o RS.

---

## 5. Limitações

- **A seca de 2019/20 ainda é subestimada** (erro estadual ~+35 %). É o resíduo
  que nenhuma feature nem forma funcional testada resolveu.
- **Clima por proximidade de estação**, não por interpolação espacial —
  municípios distantes de qualquer estação herdam um clima aproximado.
- **Sem variáveis de manejo** (cultivar, adubação, irrigação), pragas ou tipo de
  solo — sem fonte pública no mesmo nível de granularidade.
- **Área projetada por tendência**, não por resposta a preço — o preço foi
  testado (seção 4) e não ajuda; a expansão da área é estrutural.
- **Cenário de clima é climatologia** — a projeção reamostra anos históricos
  uniformemente. Condicionar à previsão sazonal (via ENSO) foi testado e não
  ajuda (seção 4).

---

## 6. Fontes de dados

| Fonte | O que fornece | Acesso |
|---|---|---|
| SIDRA / IBGE — tabela 1612 | Área, produção, rendimento e valor da produção de soja por município/ano | API REST · 2000–2024 |
| INMET — dados históricos | Precipitação e temperatura horárias; agregadas a mensal e diário por estação | ZIP anual · 45 estações RS |
| NOAA / CPC — ONI | Índice El Niño – La Niña por trimestre (testado, fora do modelo) | ASCII |
| NASA POWER | Umidade do solo mensal — MERRA-2 (testado, fora do modelo) | API JSON, sem auth |
| SIDRA / IBGE — tabela 1737 | IPCA (deflator para o preço real da soja; testado, fora do modelo) | API REST |
| kelvins/municipios-brasileiros | Coordenadas dos municípios para o pareamento com estações | CSV no GitHub |

---

## 7. Próximos passos

A lista de candidatos "fáceis" acabou — ENSO, umidade de solo (MERRA-2), preço
e previsão sazonal foram todos testados e nenhum ajudou. O que sobra exige dado
pesado, pago, ou fora do escopo de um exercício de dados públicos:

- **ERA5-Land** (~9 km, Copernicus CDS, requer cadastro + NetCDF) — umidade de
  solo e balanço hídrico numa grade que talvez resolva a seca localizada de
  2019/20. É o único candidato com chance real de mover o resíduo que resta.
- **NDVI / sensoriamento remoto** (MODIS, Sentinel-2) — mede o estado real da
  lavoura, não uma proxy climática.
- **Previsão sazonal dinâmica** (NMME/ECMWF via CDS) — acrescentaria pouco
  além do ENSO, que já se mostrou fraco; provavelmente não vale o esforço.

O **preço** (real, deflacionado por IPCA) já está no painel (`preco_soja_real`),
para quem quiser experimentar; o modelo de área de resposta de oferta perde do
modelo de tendência no backtest.

### Ideias anotadas, não implementadas — usar a CONAB na projeção

A validação cruzada SIDRA x CONAB (`pipeline/validacao_conab.py`) já existe;
duas formas de a CONAB também alimentar a *projeção* (`pipeline/projecao_clima.py`)
foram discutidas e ficam registradas para quando fizer sentido priorizar:

1. **CONAB como baseline extra no backtest** — hoje `backtest()`
   (`projecao_clima.py:465`) compara `modelo`/`so_tend`/`persist` no erro de
   produção estadual por ano-teste. Daria pra acrescentar uma linha `conab`
   usando o valor que a própria CONAB estimou para aquele ano
   (`cultura.path_conab`), como referência de "quanto perdemos para uma
   estimativa profissional com informação de campo". Não é um backtest no
   mesmo sentido dos outros três métodos (a CONAB usa informação da safra em
   curso, não só histórico), então é mais calibração de expectativa do que
   teste de acerto.
2. **Área da safra corrente ancorada na CONAB** — `projetar_area()`
   (`projecao_clima.py:227`) extrapola tendência mesmo para o ano em curso,
   quando a CONAB já tem o levantamento real de intenção de plantio para essa
   safra. Daria pra reescalar as previsões municipais do ano em questão para
   que o total estadual bata com `dados/conab/{cultura}_rs_conab.csv`
   (convertendo área plantada -> colhida pela razão histórica ~0,97–1,00).
   Só vale para o(s) ano(s) que a CONAB já cobre; não dá pra testar
   retroativamente no `backtest_area` (não há boletins antigos arquivados) —
   só validar ano a ano daqui pra frente, à medida que o SIDRA fechar cada
   safra.
