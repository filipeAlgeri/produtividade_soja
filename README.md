# Produtividade de Soja x Clima no Rio Grande do Sul

Pipeline de coleta, tratamento e modelagem de dados públicos para investigar
como fatores climáticos (precipitação, temperatura, geadas) se relacionam
com a produtividade de soja nos municípios do RS.

Projeto criado como exercício prático de estatística aplicada: partindo de
dados 100% públicos (IBGE/SIDRA e INMET), o pipeline cobre o ciclo completo
— coleta → limpeza → cruzamento espacial → análise exploratória → regressão.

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

O projeto é dividido em 5 etapas, cada uma com seu próprio script. Um
orquestrador (`executar_pipeline.py`) roda tudo em sequência.

```
1. coleta_soja_sidra.py            -> soja_rs_limpo.csv
2. coleta_inmet_rs.py               -> inmet_rs/inmet_rs_mensal.csv
3. parear_estacoes_municipios.py    -> painel_soja_clima_rs.csv
4. eda_soja_clima.py                -> eda_output/*.png
5. modelagem_soja_clima.py          -> modelo_output/*.txt, modelo_output/*.png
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
para totais/médias **mensais** por estação (precipitação total, temperatura
média/mín/máx).

- Ajuste `ANO_INICIO` e `ANO_FIM` no topo do script.
- **Atenção:** o ZIP de cada ano tem ~100MB (dados do Brasil inteiro).
  Teste primeiro com 1-2 anos antes de rodar a série completa.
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

Salva 6 gráficos em PNG na pasta `eda_output/`:

| Arquivo | Conteúdo |
|---|---|
| `01_evolucao_temporal.png` | Rendimento médio anual ± 1 dp |
| `02_ranking_municipios.png` | Top municípios por rendimento médio |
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

## Como rodar

### 1. Instalar dependências

```bash
pip install requests pandas matplotlib statsmodels linearmodels --break-system-packages
```

### 2. Rodar o pipeline completo

```bash
python executar_pipeline.py
```

O orquestrador roda as 5 etapas em sequência e confere se cada uma gerou
o arquivo de saída esperado antes de seguir para a próxima. Se uma etapa
falhar, o pipeline para e mostra em qual etapa e por quê.

### 3. Opções do orquestrador

```bash
# Rodar só a partir da etapa 3 (útil se já tiver os dados brutos baixados)
python executar_pipeline.py --a-partir-de 3

# Rodar só até a etapa 4 (parar antes da modelagem)
python executar_pipeline.py --ate 4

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

- Testar efeitos fixos duplos (município + ano) para separar tendência
  tecnológica de efeito climático.
- Incorporar variáveis de solo (ex: dados do IBGE Pedologia) ou índices
  de vegetação via sensoriamento remoto (NDVI).
- Validar o modelo com dados fora da amostra (ex: treinar até 2020,
  prever 2021-2023) para avaliar poder preditivo, não só explicativo.
