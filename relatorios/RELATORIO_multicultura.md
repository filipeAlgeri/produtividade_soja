# Síntese Multicultura — Soja, Milho e Trigo no RS (Fase 3)

> **Versão visual (interativa):**
> https://claude.ai/code/artifact/4aa00818-9b82-4973-8673-53d673ab0131

Consolidação das três culturas no mesmo pipeline (coleta → pareamento → EDA →
modelagem → projeção probabilística, tudo em backtest walk-forward). Um único
módulo de configuração (`culturas.py`) e um script por etapa, parametrizados
por `--cultura`. O clima (INMET) é coletado uma vez e compartilhado.

Relatórios por cultura: [`RELATORIO.md`](RELATORIO.md) ·
[`RELATORIO_milho.md`](RELATORIO_milho.md) · [`RELATORIO_trigo.md`](RELATORIO_trigo.md).
Reproduzir esta síntese: `python sintese_multicultura.py` (saídas em
`sintese_output/`).

---

## 1. As três projeções (safra 2025, mediana Monte Carlo)

| Cultura | Rendimento | Área colhida | Produção (P50) | P10–P90 |
|---|---|---|---|---|
| **Soja** | 3.222 kg/ha | 6,66 Mha | **21,4 Mt** | 13,0 – 23,0 Mt |
| **Milho** | 7.344 kg/ha | 0,82 Mha | **6,0 Mt** | 4,3 – 6,9 Mt |
| **Trigo** | 2.772 kg/ha | 1,49 Mha | **4,1 Mt** | 3,6 – 4,7 Mt |

Rendimento na premissa de clima próximo do normal; a faixa vem de reamostrar
anos de clima históricos. As três séries 2025–2027 estão em
`projecao_output/<cultura>/projecao_estadual.csv`.

---

## 2. Comparativo dos modelos de rendimento

| Cultura | Alvo | R² *within* | Resíduo | RMSE modelo | RMSE só-tend. | RMSE persist. | Ganho vs. melhor baseline | Área: MAPE (tendência) |
|---|---|---|---|---|---|---|---|---|
| Soja | log | **0,56** | ±25 % | **648** | 923 | 1.041 | **−30 %** | 13 % |
| Milho | log | 0,25 | ±37 % | 2.236 | 2.433 | 2.233 | ≈0 % | 26 % |
| Trigo | nível (kg/ha) | 0,32 | ±25 % | 695 | 790 | 1.089 | −12 % | 40 % |

Leitura:

- **Soja é o caso mais fácil** — o clima explica 56 % da variação intra-município
  do log-rendimento e corta o erro em 30 % sobre o melhor baseline ingênuo.
- **Trigo é onde o clima mais *precisa* entrar** — a persistência é péssima (RMSE
  1.089: o rendimento oscila demais de ano para ano), então o modelo climático
  adiciona muito valor mesmo com R² *within* de só 0,32.
- **Milho é o mais difícil** — o clima não supera a persistência (RMSE 2.236 vs
  2.233 — praticamente empate). A variância de rendimento do milho gaúcho é
  grande e em boa parte não climática (manejo, cultivar, irrigação, escala).
  Resíduo ±37 %.
- **Projeção de área**: fácil para a soja (MAPE 13 %, expansão estrutural
  previsível), difícil para milho e trigo (26 % e 40 %) — área volátil no nível
  municipal.

O alvo do modelo (log vs. nível) foi decidido por backtest, cultura a cultura:
**log** vence na soja (resposta multiplicativa à seca), **nível** vence no trigo;
no milho é quase empate, log mantido.

---

## 3. Os drivers de clima — e a inversão de sinal

Coeficientes do estimador *within* (efeito fixo de município). Soja e milho em
log-rendimento; trigo em kg/ha.

| Driver | Soja | Milho | Trigo |
|---|---|---|---|
| Déficit hídrico do ciclo (mm abaixo do normal) | −0,0007 | −0,0007 | — |
| Déficit × dias de calor | −0,0036 | +0,0002 | — |
| Dias secos na janela ampla | −0,0096 | −0,0065 | — |
| Dias de calor na janela ampla | −0,0169 | −0,0176 | — |
| **Dias de geada na floração** | — | — | **−65 kg/ha/dia** |
| **Chuva na floração (mm)** | — | — | **−1,6** |
| **Chuva na colheita (mm)** | — | — | **−0,9** |
| Calor na janela crítica (°C) | — | — | −126 |
| Tendência tecnológica (por ano) | +1,8 % | +3,0 % | +32 kg/ha |

**A chuva troca de sinal.** Para soja e milho (verão) o que derruba o
rendimento é a *falta* de água e o calor — a não-linearidade central é o
**déficit hídrico rectificado** (só a chuva abaixo do normal penaliza). Para o
trigo (inverno) o problema é o **excesso**: chuva na floração traz giberela,
chuva na colheita germina o grão na espiga; e a **geada** na floração é o risco
que não existe no verão. Nenhum ajuste de código foi preciso além de trocar as
janelas e ligar `perfil="inverno"` — o mesmo estimador serve as três.

**Curiosidade metodológica:** no trigo, a correlação *bruta* entre rendimento e
dias de geada é ~0 (municípios frios do sul têm mais geada *e* trigo
estruturalmente melhor). O sinal negativo (−50 kg/ha/dia) só aparece depois do
efeito fixo de município. É o argumento para usar painel, não regressão simples.

**A tendência tecnológica difere muito**: milho +3,0 %/ano (adoção acelerada de
híbridos enquanto a produção se concentra em lavoura tecnificada), soja
+1,8 %/ano, trigo +32 kg/ha/ano (~1,3 %). A do milho é íngreme para extrapolar
— ver `RELATORIO_milho.md`.

---

## 4. Competição por área

Área colhida estadual (milhões de ha):

| Ano | Soja | Milho | Trigo |
|---|---|---|---|
| 2000 | 3,00 | 1,49 | 0,55 |
| 2012 | 4,16 | 1,01 | 0,96 |
| 2024 | 6,50 | 0,80 | 1,33 |

- **Soja mais que dobrou** (3,0 → 6,5 Mha) — a expansão estrutural que o modelo
  de área por tendência amortecida capta bem.
- **Milho grão caiu quase pela metade** (1,5 → 0,8 Mha). A participação do milho
  na área de grãos de **verão** (soja + milho) foi de **33 % (2000) para 11 %
  (2024)** — a soja tomou o lugar do milho no verão gaúcho.
- **Trigo mais que dobrou** (0,55 → 1,33 Mha), muito volátil. A razão *área de
  trigo(Y) / área de soja(Y)* — proxy de dupla safra de inverno sobre a lavoura
  de verão — subiu de **18 % para 20 %**, com picos acompanhando o preço (boom
  2020–2022).

### Substituição soja ↔ milho no nível municipal

Correlação, dentro de cada município, entre a variação anual de log-área de soja
e a de milho:

| | valor |
|---|---|
| r *pooled* (todas as observações) | **+0,05** |
| r mediano por município | **−0,07** |
| municípios com r < 0 | 59 % de 416 |

O r *pooled* ~0 esconde o que o r municipal mostra: em **6 de cada 10
municípios** as duas culturas se movem em **sentidos opostos** ano a ano — quando
uma sobe, a outra cede. O efeito é fraco (−0,07) porque a substituição
soja-por-milho é sobretudo uma **tendência estrutural de 20 anos**, não uma troca
de portfólio anual; choques comuns de ano bom / ano ruim (que expandem ou
contraem as duas ao mesmo tempo) diluem o sinal no dado agrupado.

---

## 5. O que generalizou e o que cada cultura exigiu

| Camada | Reaproveitada como está | Precisou de cultura |
|---|---|---|
| Coleta INMET (clima) | ✅ 100 % — coletado uma vez | — |
| Coleta SIDRA/PAM | ✅ | só o código da categoria C81 |
| Pareamento município ↔ estação | ✅ | — |
| EDA / modelagem OLS+painel | ✅ | rótulos e caminhos |
| Features por janela fenológica | estrutura | janelas, limiares, deslocamento de ano; bloco de geada só p/ inverno |
| Projeção (within + Monte Carlo + backtest) | ✅ | conjunto de features, alvo log/nível, regime de área |

**Testado nas três e rejeitado** (mantém a régua da soja): ONI como preditor de
rendimento; preço no modelo de rendimento; modelo Nerlove de preço para a área
(no trigo a elasticidade é real, ~0,52, mas perde da tendência no backtest —
`RELATORIO_trigo.md` § 4).

**Resíduo estrutural comum a soja e milho:** as secas de La Niña (2019/20 e
2020/21) são super-previstas em +35 a +40 % na produção estadual das duas
culturas. É o mesmo buraco — provável falta de *feature* de umidade de solo em
grade fina (ERA5-Land), não de forma funcional.

---

## 6. Próximos passos

1. **ERA5-Land** (umidade de solo ~9 km) — o único candidato com chance de mover
   o resíduo das secas de La Niña, que atinge soja e milho igual.
2. **Nerlove menos ingênuo para a área do trigo** — expectativa de preço melhor,
   preço estadual + repartidor espacial, correção de Nickell (o sinal existe).
3. **Modelo de alocação de área verão** (soja vs. milho) — um painel
   município-ano com *share* da área de grãos e um logit/Dirichlet do share em
   função de preços relativos e tendência. É pesquisa nova, mas a § 4 mostra que
   há sinal municipal (r −0,10, 61 % negativo) para explorar.
