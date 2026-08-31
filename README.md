# Produtividade de Soja x Clima no Rio Grande do Sul

Pipeline de coleta, tratamento e modelagem de dados públicos para investigar
como fatores climáticos (precipitação, temperatura, geadas) se relacionam
com a produtividade de soja nos municípios do RS.

Projeto criado como exercício prático de estatística aplicada: partindo de
dados 100% públicos (IBGE/SIDRA e INMET), o pipeline cobre o ciclo completo
— coleta → limpeza → cruzamento espacial → análise exploratória → regressão
→ projeção da safra futura (efeitos fixos + Monte Carlo, com backtesting).

## Pergunta de pesquisa

Quais fatores climáticos explicam a variação de produtividade (kg/ha) de
soja entre municípios do RS e ao longo dos anos?

## Fontes de dados

| Fonte | O que fornece | Nível | Acesso |
|---|---|---|---|
| [SIDRA/IBGE](https://sidra.ibge.gov.br/tabela/1612) (tabela 1612) | Área plantada, colhida, quantidade produzida, rendimento, valor da produção | Município/ano | API REST pública |
| [INMET](https://portal.inmet.gov.br/dadoshistoricos) | Precipitação e temperatura horárias | Estação meteorológica/hora | Download de ZIP anual |
| [kelvins/municipios-brasileiros](https://github.com/kelvins/municipios-brasileiros) | Latitude/longitude de todos os municípios do Brasil | Município | CSV no GitHub |

## Estrutura do pipeline

O projeto é dividido em 7 etapas, cada uma com seu próprio script. Um
orquestrador (`executar_pipeline.py`) roda tudo em sequência.

```
1. coleta_soja_sidra.py            -> soja_rs_limpo.csv
2. coleta_inmet_rs.py               -> inmet_rs/inmet_rs_mensal.csv
3. parear_estacoes_municipios.py    -> painel_soja_clima_rs.csv
4. eda_soja_clima.py                -> eda_output/*.png
5. modelagem_soja_clima.py          -> modelo_output/*.txt, modelo_output/*.png
6. features_intrasafra.py           -> painel_soja_clima_features.csv
7. projecao_soja_clima.py           -> projecao_output/*.csv, projecao_output/*.png
```

Cada etapa lê o arquivo de saída da etapa anterior — por isso a ordem
importa e todos os scripts devem estar na **mesma pasta**.

### Etapa 1 — Coleta SIDRA (`coleta_soja_sidra.py`)

Baixa, via API do SIDRA, a série histórica de produção de soja por
município do RS (área plantada, área colhida, quantidade produzida,
rendimento médio e valor da produção), ano a ano, e consolida num único
CSV em formato "largo" (uma linha por município/ano).

- Ajuste `ANO_INICIO` e `ANO_FIM` no topo do script para mudar o período.
- Gera dois arquivos: `soja_rs_bruto.csv` (formato cru da API) e
  `soja_rs_limpo.csv` (pivotado, pronto para análise).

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
  a série 2000–2023 são ~2,4GB de download. Teste primeiro com 1–2 anos.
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

### Etapa 4 — Análise exploratória (`eda_soja_clima.py`)

Roda estatística descritiva, evolução temporal do rendimento, ranking de
municípios, matriz de correlação e scatter plots de rendimento x clima.
Também gera o scatter precipitação x temperatura (estrutura conjunta das
explicativas) e a climatologia mensal do RS — precipitação e temperatura
médias por mês — a partir dos dados mensais brutos do INMET
(`inmet_rs/inmet_rs_mensal.csv`). Termina com um alerta preliminar de
multicolinearidade entre as variáveis climáticas (relevante para a etapa de
modelagem).

Salva 7 gráficos em PNG na pasta `eda_output/`:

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

### Etapa 5 — Modelagem (`modelagem_soja_clima.py`)

Ajusta dois modelos:

1. **OLS pooled** — regressão linear múltipla simples, com diagnóstico de
   resíduos (normalidade, heterocedasticidade) e VIF formal.
2. **Painel com efeitos fixos por município** — controla por
   características fixas do município (solo, relevo etc.) que o OLS
   pooled não capta. Geralmente a estimativa mais confiável para este
   tipo de dado.

Salva os resumos dos modelos em `.txt` e os gráficos de diagnóstico em
`.png`, na pasta `modelo_output/`.

### Etapa 6 — Features climáticas intra-safra (`features_intrasafra.py`)

O painel base agrega o clima para o **ano civil**, o que perde justamente o que
mais importa para a soja: o *momento* da chuva. Na série do RS, 2021 teve a
**menor** chuva anual e o **maior** rendimento; 2023 teve a **maior** chuva e um
rendimento fraco — porque o que pesa é chuva em jan–fev (floração + enchimento
de grão), não o total do ano.

Este script reconstrói o painel usando **janelas fenológicas**. A safra
reportada pelo SIDRA no ano Y (RS) corresponde a: semeadura out–nov (Y-1),
vegetativo dez (Y-1), floração + grão jan–fev (Y), maturação/colheita mar–abr
(Y). Para cada estação × safra calcula:

- chuva e temperatura por janela (`precip_critico_mm`, `temp_max_critico_c`, …)
  e a anomalia da chuva crítica vs. a média histórica da estação;
- se `inmet_rs/inmet_rs_diario.csv` existir, **índices diários** na janela
  crítica jan–fev: `dias_secos_critico_d` (dias com < 1 mm),
  `dias_calor_critico_d` (dias com máxima > 34 °C), `veranico_max_critico_d`
  (maior sequência de dias secos), e chuva concentrada na colheita.

Entra: `inmet_rs/inmet_rs_mensal.csv` (+ `inmet_rs_diario.csv` se houver),
`pareamento_municipio_estacao.csv`, `soja_rs_limpo.csv`. Sai:
`painel_soja_clima_features.csv` (mesmo formato do painel base + as features).

As contagens de dias (secos, de calor) na janela crítica são o preditor mais
forte de rendimento — mais que os agregados mensais equivalentes —, porque um
janeiro com 90 mm em 2 dias e 4 semanas de estiagem "passa" como mês normal no
total mensal, mas não na contagem diária.

### Etapa 7 — Projeção futura (`projecao_soja_clima.py`)

Algoritmo de projeção da safra. Decompõe o rendimento em

```
rendimento_it = efeito_fixo_municipio_i
              + tendencia_tecnologica * ano
              + resposta_ao_clima(features_it)
              + residuo_it
```

estima os coeficientes por um estimador *within* (efeitos fixos de município,
implementado na mão para ficar transparente e extrapolável) e projeta os
próximos anos por **simulação de Monte Carlo**: para cada ano futuro sorteia N
cenários de clima reamostrando anos históricos completos (preserva a estrutura
espacial e as correlações entre variáveis de clima de um ano real), roda o
modelo em cada cenário somando um resíduo reamostrado por município, e agrega
município → estado ponderando pela área colhida projetada. A saída é a
**distribuição** (P10 / P50 / P90) do rendimento e da produção, não um número
único.

O conjunto de preditores de clima é escolhido automaticamente, na ordem: (1)
contagens diárias na janela crítica + chuva por janela, se
`painel_soja_clima_features.csv` tiver as colunas diárias; (2) janelas
fenológicas só com clima mensal; (3) clima anual agregado de
`painel_soja_clima_rs.csv`.

A área colhida futura **não** é modelada — é premissa exógena (média dos
últimos anos por município). Trocar por uma projeção da CONAB ou um modelo de
área é o passo seguinte.

Inclui **backtesting walk-forward**: treina até o ano T, prevê T+1 com o clima
*observado* de T+1 (isola a qualidade do modelo da qualidade do cenário de
clima) e compara com dois baselines ingênuos — persistência (rendimento do ano
anterior) e só-tendência (sem clima). Se o modelo climático não bate esses
baselines, o sinal de clima não está agregando poder preditivo.

```bash
python projecao_soja_clima.py                       # projeta os 3 anos seguintes
python projecao_soja_clima.py --anos 2024 2025      # anos específicos
python projecao_soja_clima.py --n-sim 5000          # mais simulações
python projecao_soja_clima.py --sem-backtest        # pula o backtesting
python projecao_soja_clima.py --painel painel_soja_clima_rs.csv   # força o clima anual
```

Saídas em `projecao_output/`: `projecao_municipio.csv`, `projecao_estadual.csv`,
`backtest_municipal.csv`, `backtest_estadual.csv` e os gráficos
`01_projecao_estadual.png` e `02_backtest_estadual.png`.

**Resultado (backtest walk-forward 2016–2023, erro no rendimento municipal):**

| Preditores de clima | RMSE (kg/ha) | MAE (kg/ha) | R² *within* |
|---|---|---|---|
| persistência (ano anterior) | 939 | 777 | — |
| só-tendência (sem clima) | 845 | 713 | — |
| anual agregado (MVP) | 898 | 768 | 0,02 |
| intra-safra mensal (janelas fenológicas) | 736 | 604 | 0,44 |
| **intra-safra diário (dias secos + dias de calor em jan–fev)** | **692** | **567** | **0,49** |

Com clima anual o modelo empata com o baseline de só-tendência. Com as janelas
fenológicas mensais ele passa a ganhar de todos os baselines; trocar os
agregados mensais por **contagens de dias** na janela crítica (nº de dias
secos, nº de dias com máxima > 34 °C — só o dado diário mede) reduz mais o erro.
O que resiste é a superprevisão nas duas secas catastróficas de La Niña (2020 e
2022, erro estadual ainda ~+60 e +75%): o modelo linear não captura o colapso
não-linear do rendimento sob estresse extremo. Próximo passo natural: termo de
déficit hídrico com resposta não-linear, ou um índice ENSO/ONI.

## Como rodar

### 1. Instalar dependências

```bash
pip install requests pandas matplotlib statsmodels linearmodels --break-system-packages
```

### 2. Rodar o pipeline completo

```bash
python executar_pipeline.py
```

O orquestrador roda as 7 etapas em sequência e confere se cada uma gerou
o arquivo de saída esperado antes de seguir para a próxima. Se uma etapa
falhar, o pipeline para e mostra em qual etapa e por quê.

### 3. Opções do orquestrador

```bash
# Rodar só a partir da etapa 3 (útil se já tiver os dados brutos baixados)
python executar_pipeline.py --a-partir-de 3

# Rodar só até a etapa 4 (parar antes da modelagem)
python executar_pipeline.py --ate 4

# Rodar só as etapas de projeção (6 e 7), com o painel já pareado
python executar_pipeline.py --a-partir-de 6

# Continuar mesmo se uma etapa falhar (não recomendado em uso normal)
python executar_pipeline.py --continuar-com-erro
```

### 4. Rodando uma etapa isolada

Também dá para rodar qualquer script individualmente, desde que o arquivo
de entrada dele já exista na pasta:

```bash
python coleta_soja_sidra.py
python eda_soja_clima.py
```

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

- **Resposta não-linear ao déficit hídrico** na etapa 7: o modelo linear ainda
  superprevê as secas extremas de La Niña (2020, 2022). Um termo quadrático ou
  spline em `dias_secos_critico_d` / uma penalidade de estresse acumulado
  atacaria isso.
- **Índice ENSO/ONI** como preditor e como condicionante dos cenários Monte
  Carlo: anos de La Niña derrubam a chuva de verão no RS; é um CSV público,
  fácil de juntar por safra.
- **Modelo de área plantada** (preço da soja CEPEA + tendência + rotação) para
  substituir a premissa exógena de área na etapa 7.
- **Previsão sazonal de clima** (INMET/ECMWF) para o cenário do primeiro ano
  projetado, em vez de só reamostragem do histórico.
- **Graus-dia e mais janelas diárias** a partir de `inmet_rs_diario.csv` (já
  disponível): a etapa 6 hoje só usa contagens de dias na janela crítica.
- Testar efeitos fixos duplos (município + ano) na etapa 5 para separar
  tendência tecnológica de efeito climático.
- Incorporar variáveis de solo (IBGE Pedologia) ou NDVI por sensoriamento
  remoto.
