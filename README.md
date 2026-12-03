# Produtividade Agrícola x Clima no Rio Grande do Sul

Pipeline de coleta, tratamento e modelagem de dados públicos para investigar
como fatores climáticos (precipitação, temperatura, geadas) se relacionam
com a produtividade das lavouras nos municípios do RS.

Cobre **soja**, **milho** e **trigo**, cada um com relatório próprio
([`relatorios/RELATORIO.md`](relatorios/RELATORIO.md) ·
[`relatorios/RELATORIO_milho.md`](relatorios/RELATORIO_milho.md) ·
[`relatorios/RELATORIO_trigo.md`](relatorios/RELATORIO_trigo.md)) e uma síntese comparativa
([`relatorios/RELATORIO_multicultura.md`](relatorios/RELATORIO_multicultura.md) · [versão visual](https://claude.ai/code/artifact/4aa00818-9b82-4973-8673-53d673ab0131)).
A estrutura é parametrizada por cultura (`pipeline/culturas.py`, flag `--cultura`); o
roteiro está em [`relatorios/PLANO_EXPANSAO_CULTURAS.md`](relatorios/PLANO_EXPANSAO_CULTURAS.md). O
clima (etapa 2) é coletado uma vez e compartilhado entre as culturas.

Projeto criado como exercício prático de estatística aplicada: partindo de
dados 100% públicos (IBGE/SIDRA e INMET), o pipeline cobre o ciclo completo
— coleta → limpeza → cruzamento espacial → análise exploratória → regressão
→ projeção da safra futura (efeitos fixos + Monte Carlo, com backtesting).

Em andamento: transformar isso num **site público**
([`site/`](site/), Astro + ECharts, consumindo o pipeline via
[`site/build_dados.py`](site/build_dados.py) — dados históricos e previsões
da safra corrente, estadual e municipal). Plano completo em
[`relatorios/PLANO_SITE.md`](relatorios/PLANO_SITE.md); roteiro de deploy no
Cloudflare Pages em [`relatorios/DEPLOY_CLOUDFLARE.md`](relatorios/DEPLOY_CLOUDFLARE.md).

> **Relatório de consolidação** (a projeção, o que o backtest validou, o que não
> funcionou): [`relatorios/RELATORIO.md`](relatorios/RELATORIO.md) · versão visual em
> <https://claude.ai/code/artifact/02ed367d-3074-41af-a7f1-93608c51f6d3>

> **Pendências e pontos de atenção** (o que está em aberto, o que afeta e onde
> está o detalhe): [`relatorios/PENDENCIAS.md`](relatorios/PENDENCIAS.md)

## Pergunta de pesquisa

Quais fatores climáticos explicam a variação de produtividade (kg/ha) de
soja entre municípios do RS e ao longo dos anos?

## Fontes de dados

| Fonte | O que fornece | Nível | Acesso |
|---|---|---|---|
| [SIDRA/IBGE](https://sidra.ibge.gov.br/tabela/1612) (tabela 1612) | Área plantada, colhida, quantidade produzida, rendimento, valor da produção | Município/ano | API REST pública |
| [INMET](https://portal.inmet.gov.br/dadoshistoricos) | Precipitação e temperatura horárias | Estação meteorológica/hora | Download de ZIP anual |
| [kelvins/municipios-brasileiros](https://github.com/kelvins/municipios-brasileiros) | Latitude/longitude de todos os municípios do Brasil | Município | CSV no GitHub |
| NOAA/CPC · NASA POWER · SIDRA/IBGE (tabela 1737) | ONI, umidade de solo e IPCA — todos **testados e fora do modelo** (etapa 6) | Ano | APIs públicas |
| [Emater-RS/Ascar](https://www.emater.tche.br/site/info-agro/informativo_conjuntural.php) | Estimativa de safra estadual (área, produção, rendimento) — validação cruzada dos níveis do SIDRA/PAM, fora do modelo | Estado/ano | Boletim "Informativo Conjuntural" (PDF); sem API, digitado à mão em `dados/emater/` |
| [CONAB](https://www.conab.gov.br/info-agro/safras/serie-historica-das-safras) (Séries Históricas de Grãos por UF) | Área plantada, produtividade e produção (sem área colhida) — segunda validação cruzada dos níveis do SIDRA/PAM, fora do modelo | Estado (UF)/safra | Planilha oficial; sem API, baixada à mão em `dados/conab/<cultura>/` e processada por `coleta_conab.py` |

## Estrutura de pastas

```
pipeline/      scripts do pipeline (só código)
dados/         CSVs de entrada/intermediários (sidra/, clima/, aux/, painel/, emater/, conab/)
resultados/    saídas do pipeline (eda/, modelo/, projecao/, sintese/, validacao/)
relatorios/    relatórios e planos em Markdown
inmet_rs/zips/ cache local dos ZIPs anuais do INMET (gitignored, regenerável)
```

Os scripts em `pipeline/` importam as raízes de `dados/` e `resultados/` de
`pipeline/caminhos.py` — nenhum caminho fica espalhado nos scripts. Rode-os
de dentro de `pipeline/` (`cd pipeline`); os caminhos resolvem a partir daí
independente do diretório de trabalho.

## Estrutura do pipeline

O projeto é dividido em 7 etapas, cada uma com seu próprio script. Um
orquestrador (`pipeline/executar_pipeline.py`) roda tudo em sequência. Os
caminhos abaixo são para `--cultura soja` (padrão); `<c>` = slug da cultura.

```
0. culturas.py            -> configuração por cultura (categoria SIDRA, janelas
                             fenológicas, limiares, conjuntos de features)
1. coleta_sidra_pam.py            -> dados/sidra/<c>_rs_limpo.csv
2. coleta_inmet_rs.py             -> dados/clima/inmet_rs_mensal.csv, inmet_rs_diario.csv   (compartilhado)
3. parear_estacoes_municipios.py  -> dados/clima/pareamento_municipio_estacao.csv (compart.), dados/painel/painel_<c>_clima_rs.csv
4. eda_clima.py                   -> resultados/eda/<c>/*.png
5. modelagem_clima.py             -> resultados/modelo/<c>/*.txt, *.png
6. features_intrasafra.py         -> dados/painel/painel_<c>_clima_features.csv
7. projecao_clima.py              -> resultados/projecao/<c>/*.csv, *.png

opcional (fora do orquestrador):
   coleta_umidade_solo.py         -> dados/clima/nasa_power_umidade_solo.csv  (compartilhado; lido pela etapa 6)
   coleta_clima_nasa_power.py     -> dados/clima/nasa_power_diario.csv  (clima diário NASA POWER nos pontos das estações;
                                     atualizado com poucos dias de atraso -- base para previsão durante a safra.
                                     features_intrasafra.py --fonte nasa_power gera painel_<c>_clima_features_nasa_power.csv)
   sintese_multicultura.py        -> resultados/sintese/*  (consolida soja + milho + trigo; roda após os 3 pipelines)
   validacao_emater.py            -> resultados/validacao/<c>/*  (SIDRA/PAM x Emater-RS/Ascar; lê dados/emater/<c>_rs_emater.csv)
   coleta_conab.py                -> dados/conab/<c>_rs_conab.csv  (lê dados/conab/<c>/{areaPlantadaUF,producaoUF,produtividadeUF}.xls, baixados à mão)
   validacao_conab.py             -> resultados/validacao/<c>/*  (SIDRA/PAM x CONAB; lê dados/conab/<c>_rs_conab.csv)
   validacao_fontes.py            -> resultados/validacao/<c>/*  (SIDRA/PAM x Emater x CONAB combinadas, quando houver ≥2 fontes)
```

Cada etapa lê o arquivo de saída da etapa anterior — por isso a ordem
importa e todos os scripts devem estar na **mesma pasta** (`pipeline/`). Todo
script que depende da cultura aceita `--cultura {soja,milho,trigo}` (padrão
`soja`).

### Etapa 1 — Coleta SIDRA (`coleta_sidra_pam.py`)

Baixa, via API do SIDRA (tabela 1612, Produção Agrícola Municipal), a série
histórica de produção da cultura por município do RS (área plantada, área
colhida, quantidade produzida, rendimento médio e valor da produção), ano a
ano, e consolida num único CSV em formato "largo" (uma linha por município/ano).

- A categoria do produto (C81) vem de `culturas.py`. `--cultura soja` usa 2713.
- Ajuste o período com `--ano-inicio` / `--ano-fim`.
- Gera `<cultura>_rs_bruto.csv` (formato cru da API) e `<cultura>_rs_limpo.csv`
  (pivotado, pronto para análise).

### Etapa 2 — Coleta INMET (`coleta_inmet_rs.py`)

Baixa os ZIPs anuais de dados históricos do INMET, filtra apenas as
estações do RS, separa metadados (lat/lon) dos dados horários, e agrega
em dois níveis por estação:

- **mensal** (`inmet_rs/inmet_rs_mensal.csv`) — precipitação total,
  temperatura média/mín/máx; usado pelas etapas 3–5;
- **diário** (`inmet_rs/inmet_rs_diario.csv`) — chuva do dia, máxima, mínima
  e média; usado pela etapa 6 para índices que só o dado diário revela
  (dias secos consecutivos, dias com máxima > 34 °C, chuva concentrada).

- Ajuste `ANO_INICIO`/`ANO_FIM` no topo do script, ou passe
  `--ano-inicio`/`--ano-fim`.
- **Atenção:** o ZIP de cada ano tem ~100MB (dados do Brasil inteiro);
  a série 2000–2024 são ~2,5GB de download. Teste primeiro com 1–2 anos.
- Os ZIPs baixados ficam em `inmet_rs/zips/` (no `.gitignore`); rodar de
  novo reaproveita o que já está lá. Pode apagar essa pasta depois.
- Também gera um resumo estadual simples (`inmet_rs_anual_estadual.csv`),
  caso você prefira não usar o pareamento por estação.

### Etapa 3 — Pareamento (`parear_estacoes_municipios.py`)

Como os dados de clima são por estação (não por município), este script:

1. Baixa a lista de municípios do RS com coordenadas.
2. Extrai as estações do RS a partir do que foi coletado na etapa 2.
3. Associa cada município à estação meteorológica mais próxima (distância
   haversine).
4. Agrega o clima mensal da estação pareada para **anual** e junta com a
   base de soja por (município, ano).

Gera `pareamento_municipio_estacao.csv` (tabela de referência, útil para
auditoria) e `painel_soja_clima_rs.csv` (o painel final usado nas próximas
etapas).

- **Atenção:** se a distância média de pareamento sair muito alta (o
  script avisa se passar de 150 km), o clima atribuído pode não
  representar bem o município. Isso tende a melhorar com mais estações
  disponíveis na série completa do INMET.

### Etapa 4 — Análise exploratória (`eda_clima.py`)

Roda estatística descritiva, evolução temporal do rendimento, ranking de
municípios, matriz de correlação e scatter plots de rendimento x clima.
Também gera o scatter precipitação x temperatura (estrutura conjunta das
explicativas) e a climatologia mensal do RS — precipitação e temperatura
médias por mês — a partir dos dados mensais brutos do INMET
(`inmet_rs/inmet_rs_mensal.csv`). Termina com um alerta preliminar de
multicolinearidade entre as variáveis climáticas (relevante para a etapa de
modelagem).

Salva 7 gráficos em PNG na pasta `eda_output/<cultura>/`:

| Arquivo | Conteúdo |
|---|---|
| `01_evolucao_temporal.png` | Rendimento médio anual ± 1 dp |
| `02_ranking_municipios.png` | Top municípios por rendimento médio (kg/ha) |
| `02b_ranking_producao.png` | Top municípios por produção total acumulada (t) |
| `03_matriz_correlacao.png` | Matriz de correlação clima x produtividade |
| `04_scatter_clima.png` | Rendimento x precipitação e rendimento x temperatura |
| `05_precip_temp.png` | Precipitação anual x temperatura anual (cor = ano) |
| `06_clima_sazonal.png` | Climatologia mensal: precipitação (barras, faixa P10–P90) e temperatura (linha) |

A climatologia mensal usa apenas o período a partir de
`ANO_INICIO_CLIMATOLOGIA` (padrão 2012), quando o painel de estações do INMET
já é razoavelmente estável, e promedia primeiro por estação-mês para não
deixar estações com mais registros dominarem a média.

### Etapa 5 — Modelagem (`modelagem_clima.py`)

Ajusta dois modelos:

1. **OLS pooled** — regressão linear múltipla simples, com diagnóstico de
   resíduos (normalidade, heterocedasticidade) e VIF formal.
2. **Painel com efeitos fixos por município** — controla por
   características fixas do município (solo, relevo etc.) que o OLS
   pooled não capta. Geralmente a estimativa mais confiável para este
   tipo de dado.

Salva os resumos dos modelos em `.txt` e os gráficos de diagnóstico em
`.png`, na pasta `modelo_output/<cultura>/`.

### Etapa 6 — Features climáticas intra-safra (`features_intrasafra.py`)

O painel base agrega o clima para o **ano civil**, o que perde justamente o que
mais importa para a soja: o *momento* da chuva. Na série do RS, 2021 teve a
**menor** chuva anual e o **segundo maior** rendimento da série; 2023 teve a
**maior** chuva anual até então e um rendimento fraco. 2024 bateu esse recorde
de chuva (superando 2023) mas, ao contrário de 2023, teve rendimento bem acima
da média — porque o que pesa é chuva em jan–fev (floração + enchimento de
grão), não o total do ano: em 2023 essa janela teve um déficit de ~100 mm
frente à média histórica da estação; em 2024, um excedente de ~26 mm.

Este script reconstrói o painel usando **janelas fenológicas**. A safra
reportada pelo SIDRA no ano Y (RS) corresponde a: semeadura out–nov (Y-1),
vegetativo dez (Y-1), floração + grão jan–fev (Y), maturação/colheita mar–abr
(Y). Para cada estação × safra calcula:

- chuva e temperatura por janela (`precip_critico_mm`, `temp_max_critico_c`, …)
  e a anomalia da chuva crítica vs. a média histórica da estação;
- se `inmet_rs/inmet_rs_diario.csv` existir, **índices diários**:
  `dias_secos_decfev_d` (dias com < 1 mm em dez–fev), `dias_calor_decfev_d`
  (dias com máxima > 34 °C em dez–fev), as versões jan–fev (`*_critico_d`),
  `veranico_max_critico_d`, e `precip_ciclo_anom_mm` — desvio da chuva acumulada
  nov–mar em relação à média histórica da estação (negativo = safra mais seca
  que o normal daquele local).

Também baixa da web e adiciona ao painel: o **índice ONI** (El Niño / La Niña,
NOAA/CPC, cache `oni_rs.csv`) como `oni_djf` / `oni_son`; e o **preço real da
soja** (`preco_soja_real` — preço implícito estadual do SIDRA deflacionado pelo
IPCA da tabela 1737, cache `ipca_anual.csv`). E, se
`nasa_power_umidade_solo.csv` existir (gerado por `coleta_umidade_solo.py`,
script opcional), adiciona `umsolo_critico` / `umsolo_ciclo` /
`umsolo_critico_anom` — umidade da zona radicular (NASA POWER).

Entra: `inmet_rs/inmet_rs_mensal.csv` (+ `inmet_rs_diario.csv` e
`nasa_power_umidade_solo.csv` se houver), `pareamento_municipio_estacao.csv`,
`soja_rs_limpo.csv`, ONI e IPCA da web. Sai: `painel_soja_clima_features.csv`.

As contagens de dias (secos, de calor) e a anomalia de chuva do ciclo são
preditores muito mais fortes de rendimento que os agregados mensais
equivalentes — um janeiro com 90 mm em 2 dias e 4 semanas de estiagem "passa"
como mês normal no total mensal, mas não na contagem diária.

**Colunas testadas que NÃO entram no modelo padrão** (ficam no painel para
experimentação):

- **ONI** — como preditor de rendimento piorou o viés do backtest
  (+117 → +151 kg/ha); como condicionante do Monte Carlo (reamostrar anos com
  ENSO parecido ao da safra-alvo) não mudou o erro (MAE ≈ 35 %). ONI e chuva de
  verão no RS têm teleconexão fraca — a seca de 2019/20 foi sob El Niño.
- **Umidade do solo (NASA POWER)** — RMSE/MAE inalterados (648 / 510), viés
  praticamente igual (+117 → +116). Produto do MERRA-2 (~0,5°), alimentado pela
  mesma precipitação que o `deficit_hidrico_ciclo_mm` já resume.
- **Preço real da soja** — num modelo de área de resposta de oferta (Nerlov), a
  elasticidade da área ao preço é ~0,02 (curto prazo) / ~0,08 (longo prazo), e
  o modelo com preço perde do modelo de tendência no backtest (MAPE 13 % → 20 %).
  A área do RS é expansão estrutural de longo prazo, não reage ao preço de um ano.

Depois de janelas mensais, índices diários, déficit não-linear, alvo em log,
ONI, umidade de solo e preço, **o modelo parece no teto do que os dados públicos
gratuitos permitem** para o RS.

### Etapa 7 — Projeção futura (`projecao_clima.py`)

Algoritmo de projeção da safra. Decompõe o **log** do rendimento em

```
log(rendimento_it) = efeito_fixo_municipio_i
                   + tendencia_tecnologica * ano
                   + resposta_ao_clima(features_it)
                   + residuo_it
```

estima os coeficientes por um estimador *within* (efeitos fixos de município,
implementado na mão para ficar transparente e extrapolável) e projeta os
próximos anos por **simulação de Monte Carlo**: para cada ano futuro sorteia N
cenários de clima reamostrando anos históricos completos (preserva a estrutura
espacial e as correlações entre variáveis de clima de um ano real), roda o
modelo em cada cenário aplicando um resíduo reamostrado por município, e agrega
município → estado ponderando pela área colhida projetada. A saída é a
**distribuição** (P10 / P50 / P90) do rendimento e da produção, não um número
único.

A **não-linearidade** vem de duas escolhas, ambas validadas em backtest:

1. **Alvo em log-rendimento** — a resposta ao clima passa a ser *multiplicativa*:
   uma seca tira ~X % da lavoura, escalando com o potencial do município, em vez
   de subtrair sempre os mesmos kg/ha. Corrige a super-previsão sistemática das
   secas (o modelo em nível penalizava pouco os municípios de alto rendimento).
   `--nivel` volta ao alvo aditivo em kg/ha.
2. **Déficit hídrico rectificado** — `deficit_hidrico_ciclo_mm` =
   `max(0, −anomalia da chuva nov–mar)`: só a *falta* de chuva penaliza; chuva
   acima do normal não "credita". Mais o termo `déficit × dias de calor` (seca e
   calor juntos derrubam mais que a soma). Em `derivar_features()`.

Testados e **descartados** (não melhoraram o backtest): spline / potência no
déficit, regressão pela mediana (LAD), e *gradient boosting* nos resíduos — este
último piorou muito o RMSE frente ao modelo com déficit hídrico (hoje 654),
porque árvores não extrapolam para secas mais severas que as vistas no treino,
que é exatamente onde está o valor.

O conjunto de preditores é escolhido automaticamente, na ordem: (1) déficit
hídrico não-linear + contagens de dias secos/de calor em dez–fev, se
`painel_soja_clima_features.csv` tiver as colunas diárias; (2) contagens de dias
jan–fev + chuva por janela; (3) janelas fenológicas só com clima mensal; (4)
clima anual agregado de `painel_soja_clima_rs.csv`.

**Área colhida futura:** tendência log-linear amortecida por município,
ancorada no último valor observado, com a inclinação encolhida para a mediana
estadual (municípios de série curta seguem mais o estado). Como a razão área
colhida / plantada é ~1,00 em toda a série do RS (mesmo em 2012 e 2022 não caiu
de 0,97), não se modela abandono de lavoura. `--area-fixa` volta à premissa
simples de média dos últimos 3 anos.

Um **modelo Nerlove de resposta de oferta ao preço** (`ModeloAreaNerlov`,
`--area-nerlov`) está disponível para culturas com `testar_preco=True` (trigo).
Perde da tendência amortecida no backtest tanto para a soja (elasticidade ~0)
quanto para o trigo (elasticidade real de ~0,52, mas MAPE 49,5 % vs 40,3 % e
viés +12,7 %). No trigo, ainda assim, capta a virada de preço de 2023 melhor
que a tendência para a safra corrente — ver [`relatorios/RELATORIO_trigo.md`](relatorios/RELATORIO_trigo.md) § 4.

Inclui **backtesting walk-forward** de tudo: treina até o ano T, prevê T com o
clima *observado* de T (isola a qualidade do modelo da qualidade do cenário de
clima), e compara o rendimento com dois baselines (persistência e só-tendência)
e com o alvo alternativo (log vs nível), e a área com a premissa de média-3-anos.

```bash
python projecao_clima.py                       # projeta os 3 anos seguintes
python projecao_clima.py --anos 2025 2026      # anos específicos
python projecao_clima.py --n-sim 5000          # mais simulações
python projecao_clima.py --nivel               # modelo aditivo em kg/ha
python projecao_clima.py --area-fixa           # área = média dos últimos 3 anos
python projecao_clima.py --sem-backtest        # pula o backtesting
python projecao_clima.py --painel painel_soja_clima_rs.csv   # força o clima anual
```

Saídas em `projecao_output/<cultura>/`: `projecao_municipio.csv`, `projecao_estadual.csv`,
`backtest_municipal.csv`, `backtest_estadual.csv`, `backtest_area.csv` e os
gráficos `01_projecao_estadual.png` (rendimento, área e produção) e
`02_backtest_estadual.png`.

**Resultado (backtest walk-forward 2017–2024, erro no rendimento municipal):**

| Modelo de rendimento | RMSE (kg/ha) | MAE (kg/ha) | viés (kg/ha) | erro estadual 2021/22 |
|---|---|---|---|---|
| persistência (ano anterior) | 1041 | 868 | +41 | +130 % |
| só-tendência (sem clima) | 923 | 789 | +404 | +108 % |
| clima anual agregado (MVP), aditivo | 998 | 859 | +402 | +125 % |
| janelas fenológicas mensais, aditivo | 797 | 648 | +242 | +58 % |
| contagens de dias diárias, aditivo | 735 | 591 | +229 | +47 % |
| + déficit hídrico não-linear, aditivo | 654 | 525 | +210 | +38 % |
| **+ alvo em log-rendimento (multiplicativo)** | **648** | **510** | **+117** | **+17 %** |

Cada passo é uma melhoria mensurável fora da amostra. Os dois últimos são as
melhorias de não-linearidade: o **déficit hídrico rectificado** (só a falta de
chuva penaliza) cortou o erro da pior safra (2021/22) de +47 % → +38 %; passar
o alvo para **log-rendimento** (resposta multiplicativa) cortou o viés
sistemático quase pela metade (+210 → +117 kg/ha) e a pior safra para +17 %.

R² *within* (no log-rendimento): 0,56. Resíduo típico ~±25 %.

O que ainda resiste: a seca de 2019/20 (erro estadual ~+35 %). Nenhuma forma
funcional testada (spline, potência, LAD, *gradient boosting*) elimina isso — é
provavelmente falta de *feature* (umidade de solo, o quão localizada foi a
seca), não de modelo.

**Projeção de área (backtest walk-forward):**

| Método | MAPE municipal | viés estadual |
|---|---|---|
| média dos últimos 3 anos | 16,5 % | **−5,3 %** (subestima a cada ano) |
| **tendência log-linear amortecida** | **13,4 %** | **+0,6 %** |

A premissa simples subestima a área de forma sistemática (a área plantada no RS
cresce ~3 %/ano); a tendência amortecida elimina esse viés — o que mais importa
para o número de produção, que se acumula em projeções de vários anos à frente.

### Opcional — Validação cruzada com a Emater-RS/Ascar (`validacao_emater.py`)

Confere os **níveis** estaduais do SIDRA/PAM (área, produção, rendimento,
agregados por ano em todo o RS) contra a estimativa de safra independente da
Emater-RS/Ascar. Motivação: a tendência tecnológica do modelo de projeção
(etapa 7) é extrapolada a partir do nível reportado pelo SIDRA — se esse nível
estiver deslocado, a extrapolação erra na mesma direção (ver
[`relatorios/RELATORIO_milho.md`](relatorios/RELATORIO_milho.md) § 4).

A Emater-RS/Ascar não tem API nem planilha para download — publica só via
boletim semanal ("Informativo Conjuntural", PDF) e releases de imprensa, em
nível estadual/regional (não por município). Por isso os números são
**digitados à mão** em `dados/emater/<cultura>_rs_emater.csv` (colunas: `ano`,
`area_plantada_ha`, `area_colhida_ha`, `quantidade_produzida_t`,
`rendimento_kg_ha`, `fonte`, `data_publicacao`, `observacao`; deixe em branco
o que o boletim não informar) a partir dos releases em
[agricultura.rs.gov.br](https://www.agricultura.rs.gov.br) ou
[emater.tche.br](https://www.emater.tche.br/site/info-agro/informativo_conjuntural.php).

```bash
python validacao_emater.py                  # soja (padrão)
python validacao_emater.py --cultura milho
python validacao_emater.py --limiar 15       # limiar de alerta em % (padrão: 10)
```

Saída em `resultados/validacao/<cultura>/`: `sidra_vs_emater.csv` (uma linha
por ano/variável, com os dois valores e a divergência %) e o gráfico
`01_sidra_vs_emater.png`. Se o CSV da cultura ainda não existir, o script
avisa e sai sem erro — não é uma etapa obrigatória do pipeline.

### Opcional — Validação cruzada com a CONAB (`coleta_conab.py` + `validacao_conab.py`)

Segunda fonte independente para a mesma pergunta ("o nível do SIDRA/PAM está
certo?") — mesma motivação da seção anterior. Diferente da Emater, a CONAB
publica as "Séries Históricas de Grãos por UF" em planilha oficial, mas sem
API REST estável: em
[conab.gov.br/info-agro/safras/serie-historica-das-safras](https://www.conab.gov.br/info-agro/safras/serie-historica-das-safras),
filtre o produto desejado ("Soja", "Milho total" — não 1ª/2ª safra separadas —
ou "Trigo") e baixe as 3 planilhas que o site gera (sempre com esse nome:
`areaPlantadaUF.xls`, `producaoUF.xls`, `produtividadeUF.xls`); salve as 3 em
`dados/conab/<cultura>/` (repita para cada cultura, trocando o filtro antes de
baixar de novo). Essa série não tem área colhida (só plantada) — o CSV de
saída deixa essa coluna em branco e a validação ignora essa variável.

```bash
python coleta_conab.py                       # extrai a série do RS para soja (padrão) -> dados/conab/soja_rs_conab.csv
python coleta_conab.py --cultura milho

python validacao_conab.py                    # soja (padrão)
python validacao_conab.py --cultura milho
```

Saída em `resultados/validacao/<cultura>/`: `sidra_vs_conab.csv` e
`02_sidra_vs_conab.png`, no mesmo formato da validação com a Emater. Se as
planilhas da cultura ainda não tiverem sido baixadas, o script avisa e sai
sem erro.

### Opcional — Comparativo combinado das 3 fontes (`validacao_fontes.py`)

Quando SIDRA, Emater-RS/Ascar e CONAB tiverem pelo menos duas fontes de
comparação disponíveis para o mesmo ano, este script junta as três séries num
único CSV/gráfico — útil quando Emater e CONAB divergem entre si, não só do
SIDRA.

```bash
python validacao_fontes.py                  # soja (padrão)
python validacao_fontes.py --cultura milho
```

Saída em `resultados/validacao/<cultura>/`: `sidra_vs_todas_fontes.csv` e
`03_sidra_vs_todas_fontes.png`. Se menos de duas fontes de comparação
estiverem disponíveis para a cultura, o script avisa e sai sem erro.

## Como rodar

### 1. Instalar dependências

```bash
pip install -r pipeline/requirements.txt
# ou, sem o arquivo:
pip install requests pandas matplotlib statsmodels linearmodels numpy --break-system-packages
```

### 2. Rodar o pipeline completo

Todos os comandos abaixo rodam de dentro de `pipeline/`:

```bash
cd pipeline
python executar_pipeline.py                 # soja (padrão)
python executar_pipeline.py --cultura trigo # milho, trigo, ...
python executar_pipeline.py --todas         # todas as culturas de culturas.py
```

O orquestrador roda as 7 etapas em sequência e confere se cada uma gerou
o arquivo de saída esperado antes de seguir para a próxima. Se uma etapa
falhar, o pipeline para e mostra em qual etapa e por quê. A etapa 2 (INMET)
é compartilhada: se `dados/clima/inmet_rs_mensal.csv` já existir, é pulada.

### Adicionar uma cultura

Configure uma nova entrada `Cultura(...)` em [`pipeline/culturas.py`](pipeline/culturas.py)
(categoria do SIDRA, janelas fenológicas, limiares, conjuntos de features) e
adicione-a ao dicionário `CULTURAS`. Nenhum outro arquivo precisa mudar. Ver
[`relatorios/PLANO_EXPANSAO_CULTURAS.md`](relatorios/PLANO_EXPANSAO_CULTURAS.md)
para o roteiro de milho e trigo.

### 3. Opções do orquestrador

```bash
# (dentro de pipeline/)

# Rodar só a partir da etapa 3 (útil se já tiver os dados brutos baixados)
python executar_pipeline.py --a-partir-de 3

# Rodar só até a etapa 4 (parar antes da modelagem)
python executar_pipeline.py --ate 4

# Rodar só as etapas de projeção (6 e 7), com o painel já pareado
python executar_pipeline.py --a-partir-de 6

# Outra cultura, reaproveitando o clima do INMET já baixado
python executar_pipeline.py --cultura milho --a-partir-de 3

# Continuar mesmo se uma etapa falhar (não recomendado em uso normal)
python executar_pipeline.py --continuar-com-erro
```

### 4. Rodando uma etapa isolada

Também dá para rodar qualquer script individualmente (de dentro de
`pipeline/`), desde que o arquivo de entrada dele já exista em `dados/`:

```bash
python coleta_sidra_pam.py --cultura soja
python eda_clima.py --cultura soja
```

### 5. Previsão durante a safra (nowcast)

Durante a safra, a previsão pode usar o clima **já observado** (NASA POWER,
atualizada com poucos dias de atraso) em vez de sortear a safra inteira:

```bash
cd pipeline
python coleta_clima_nasa_power.py --inicio 2026-06-01          # atualiza o diário (mescla no CSV)
for c in soja milho trigo; do python features_intrasafra.py --cultura $c --fonte nasa_power; done
python nowcast.py --cultura soja --backtest   # valida NO MESMO dia do calendário (padrão: dia do último dado)
# após um retreino, refazer os backtests publicados com o MESMO corte de antes
# (soja/milho: --corte-backtest 02-28; trigo: o padrão) -- veja a coluna "corte"
# de resultados/projecao/<c>/nowcast_backtest.csv
python nowcast.py --cultura soja              # safra em curso -> nowcast_estadual.csv / nowcast_municipio.csv
cd ../site && python build_dados.py           # o site passa a mostrar a previsão "atualizada"
```

Quando publicar: o ganho só aparece depois que a janela crítica começou
(soja/milho: a partir de janeiro; trigo: a partir de outubro). Com a janela
crítica completa, o backtest 2013–2024 deu: soja CRPS 19,3 → 9,0 % (erro do P50
24,9 → 12,8 %), milho 23,5 → 17,8 %, trigo 24,2 → 21,1 %. O `build_dados.py` só
publica o ganho se o backtest tiver o mesmo corte (dia do ano) da previsão.
Para tirar a previsão atualizada do site, apague `nowcast_*.csv` da cultura.

### 6. Atualização anual (nova safra no SIDRA/PAM)

O IBGE publica a PAM do ano Y por volta de setembro/outubro de Y+1. Para
incorporar uma safra nova sem baixar de novo os ~2,5 GB do INMET:

```bash
cd pipeline
# clima: só o ano novo, mesclado nos CSVs existentes
python coleta_inmet_rs.py --ano-inicio 2025 --ano-fim 2025 --incremental
# produção: a série inteira é leve (API do SIDRA)
for c in soja milho trigo; do python coleta_sidra_pam.py --cultura $c --ano-fim 2025; done
# pareamento, painel, features, modelo e projeção (etapas 3–7) das 3 culturas
python executar_pipeline.py --todas --a-partir-de 3
# JSON do site
cd ../site && python build_dados.py
```

Os textos do site leem o período de `meta.json` no build e a home escolhe a
safra em curso pela data, então não há ano para trocar à mão no frontend.

### 7. Atualização mensal do LSPA (safra mais recente)

Entre a colheita e a PAM (que sai ~1 ano depois), o site mostra a estimativa
**estadual e provisória** do IBGE para a safra mais recente: o LSPA
(SIDRA 6588), guardado em `dados/lspa/<c>_rs_lspa.csv` por
`pipeline/coleta_lspa.py`.

A rotina `.github/workflows/atualiza-lspa.yml` roda todo **dia 20** (a lógica
fica em `.github/scripts/atualiza_lspa.sh`): busca **todos** os levantamentos
publicados que faltam no histórico (inclusive dois no mesmo mês, se o IBGE
atrasar), valida (valor não numérico ou rendimento implausível = falha, nada
gravado; variação > 25 % ou 2ª safra do milho incompleta = aviso "revisar" no
PR), confere que o site builda e **abre um PR contra `main`** com o resumo. Se
já houver um PR de LSPA aberto, o levantamento novo entra **nesse mesmo PR**
(nunca dois PRs de LSPA brigando pelos mesmos arquivos). Sem levantamento novo,
termina sem PR. Enquanto `main` não tiver a rotina (antes da release), ela não
faz nada. Nunca publica sozinha: o deploy só acontece quando você mescla o PR.
Dependências com versão fixa em `pipeline/requirements-lspa.txt`.

- **Pré-requisito (uma vez):** Settings → Actions → General → marcar
  "Allow GitHub Actions to create and approve pull requests".
- **Rodar à mão:** aba Actions → "Atualiza LSPA (mensal)" → Run workflow;
  ou localmente `cd pipeline && python coleta_lspa.py`. Para testar a rotina
  inteira sem push nem PR: `LSPA_DRY_RUN=1 bash .github/scripts/atualiza_lspa.sh`.
- **Depois de mesclar o PR da rotina**, traga `main` para `staging` antes da
  próxima release: `git checkout staging && git pull && git merge origin/main && git push`.

## Solução de problemas

- **Erro 403 ou de conexão na etapa 1 ou 2**: as APIs do SIDRA e do INMET
  às vezes bloqueiam requisições sem um `User-Agent` de navegador (o
  script do INMET já inclui um por padrão) ou têm instabilidade
  temporária. Tente novamente mais tarde ou teste abrir a URL do erro
  diretamente no navegador para confirmar se o serviço está no ar.
- **Nomes de coluna não batem**: os scripts têm comentários indicando
  onde os nomes de coluna retornados pelas APIs podem variar
  (`df.columns` ajuda a depurar rapidamente). Isso é mais comum na
  etapa 2 (INMET), cujo formato de CSV já mudou algumas vezes no passado.
- **Pareamento com distância muito alta**: normal se a série de estações
  do INMET coletada for curta (poucos anos = poucas estações ativas).
  Rodar a etapa 2 com um intervalo de anos maior tende a aumentar a
  cobertura de estações.
- **`linearmodels` não encontrado**: a etapa 5 pula a regressão em painel
  (mas ainda roda o OLS pooled) se o pacote não estiver instalado.
  Instale com `pip install linearmodels --break-system-packages`.

## Limitações conhecidas

- O clima é atribuído por proximidade geográfica da estação, não por
  interpolação espacial — é uma aproximação razoável, mas não perfeita,
  especialmente em municípios distantes de qualquer estação.
- O modelo não inclui variáveis de manejo (adubação, cultivar, uso de
  irrigação), pragas, ou tipo de solo — todas potencialmente relevantes
  e ausentes aqui por não terem fonte pública facilmente acessível no
  mesmo nível de granularidade.
- A tendência tecnológica (ganho de produtividade por avanço genético/
  técnico ao longo dos anos) é aproximada de forma simples pela variável
  `ano` no OLS pooled; o painel de efeitos fixos por município não
  captura isso diretamente (ele fixa efeitos por município, não por ano
  — para isso seria necessário um painel de efeitos fixos duplos).

## Próximos passos sugeridos

A lista de candidatos "fáceis" acabou: ONI, umidade de solo (MERRA-2), preço e
previsão sazonal (via ENSO) foram todos testados no mesmo backtest e **nenhum
melhorou o modelo** (RMSE 648, viés +117 kg/ha; ver `relatorios/RELATORIO.md` § 4).
O que sobra exige dado pesado ou pago:

- **ERA5-Land** (~9 km, Copernicus CDS, requer cadastro + NetCDF) — umidade de
  solo e balanço hídrico numa grade que talvez resolva a seca localizada de
  2019/20. É o único candidato com chance real de mover o resíduo que resta.
- **NDVI / sensoriamento remoto** (MODIS, Sentinel-2) — mede o estado real da
  lavoura, não uma proxy climática.
- **Previsão sazonal dinâmica** (NMME/ECMWF via CDS) — acrescentaria pouco além
  do ENSO, que já se mostrou fraco; provavelmente não vale o esforço.

Consolidação: [`relatorios/RELATORIO.md`](relatorios/RELATORIO.md) e a versão visual em
<https://claude.ai/code/artifact/02ed367d-3074-41af-a7f1-93608c51f6d3>.

## Licença e fontes dos dados

Este repositório reúne três tipos de conteúdo, cada um com sua regra:

| Conteúdo | Onde | Licença |
|---|---|---|
| Código-fonte | `pipeline/`, `site/`, `.github/` | [MIT](LICENSE): uso, modificação e redistribuição livres, mantendo o aviso de copyright |
| Textos, relatórios e figuras próprios | `relatorios/`, `resultados/`, textos do site | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.pt_BR): uso livre, desde que o projeto seja citado |
| Dados de terceiros | `dados/` | **Não são licenciados por este repositório**: pertencem às fontes abaixo e são redistribuídos aqui só para tornar a análise reproduzível |

Quem reutilizar os dados deve citar a fonte original:

- **IBGE**: Produção Agrícola Municipal (SIDRA, tabela 1612), Levantamento
  Sistemático da Produção Agrícola (LSPA, tabela 6588), IPCA (tabela 1737) e
  malha municipal ([API de Malhas Territoriais](https://servicodados.ibge.gov.br/api/docs/malhas)).
  São dados públicos.
- **CONAB**: Séries Históricas das Safras e Acompanhamento da Safra Brasileira
  de Grãos. São dados públicos.
- **INMET**: dados históricos das estações meteorológicas automáticas. São
  dados públicos.
- **NASA POWER**: "These data were obtained from the NASA Langley Research
  Center (LaRC) POWER Project funded through the NASA Earth Science/Applied
  Science Program."
- **NOAA/CPC**: Oceanic Niño Index (ONI).
- **Emater-RS/Ascar**: boletim "Informativo Conjuntural". Os números foram
  transcritos manualmente dos boletins e devem ser citados como Emater-RS/Ascar.
- **[kelvins/municipios-brasileiros](https://github.com/kelvins/municipios-brasileiros)**:
  coordenadas dos municípios, baixadas pelo pipeline em tempo de execução (não
  são redistribuídas aqui).

Como citar este projeto: *ALGERI, Filipe Serro. Produtividade Agrícola x Clima no
Rio Grande do Sul. 2026. Disponível em:
<https://github.com/filipeAlgeri/produtividade_soja>.*
