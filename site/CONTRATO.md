# Contrato de dados do site

Gerado por [`build_dados.py`](build_dados.py) em `public/data/`. O frontend só
conhece este schema — nunca lê CSV do pipeline diretamente. Regras gerais:

- Números vêm **já calculados e arredondados**; nada de regressão/ponderação
  no frontend.
- Ausência de dado = `null` (nunca `0` nem `""`).
- Campos só são **adicionados**, nunca renomeados/removidos, sem subir
  `versao_contrato` em `meta.json`.
- Todo arquivo é buscado por `fetch` em runtime — atualizar dado não exige
  rebuildar o frontend.

Esta versão (`1.0.0`) é **MVP**: estadual completo + série municipal por
gráfico/tabela; o mapa coroplético (`geo/municipios_rs.geojson`, ver abaixo)
foi a primeira peça da v2 a entrar.

## `meta.json`

```json
{
  "versao_contrato": "1.5.0",
  "gerado_em": "2026-12-03T12:00:00+00:00",
  "culturas": ["soja", "milho", "trigo"],
  "anos_historico": {"min": 2000, "max": 2025},
  "ano_fim_modelo": 2024,
  "ano_fim_modelo_cultura": {"soja": 2025, "milho": 2025, "trigo": 2024},
  "fontes": ["IBGE/SIDRA, tabela 1612 ...", "..."]
}
```

`anos_historico` é o período da PAM (dado oficial). `ano_fim_modelo_cultura`
(v1.5.0) é, por cultura, o último ano que o modelo de rendimento viu no
treino (`resultados/projecao/<c>/treino.json`, gravado por
`projecao_clima.py`). Pode ficar atrás da PAM: um ano sem clima completo do
INMET sai do treino (o trigo 2025), embora a projeção parta dele (área e ano
oficiais). `ano_fim_modelo` (v1.4.0) é o menor entre as culturas, mantido por
compatibilidade. Textos do tipo "projeção com dados até a safra X" usam
`ano_fim_modelo_cultura[c]` (ou, na falta, `ano_fim_modelo`), nunca
`anos_historico.max`.

## `provisorio/{cultura}.json` (v1.4.0)

```json
{"anos": [{"fonte": "IBGE/LSPA", "levantamento": "2026-10", "ano": 2026, "colheita_iniciada": true,
           "area_plantada_ha": ..., "area_colhida_ha": ..., "producao_t": ..., "rendimento_kg_ha": ...}]}
```

Estimativa **estadual e provisória** do IBGE (LSPA, SIDRA 6588) para as safras
que a PAM ainda não cobre: um registro por ano posterior ao último ano da PAM,
do levantamento mais recente desse ano (`dados/lspa/<c>_rs_lspa.csv`, gerado
por `pipeline/coleta_lspa.py`). Lista vazia quando não há ano provisório; o
ano some sozinho quando a PAM dele é publicada. `colheita_iniciada` = o levantamento foi feito
no mês de início da colheita ou depois (soja e milho: fevereiro; trigo:
outubro, do ano da safra). Só esses valem como **resultado** da safra (cards
"da safra" e conferência das previsões); antes disso o LSPA é uma previsão do
IBGE — o levantamento de janeiro já estima a safra do ano. Ausente (JSON
antigo) = tratar como `true`. Nunca misturar com
`estadual/{cultura}.json` na mesma série: é outra fonte, ainda provisória.

## `municipios.json`

`[{"codigo": 4300034, "nome": "Aceguá"}, ...]` — 497 municípios do RS, de
`dados/clima/pareamento_municipio_estacao.csv`. `codigo` (código IBGE) é a
chave usada para juntar com `serie/*.json` e `previsoes/*.json`.

## `estadual/{cultura}.json`

Um registro por ano (2000–2024), agregando `dados/sidra/{cultura}_rs_limpo.csv`
por soma estadual (não é uma média de municípios — rendimento e preço são
ponderados pela área/produção agregada, não pela média simples entre
municípios):

| Campo | Descrição |
|---|---|
| `ano` | — |
| `area_plantada_ha`, `area_colhida_ha` | soma estadual |
| `producao_t` | soma estadual |
| `rendimento_kg_ha` | `producao_t * 1000 / area_colhida_ha` (ponderado, não média de municípios) |
| `valor_producao_nominal_mil_rs` | soma estadual, R$ nominal do ano |
| `valor_producao_real_mil_rs` | idem, deflacionado pelo IPCA |
| `preco_implicito_nominal_rs_t` | `valor_nominal * 1000 / producao_t` |
| `preco_implicito_real_rs_t` | idem, deflacionado |

**Deflator:** ver `deflacionar()` em `build_dados.py` — mesma regra do
pipeline (`features_intrasafra.preco_real`): deflaciona para R$ do **último
ano da própria série**, não um ano-base fixo nem o ano corrente. Hoje isso é
2024 (último ano fechado pelo SIDRA), então `valor_real == valor_nominal` em
2024 e os anos anteriores ficam em reais de 2024.

Preço (implícito) só existe **a nível estadual** por decisão de produto — é
ruidoso em municípios pequenos (poucas toneladas dividindo poucos mil reais).

## `serie/{cultura}.json`

Um registro por (município, ano) — ~9.700 linhas para soja, ~11.700 para
milho, ~8.100 para trigo. Fonte: `dados/sidra/{cultura}_rs_limpo.csv` +
`dados/painel/painel_{cultura}_clima_features.csv` (clima).

| Campo | Descrição |
|---|---|
| `codigo`, `ano` | chave — `codigo` junta com `municipios.json` |
| `area_plantada_ha`, `area_colhida_ha`, `producao_t` | SIDRA, por município |
| `rendimento_kg_ha` | rendimento médio reportado pelo SIDRA (não recalculado) |
| `valor_producao_nominal_mil_rs`, `valor_producao_real_mil_rs` | valor da produção, nominal e deflacionado (mesmo deflator estadual, aplicado por ano) |
| campos de clima intra-safra (ver abaixo) | `null` fora da cobertura das estações do INMET pareadas (INMET com séries diárias começa a ficar denso a partir de ~2008) |

Campos de clima **dependem do perfil da cultura** (`pipeline/culturas.py`,
`Cultura.perfil`):

- **Verão** (soja, milho): `precip_critico_mm`, `temp_max_critico_c`,
  `dias_secos_critico_d`, `dias_calor_critico_d`, `precip_ciclo_anom_mm`.
- **Inverno** (trigo): `precip_critico_mm`, `temp_max_critico_c`,
  `dias_geada_critico_d`, `precip_ciclo_anom_mm`.

`precip_critico_mm`/`temp_max_critico_c` existem nas duas listas mas cobrem
**janelas fenológicas diferentes por cultura** (ver `Cultura.janelas` — jan-fev
para soja, dez-jan para milho, set-out para trigo): não são comparáveis
diretamente entre culturas sem saber a janela.

> Sem preço aqui de propósito (decisão de produto do MVP) — preço só existe a
> nível estadual (`estadual/*.json`). O mapa coroplético usa este mesmo
> arquivo (`rendimento_kg_ha`/`producao_t`/`area_colhida_ha`, por `codigo`)
> junto com `geo/municipios_rs.geojson` — ver abaixo.

## `clima/estadual.json`

Único arquivo de clima crop-independente:

```json
{
  "serie_anual": [{"ano": 2012, "precip_total_mm": ..., "temp_media_c": ..., "n_estacoes": 21, "parcial": false}, ...,
                  {"ano": 2026, ..., "parcial": true, "ate": "2026-10-31"}],
  "climatologia_mensal": [{"mes": 1, "precip_mm_p10": ..., "precip_mm_mediana": ..., "precip_mm_p90": ..., "temp_media_c": ...}, ...],
  "ano_inicio_climatologia": 2012
}
```

`climatologia_mensal` é calculada a partir de `dados/clima/inmet_rs_mensal.csv`
e `serie_anual` a partir de `dados/clima/inmet_rs_diario.csv` — nenhuma usa
`inmet_rs_anual_estadual.csv`. Esse arquivo soma a chuva de todas as estações
do ano (~400 mm em 2000, com 1 estação ativa, a ~86.000 mm em 2023, com 45) —
um artefato do crescimento da rede, não clima; foi descartado como fonte.
Em vez disso, promediamos por estação → estação-ano → estado (mesma lógica
para as duas séries), e as duas usam o mesmo corte `ano_inicio_climatologia`:
a rede do INMET no RS tinha só 1–5 estações ativas até 2005, insuficiente
para uma "média estadual" comparável aos anos recentes.

`serie_anual` só promedia, em cada ano, as estações com dado em ≥ 90% dos
dias (`FRACAO_MIN_DIAS_CLIMA`); `n_estacoes` diz quantas entraram. Sem esse
filtro, dia sem registro somava zero de chuva: em 2025 (falhas de ago–out e
estações novas que começaram no meio do ano) a média caía de ~1.570 mm para
~900 mm. Se o diário termina antes de 31/12, o último ano vem com
`parcial: true` e `ate` (última data com dado): o total de chuva cobre só
1º/jan–`ate`, não é comparável a um ano cheio, e a temperatura fica sem os
meses que faltam. O frontend mostra esse ano destacado.

`climatologia_mensal` usa só anos ≥ `ano_inicio_climatologia` (painel de
estações do INMET mais estável) e promedia primeiro por estação-mês, depois
entre estações — mesma lógica de `pipeline/eda_clima.py`. Pela mesma razão da
série anual, só entram os meses-estação com chuva válida em ≥ 90% dos dias
(`pipeline/cobertura_clima.py`, a mesma regra das features do modelo); sem
esse filtro a climatologia ficava 10–30% abaixo (soma das medianas mensais:
~1.335 mm contra ~1.570 mm).

## `previsoes/{cultura}.json`

```json
{
  "estadual": [{"ano": 2024, "area_colhida_ha_p50": ..., "rend_ponderado_p10/p50/p90": ..., "prod_t_p10/p50/p90": ..., "prob_quebra_20": ...}, ...],
  "municipal": [{"codigo": ..., "ano": 2024, "area_colhida_ha_p50": ..., "rend_p10/p50/p90": ..., "prod_t_p10/p50/p90": ..., "prob_quebra_20": ...}, ...],
  "backtest": {
    "rendimento_por_metodo": [{"metodo": "modelo|so_tend|persist", "rmse": ..., "mae": ..., "vies": ...}, ...],
    "producao_estadual_por_ano": [{"ano": 2016, "metodo": "...", "erro_pct": ...}, ...],
    "area_por_metodo": [{"metodo": "tendencia|media_3anos", "mape_pct": ..., "erro_estadual_pct": ...}],
    "calibracao": {                       // opcional (adicionado na v1.1.0)
      "rendimento|producao": {
        "anos_testados": 12, "anos_dentro_da_faixa": 8, "ano_inicio": 2013, "ano_fim": 2024, "cobertura_municipal_media": 0.76,
        "por_ano": [{"ano": 2013, "p10": ..., "p50": ..., "p90": ..., "obs": ..., "dentro_p10_p90": true}, ...]
      }
    }
  }
}
```

Direto de `resultados/projecao/{cultura}/*.csv` (projeção + backtest walk-
forward já rodados pelo pipeline — `build_dados.py` não recalcula nada).
`rendimento_por_metodo` é a média do backtest por método em todos os anos de
teste; ver `relatorios/RELATORIO*.md` para a leitura completa por safra.

`prob_quebra_20` (0–1, v1.1.0): fração dos cenários Monte Carlo em que o
rendimento fica mais de 20 % abaixo da mediana projetada (P50) — a "chance de
quebra" mostrada no site.

`calibracao` vem de `backtest_probabilistico.csv`: para cada safra de teste o
modelo é treinado só com as safras anteriores e roda o Monte Carlo completo
com clima **sorteado** (como numa previsão real); registra a faixa P10–P90
prevista para o estado e se o valor observado caiu dentro dela. É o que
permite ao site dizer, com base em dado, quantas safras passadas a faixa
acertou — em vez de só afirmar a cobertura nominal de 80 %.
**Desde a v1.4.0, `estadual` e `municipal` só têm anos posteriores ao último
ano da PAM** (previsão só de ano sem dado oficial; o mesmo vale para o
`nowcast`).

`conferencia` (opcional, v1.4.0): previsões feitas sem o modelo ter visto o
resultado (ano posterior ao último ano com dado oficial quando a previsão foi
feita), contra a melhor fonte de cada ano —
`[{ano, fonte: "PAM"|"LSPA"|"CONAB", observado_kg_ha, treino, p10, p50, p90,
dentro_p10_p90, erro_p50_pct}]`. Cada safra usa a previsão mais recente feita
sem ver o resultado, inclusive de retreinos anteriores
(`resultados/projecao/<c>/vintages/treino_<ano>/`, arquivados por
`projecao_clima.py` antes de sobrescrever; `<ano>` é o horizonte da projeção,
o ano anterior ao primeiro projetado). `treino` = último ano que o modelo que
fez aquela previsão viu no treino (desde a v1.5.0, lido de `treino.json`;
pode ser menor que o horizonte, como no trigo 2025). PAM e LSPA entram sem ajuste (mesmo instituto
e escala); CONAB é levada à escala da PAM pela razão média SIDRA/CONAB. Usa as
previsões **antes** do filtro acima. Substitui `conferencia_conab`, mantido
por compatibilidade.

`conferencia_conab` (opcional, v1.2.0): safras que o modelo projetou **sem ter
visto** (ano > último ano do SIDRA) e que a CONAB já estimou — `{razao_sidra_conab,
anos_razao, por_ano: [{ano, conab_kg_ha, equivalente_sidra_kg_ha, p10, p50, p90,
dentro_p10_p90, erro_p50_pct}]}`. O rendimento da CONAB é levado à escala do
SIDRA pela razão média SIDRA/CONAB dos últimos 10 anos com as duas fontes.

`nowcast` (opcional, v1.3.0, no nível de cima do JSON, ao lado de
`estadual`): previsão **durante a safra** com o clima já observado
(`pipeline/nowcast.py`, clima NASA POWER) — `{corte, fracao_observada, modo,
estadual: [...mesmos campos de estadual...], municipal: [...],
backtest: {corte_mes_dia, por_metodo: [{metodo: "climatologia"|"nowcast", anos,
erro_abs_p50_pct, cobertura, crps_rel_pct}]}}`. Só existe quando o pipeline
gerou `nowcast_estadual.csv` para a safra em curso; o site mostra a data de
corte junto.

`cobertura_municipal_media` é a mesma conta no nível do município (fração
dos municípios com o colhido dentro da própria faixa, média entre as safras).

## `geo/municipios_rs.geojson`

`FeatureCollection` com um polígono por município do RS (497 *features*),
cada um com `properties.codarea` = código IBGE de 7 dígitos (o mesmo `codigo`
usado em `municipios.json`/`serie/*.json` — chave de junção, sem precisar de
lat/lon). Fonte: [API de Malhas Territoriais do IBGE](https://servicodados.ibge.gov.br/api/docs/malhas)
(`/api/v3/malhas/estados/43`, `qualidade=minima`), baixada uma vez e cacheada
em `dados/aux/malha_municipios_rs.geojson` por `build_dados.py` (só baixa de
novo se o cache não existir). ~230 KB / ~55 KB gzip.

O frontend injeta `properties.name` (o nome do município, de
`municipios.json`) em cada *feature* antes de `echarts.registerMap` — o
GeoJSON do IBGE não traz nome, só o código (ver `site/src/lib/graficos/mapa.js`).

## `sintese.json`

Passagem quase direta dos 4 CSVs de `resultados/sintese/` (comparação entre
as três culturas — coeficientes de clima, projeção lado a lado, competição
por área). Ver `pipeline/sintese_multicultura.py` para como cada um é
calculado.

## `validacao.json`

Resumo da validação cruzada dos níveis estaduais do SIDRA/PAM contra fontes
independentes (Emater-RS/Ascar e CONAB) — ver
`pipeline/validacao_emater.py`/`validacao_conab.py`. Escrito só se pelo menos
uma cultura tiver algum CSV de validação gerado em `resultados/validacao/`;
cultura ou fonte sem CSV ficam de fora do objeto (nem toda cultura tem as
duas fontes preenchidas).

```json
{
  "soja": {
    "emater": {"nome": "Emater-RS/Ascar", "ano_min": 2020, "ano_max": 2024, "n_anos": 4, "divergencia_media_abs_pct": 6.6, "n_alertas": 2},
    "conab": {"nome": "CONAB", "ano_min": 2009, "ano_max": 2024, "n_anos": 16, "divergencia_media_abs_pct": 3.2, "n_alertas": 4}
  },
  "milho": { "...": "..." },
  "trigo": { "conab": { "...": "..." } }
}
```

`divergencia_media_abs_pct` é a média de `|divergência %|` entre SIDRA e a
fonte, em todas as combinações (ano, variável) do CSV correspondente.
`n_alertas` conta quantas dessas combinações passaram do limiar de alerta
(10% por padrão, ver `--limiar` nos scripts de validação). Resumo, não
recálculo: os CSVs completos (uma linha por ano/variável) continuam só no
repositório, em `resultados/validacao/{cultura}/`.

## O que falta para v2 (não é dívida do MVP, é escopo adiado)

- `clima/municipal.json` unificado entre culturas (hoje o clima municipal só
  existe embutido em `serie/{cultura}.json`, por cultura).
