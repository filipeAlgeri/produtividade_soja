# Plano de Expansão — Milho e Trigo no RS

Planejamento para ampliar o pipeline atual (soja × clima no Rio Grande do Sul)
para cobrir também **milho** e **trigo**, mantendo a mesma disciplina
metodológica: dados 100 % públicos, coleta → pareamento → EDA → modelagem →
projeção probabilística, tudo validado por backtest walk-forward.

O documento é para consumo próprio, para desenvolver por partes conforme houver
tempo. Cada fase tem um checklist. A ordem sugerida está na § 7.

---

## 1. Princípio norteador

O pipeline hoje é **monocultura por construção**: nomes de arquivo, códigos do
SIDRA, janelas fenológicas e rótulos de gráfico estão embutidos (`soja`, `2713`,
`jan–fev`, `> 34 °C`). Nenhuma dessas escolhas é fundamental — o *método* é o
mesmo para qualquer lavoura anual.

A expansão **não deve duplicar scripts por cultura**. Deve extrair as escolhas
específicas de cultura para um único módulo de configuração (`culturas.py`) e
fazer cada script aceitar `--cultura {soja,milho,trigo}` (padrão `soja`, para
não quebrar o que já existe). Um script, três parametrizações.

---

## 2. Diagnóstico — o que reaproveita e o que muda

| Script | Papel | Depende da cultura? | O que muda |
|---|---|---|---|
| `coleta_inmet_rs.py` | clima por estação (mensal + diário) | **Não** | Nada. O clima é o mesmo; coletar **uma vez** serve as três culturas. O download (~2,4 GB) não se repete. |
| `coleta_umidade_solo.py` | umidade de solo NASA POWER por estação/mês | **Não** | Nada na coleta. As janelas de agregação por safra ficam em `features_intrasafra`. |
| `parear_estacoes_municipios.py` | município → estação mais próxima + clima anual | Quase não | O pareamento é geográfico (idêntico). Só a junção final lê o CSV de safra — parametrizar o caminho e o filtro de municípios (trigo é cultivado em muito menos municípios). |
| `coleta_sidra_pam.py` (ex-`coleta_soja_sidra.py`) | produção por município/ano (SIDRA t.1612) | **Sim, trivial** | Só o código da categoria C81 (vem de `culturas.py`) e o nome do arquivo de saída. |
| `features_intrasafra.py` | features por janela fenológica | **Sim, estrutural** | Janelas, deslocamento de ano, limiares (calor, mês seco), janela crítica obrigatória, features diárias. É o script que mais muda — ver § 4. |
| `eda_clima.py` (ex-`eda_soja_clima.py`) | estatística descritiva e gráficos | Só rótulos/caminhos | Títulos, nome da cultura, diretório de saída. Mecânico. |
| `modelagem_clima.py` (ex-`modelagem_soja_clima.py`) | OLS pooled + painel de efeitos fixos | Só rótulos/caminhos | Idem. A fórmula já é montada a partir de listas de variáveis. |
| `projecao_clima.py` (ex-`projecao_soja_clima.py`) | efeitos fixos + Monte Carlo + backtest | **Sim, moderado** | `CONJUNTOS_FEATURES` por cultura (trigo quer geada/chuva, não dias de calor); premissas do modelo de área (milho e trigo **não** têm expansão estrutural como a soja); reavaliar preço e ONI (§ 4). |
| `executar_pipeline.py` | orquestrador | Sim | Flag `--cultura`; etapa 2 (INMET) roda uma vez e é compartilhada. |

**Resumo:** ~40 % do código é clima puro e não muda. O trabalho real está em
(a) generalizar a coleta do SIDRA, (b) reescrever `features_intrasafra` como
função das janelas de cada cultura, e (c) ajustar as premissas de projeção.

---

## 3. Arquitetura proposta

### 3.1 Módulo `culturas.py`

Fonte única de verdade. Cada script importa daqui em vez de ter constantes
próprias.

```python
# culturas.py  (esboço)
from dataclasses import dataclass, field

@dataclass(frozen=True)
class Cultura:
    slug: str                      # "soja" | "milho" | "trigo"
    nome: str                      # rótulo p/ gráficos: "Soja (em grão)"
    sidra_categoria: int           # categoria C81 da tabela 1612 do SIDRA
    # Janelas fenológicas: {nome: [(mes, deslocamento_de_ano), ...]}
    # deslocamento -1 = mês pertence ao ano anterior ao da safra colhida
    janelas: dict
    meses_ciclo: list
    meses_criticos_obrigatorios: set
    limiar_dia_calor_c: float
    limiar_mes_seco_mm: float
    # conjuntos de preditores p/ a projeção, em ordem de preferência
    conjuntos_features: list = field(default_factory=list)
    # premissa de área: "expansao" | "estavel" | "volatil"
    regime_area: str = "estavel"
    testar_preco: bool = False     # re-testar resposta de oferta ao preço
    testar_oni: bool = False       # re-testar ONI como preditor

CULTURAS = {
    "soja":  Cultura(slug="soja", nome="Soja (em grão)", sidra_categoria=2713, ...),
    "milho": Cultura(slug="milho", nome="Milho (em grão)", sidra_categoria=2711, ...),
    "trigo": Cultura(slug="trigo", nome="Trigo (em grão)", sidra_categoria=2716, ...),
}
```

> **Confirmar os códigos de categoria** na aba "Variáveis" da
> [tabela 1612 do SIDRA](https://sidra.ibge.gov.br/tabela/1612): soja = 2713
> (já validado no código atual); milho ≈ 2711; trigo ≈ 2716. Se a API recusar,
> o corpo da resposta aponta o parâmetro errado.

### 3.2 Convenção de nomes de arquivo

Prefixo por cultura, clima compartilhado:

```
{cultura}_rs_limpo.csv                  # ex.: milho_rs_limpo.csv
painel_{cultura}_clima_rs.csv
painel_{cultura}_clima_features.csv
inmet_rs/…                               # compartilhado, sem prefixo
nasa_power_umidade_solo.csv              # compartilhado
pareamento_municipio_estacao.csv        # compartilhado
eda_output/{cultura}/…
modelo_output/{cultura}/…
projecao_output/{cultura}/…
```

### 3.3 Orquestrador

```bash
python executar_pipeline.py --cultura milho              # pipeline de uma cultura
python executar_pipeline.py --cultura milho --a-partir-de 3   # reusa INMET já baixado
python executar_pipeline.py --todas                      # soja, milho e trigo em sequência
```

Etapa 2 (INMET) é detectada como já satisfeita se `inmet_rs/inmet_rs_mensal.csv`
existir — não rebaixar.

---

## 4. Particularidades agronômicas (RS)

O que realmente diferencia as três culturas no modelo.

### 4.1 Milho (grão, safra de verão)

- **Calendário** — semeadura ago–out (Y-1), florescimento/polinização dez (Y-1)
  – jan (Y), enchimento de grão jan–fev (Y), colheita fev–abr (Y). A safra
  reportada no ano Y usa meses de Y-1 e Y, **como a soja**, mas tudo
  ~1 mês mais cedo.
- **Janela crítica** — pendoamento/polinização (**dez–jan**), não jan–fev. É
  ainda mais sensível a déficit hídrico que a soja e o limiar de estresse
  térmico é mais baixo (**~32 °C** na polinização, contra 34 °C usado para soja).
- **Área** — no RS a área de milho **grão** está em **declínio secular** (perde
  espaço para soja e para milho silagem). A premissa da soja ("expansão
  estrutural ~3 %/ano, tendência amortecida para cima") está com o **sinal
  errado**. A tendência log-linear amortecida já aceita inclinação negativa,
  mas: (a) revisar o encolhimento para a mediana estadual (também negativa);
  (b) checar se a razão área colhida/plantada continua ~1 — em anos de seca há
  mais corte para silagem e abandono que na soja.
- **Rendimento** — dispersão muito maior que soja (lavoura tecnificada irrigada
  vs. subsistência no NO do estado). Efeitos fixos de município ajudam, mas o
  resíduo típico deve ser maior.

### 4.2 Trigo (grão, cultura de inverno) — o caso estruturalmente diferente

- **Calendário — todo dentro do ano civil Y**: semeadura jun–jul, perfilhamento
  ago, **espigamento/floração set – início out** (janela crítica), enchimento
  out, colheita nov–dez. **Nenhum mês tem deslocamento -1.** Isso quebra a
  premissa embutida em `features_intrasafra` (o `pd.date_range(f"{Y-1}-12-01"…)`
  das features diárias, os comentários, a `anos_safra`). Tem que ser
  parametrizado, não só reconfigurado.
- **Drivers de clima invertidos:**
  - **Geada na floração (set)** é *o* risco — precisa de `tmin` diário na
    janela de espigamento (o arquivo `inmet_rs_diario.csv` já traz mínima).
    Feature nova: `dias_geada_floracao_d`, `geada_pos_espigamento` (binário).
  - **Excesso de chuva na floração e na colheita** → giberela/fusariose e
    germinação na espiga (perda de PH e número de queda). `dias_chuva_forte` e
    `precip` nas janelas floração+colheita entram com **sinal negativo forte** —
    o oposto da soja, onde chuva no crítico é boa.
  - **Dias de calor > 34 °C** — praticamente irrelevante (é inverno/primavera).
    Manter no painel por consistência, mas não deve entrar no modelo.
- **Área — volátil e sensível a preço.** A decisão de plantar trigo é anual,
  com baixo custo afundado, e compete com aveia/canola/pousio e com a janela do
  milho safrinha (depende de quando a soja anterior saiu). O modelo de resposta
  de oferta ao preço (Nerlove) que **falhou para a soja** deve ser
  **re-testado para o trigo** — aqui a economia é genuinamente diferente.
  Marcar `testar_preco=True`.
- **ONI — re-testar.** A teleconexão ENSO → chuva no RS é fraca no verão (por
  isso não ajudou a soja), mas **mais forte e confiável na primavera**
  (El Niño → primavera úmida → mais doença e acamamento; La Niña → seca +
  risco de geada). `oni_son` / `oni_jja` podem ter poder preditivo real para o
  trigo. Marcar `testar_oni=True`.
- **Cobertura** — muito menos municípios cultivam trigo, concentrados no
  N/NO do estado, com séries mais curtas. Painel menor → mais peso no
  encolhimento das inclinações e possivelmente começar a modelagem depois de
  2008.

### 4.3 Tabela-resumo das janelas

| | Soja (safra Y) | Milho (safra Y) | Trigo (safra Y) |
|---|---|---|---|
| Semeadura | out–nov (Y-1) | ago–out (Y-1) | jun–jul (Y) |
| Vegetativo | dez (Y-1) | nov (Y-1) | ago (Y) |
| **Crítico** | **jan–fev (Y)** | **dez (Y-1)–jan (Y)** | **set–out (Y)** |
| Colheita | mar–abr (Y) | fev–abr (Y) | nov–dez (Y) |
| Risco dominante | seca no crítico | seca + calor na polinização | **geada** na floração, **chuva** na floração/colheita |
| Deslocamento de ano | Y-1 e Y | Y-1 e Y | **só Y** |

---

## 5. Fases de implementação

### Fase 0 — Refatorar para arquitetura parametrizada (habilitadora) — **CONCLUÍDA**

Objetivo: a saída de soja tem que ficar **idêntica** ao fim desta fase (teste de
regressão). Sem novos dados, só reorganização.

- [x] Criar `culturas.py` com a dataclass `Cultura` e a entrada `soja` completa
      (janelas fenológicas, janelas diárias, limiares, conjuntos de features,
      `ano_inicio_modelo`, `regime_area`, e as `@property` de nome de arquivo).
- [x] `coleta_soja_sidra.py` → `coleta_sidra_pam.py`, com `--cultura`; saída
      `{cultura}_rs_limpo.csv` (para soja continua `soja_rs_limpo.csv`).
- [x] `features_intrasafra.py`: `JANELAS`, `MESES_CICLO`,
      `MESES_CRITICOS_OBRIGATORIOS`, limiares — todos vindos de `culturas.py`.
      Deslocamento de ano parametrizado: `intervalo_diario()` e
      `anos_safra_possiveis()` derivam as datas das janelas da cultura, então
      uma cultura de inverno (offset 0) já funciona.
- [x] `parear_estacoes_municipios.py`, `eda_clima.py`, `modelagem_clima.py`,
      `projecao_clima.py`: caminhos e rótulos via `--cultura`; saída em
      `*_output/{cultura}/`.
- [x] `projecao_clima.py`: `conjuntos_features`, `ano_inicio_modelo` e
      `regime_area` vindos de `culturas.py`. (`testar_preco` / `testar_oni`
      ficam para a Fase 2, quando forem efetivamente ligados.)
- [x] `executar_pipeline.py`: `--cultura` e `--todas`; etapa INMET compartilhada
      (pulada se `inmet_rs/inmet_rs_mensal.csv` já existir).
- [x] Renomear scripts sem `_soja` no nome (`eda_clima.py`, `modelagem_clima.py`,
      `projecao_clima.py`, `coleta_sidra_pam.py`) — via `git mv`.
- [x] **Regressão:** `--cultura soja` reproduz **byte a byte**
      `painel_soja_clima_features.csv`, `painel_soja_clima_rs.csv`,
      `pareamento_municipio_estacao.csv` e todos os CSVs de
      `projecao_output/` (backtest: RMSE 612, viés +77 — inalterados). Só os
      resumos `.txt` da modelagem mudam no cabeçalho de data (statsmodels).
- [x] Atualizar `README.md` para a estrutura multicultura.

Pendências pequenas para revisitar nas fases seguintes:
- `MIN_DIAS_CRITICO` / `MIN_DIAS_DECFEV` / `MIN_DIAS_CICLO` continuam constantes
  de módulo em `features_intrasafra.py` (são gates de cobertura de dados, não
  agronomia). Se a janela crítica de milho/trigo tiver comprimento muito
  diferente, mover para `Cultura`.
- `ano_inicio_modelo` é global por cultura; se o trigo tiver painel raso só em
  parte do estado, pode precisar de corte por mesorregião.

### Fase 1 — Milho (a cultura mais próxima da soja) — **CONCLUÍDA**

Resultado: [`RELATORIO_milho.md`](RELATORIO_milho.md). O modelo com clima passa
no critério de aceite (RMSE municipal 2.034 < persistência 2.116 < só-tendência
2.426), com margem menor que a da soja (R² *within* 0,31 vs 0,59).

- [x] `CULTURAS["milho"]` em `culturas.py`: categoria C81 **2711** (confirmada
      nos metadados da tabela 1612), janela crítica **dez–jan**, limiar de calor
      **32 °C**, `regime_area="declinio"`. Conjuntos de features via o helper
      `_conjuntos_features_verao()` (compartilhado com a soja — mesmos drivers).
- [x] `coleta_sidra_pam.py --cultura milho` → `milho_rs_limpo.csv` (11.715
      linhas, 497 municípios, 2000–2023). Rendimento estadual: ~3.800 kg/ha
      (2008) → ~7.500 (2019), com quedas fortes nas secas (2012, 2020–22).
      **Pendente:** conferir níveis contra a CONAB (a tendência saiu íngreme).
- [x] `executar_pipeline.py --cultura milho --a-partir-de 3` — roda ponta a
      ponta, INMET reaproveitado.
- [x] Correlações confirmam a janela dez–jan: `precip_critico_mm` +0,29,
      `dias_secos_decfev_d` −0,32, `dias_calor_decfev_d` −0,22 (os sinais mais
      fortes do painel).
- [x] Projeção + backtest walk-forward. Secas de La Niña (2020, 2021)
      super-previstas em ~+38 % — **o mesmo resíduo estrutural da soja**.
- [x] Área: a tendência log-linear amortecida vence a média-3-anos mesmo em
      regime de declínio (MAPE 26 % vs 38 %, viés −1,5 % vs +5 %). Razão área
      colhida/plantada ~0,97–1,00 (mín. 0,90 em 2012) → **não se modela
      abandono**, igual à soja. Nenhuma mudança em `projetar_area`.
- [x] [`RELATORIO_milho.md`](RELATORIO_milho.md).

Achados para revisitar (não bloqueiam a fase):
- No milho o alvo **aditivo (`--nivel`)** tem RMSE um pouco menor que o log
  (1.926 vs 2.034), mas mais viés. Mantido o log como padrão.
- Coeficiente de `deficit_x_calor` saiu **positivo** (colinearidade seca×calor);
  candidato a poda num conjunto de features específico do milho.

### Fase 2 — Trigo (o caso estruturalmente diferente) — **CONCLUÍDA**

Resultado: [`RELATORIO_trigo.md`](RELATORIO_trigo.md). É a cultura onde o clima
**mais agrega** — modelo RMSE municipal 753 vs só-tendência 885 vs persistência
1.163. Os quatro coeficientes climáticos batem a teoria (geada, chuva e calor
todos negativos). A projeção de **área** é o ponto fraco (MAPE ~40 %).

- [x] `CULTURAS["trigo"]` em `culturas.py`: C81 **2716**, cultura de inverno
      (`perfil="inverno"`, janelas **sem deslocamento de ano**), janela crítica
      **set–out**, limiar de calor 30 °C, `limiar_geada_c=2 °C`,
      `regime_area="volatil"`, `alvo_log=False`. Conjuntos via
      `_conjuntos_features_inverno()`.
- [x] Deslocamento de ano: a parametrização da Fase 0 funcionou sem tocar em
      `features_intrasafra` — `intervalo_diario()` / `anos_safra_possiveis()`
      lidam com todos os meses em Y.
- [x] Features novas de inverno em `features_intrasafra.py` (bloco condicional
      `perfil == "inverno"`): `dias_geada_critico_d` (mín. ≤ 2 °C na floração,
      a partir do `tmin` diário) e `dias_chuva_forte_critico_d`. Coef. da geada:
      −50 kg/ha por dia. Painéis de soja e milho **inalterados** (byte a byte).
- [x] `coleta_sidra_pam.py --cultura trigo` → 397 municípios/ano em média,
      série cheia — **não** ficou rasa, `ano_inicio_modelo=2008` mantido.
- [x] Pipeline completo + backtest walk-forward.
- [x] **Preço** (`preco_trigo_real`): testado nas duas frentes.
      *Rendimento:* rejeitado (RMSE 753 → 885). *Área (Nerlove):* implementado
      (`ModeloAreaNerlov`, `--area-nerlov`) e **rejeitado no backtest** — MAPE
      51,5 % vs 39,8 % da tendência, viés +17,3 %. Mas a elasticidade é real e
      grande (curto prazo +0,55, longo prazo +1,33, contra ~0 da soja), e na
      projeção *para frente* o modelo capta a quebra de preço de 2023 e projeta
      contração de área em 2024 (1,39 vs 1,67 Mha da tendência ≈ realidade
      ~1,35). Fica como cenário via `--area-nerlov`. Ver [`RELATORIO_trigo.md`](RELATORIO_trigo.md) § 4.
- [x] **ONI** (`oni_son`): testado como feature de rendimento e **rejeitado**
      (RMSE 753 → 782, viés −2 → −251). A teleconexão de primavera não ajudou —
      mesmo veredito da soja no verão.
- [x] [`RELATORIO_trigo.md`](RELATORIO_trigo.md).

Novos campos em `Cultura` (usados a partir daqui): `perfil`, `limiar_geada_c`,
`alvo_log`, `testar_preco`, `testar_oni`. Novo em `projecao_clima.py`:
`ModeloAreaNerlov` + `--area-nerlov` + `backtest_area` com a linha `nerlov`.

### Fase 3 — Síntese multicultura — **CONCLUÍDA** (menos o modelo de alocação de área)

Resultado: [`RELATORIO_multicultura.md`](RELATORIO_multicultura.md) +
[versão visual](https://claude.ai/code/artifact/4aa00818-9b82-4973-8673-53d673ab0131).
Script: `sintese_multicultura.py` (saídas em `sintese_output/`).

- [x] Relatório consolidado: tabela comparativa dos modelos (R² *within*, RMSE
      vs. baselines, MAPE de área) e tabela cultura × driver de clima ×
      coeficiente. A **inversão de sinal da chuva** (verão penaliza a falta,
      inverno penaliza o excesso) é o achado central.
- [x] Artifact visual único — gráfico de área das três culturas 2000–2026,
      tabela de projeções com faixa P10–P90, painel verão/inverno dos drivers,
      e os três indicadores de competição por área.
- [x] **Competição por área** (análise exploratória, não modelo): a
      participação do milho na área de verão caiu de 33 % (2000) para 11 %
      (2023); a razão trigo/soja subiu de 18 % para 23 %; a substituição
      soja↔milho no nível municipal é fraca (r mediano −0,10) mas negativa em
      61 % dos 413 municípios — trend estrutural de 20 anos, não troca anual.
- [x] `--todas` no orquestrador roda as três culturas de ponta a ponta
      (`executar_pipeline.py --todas --a-partir-de 3` → 15 etapas OK).
- [ ] **Modelo de alocação de área verão** (soja vs. milho): logit/Dirichlet do
      *share* da área de grãos em função de preços relativos e tendência.
      Pesquisa nova — fica em aberto (há sinal municipal para explorar).

---

## 6. Validação — critérios de aceite por cultura

Idênticos aos da soja, para manter a régua:

1. **Backtest walk-forward** treina até T, prevê T com clima observado de T.
2. O modelo com clima tem que ter **RMSE municipal menor** que os dois
   baselines (persistência e só-tendência). Se não tiver, o clima não está
   ajudando — documentar como resultado negativo, não forçar.
3. **Viés** estadual reportado e discutido ano a ano (a soja tem +77 kg/ha
   residual; cada cultura terá o seu).
4. **Projeção de área** comparada contra a premissa ingênua (média 3 anos) e,
   no trigo, também contra o modelo de preço.
5. Tudo que for testado e descartado vai para a seção "O que não funcionou" do
   relatório da cultura — é metade do valor do projeto.

---

## 7. Ordem sugerida e esforço

| Fase | Esforço aprox. | Depende de | Observação |
|---|---|---|---|
| 0 — Refatoração | 2–3 sessões | — | Habilita tudo. Fazer com o teste de regressão da soja como rede de segurança. |
| 1 — Milho | 1–2 sessões | Fase 0 | Baixo risco: mesma estação, mesmos drivers, só janelas deslocadas e sinal de área. |
| 2 — Trigo | 3–4 sessões | Fase 0 | Maior risco: janelas sem offset, features de geada novas, preço e ONI a re-testar. |
| 3 — Síntese | 2+ sessões | Fases 1 e 2 | Opcional. A parte de competição de área é pesquisa nova. |

**Caminho crítico:** Fase 0 primeiro (sem ela as outras duplicam código). Milho
antes de trigo (valida a arquitetura num caso fácil antes do caso difícil).

---

## 8. Riscos e questões em aberto

- **Códigos de categoria do SIDRA** (milho, trigo) não verificados ao vivo —
  confirmar na tabela 1612 antes da Fase 1.
- **PAM mistura milho 1ª e 2ª safra** num único produto. No RS o milho é
  predominantemente 1ª safra (verão), então a tabela 1612 serve; se a 2ª safra
  crescer, considerar a tabela 839 / LSPA. Registrar a premissa.
- **Cobertura de estações INMET** — a mesma limitação da soja (clima por
  proximidade, não interpolado). Pior para o trigo, mais concentrado.
- **Trigo: `tmin` diário confiável na janela de geada** — verificar a cobertura
  do `inmet_rs_diario.csv` em set–out por estação antes de confiar na feature de
  geada.
- **Séries curtas no trigo** podem inviabilizar efeitos fixos de município com
  poucos anos — pode ser necessário agrupar por mesorregião em vez de município.
- **Milho: abandono/silagem em anos de seca** pode exigir modelar área colhida
  separada de área plantada (na soja a razão é ~1 e isso foi ignorado).
- **Deflator e preço** — `preco_soja_real` vira `preco_{cultura}_real`; a lógica
  de preço implícito (valor/quantidade do SIDRA) é a mesma, só o produto muda.
