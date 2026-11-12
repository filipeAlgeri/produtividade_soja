# Projeção do Milho Gaúcho — Relatório da Fase 1

Aplicação do mesmo pipeline da soja ([`RELATORIO.md`](RELATORIO.md)) ao **milho
em grão** do RS, com as janelas fenológicas e limiares próprios da cultura
(`culturas.py`). Dados 100 % públicos (SIDRA/IBGE tabela 1612, categoria C81
2711; INMET). Clima reaproveitado da coleta da soja.

| | |
|---|---|
| Cobertura | 2008–2024 · 495 municípios · 6.364 observações município-ano |
| Alvo | rendimento (kg/ha) → produção (t) |
| Método | efeitos fixos por município + Monte Carlo, alvo em log-rendimento |
| Validação | backtest walk-forward 2017–2024 |
| Janela crítica | **dez (Y-1) – jan (Y)** (pendoamento/polinização) |
| Limiar de calor | 32 °C (contra 34 °C na soja) |

---

## 1. A projeção

| Safra | Produção mediana | P10–P90 | Rendimento | Área colhida |
|---|---|---|---|---|
| 2025 | **6,0 Mt** | 4,3 – 6,9 Mt | 7.344 kg/ha | 0,82 Mha |
| 2026 | **6,3 Mt** | 4,6 – 7,3 Mt | 7.479 kg/ha | 0,84 Mha |
| 2027 | **6,7 Mt** | 4,9 – 7,8 Mt | 7.648 kg/ha | 0,87 Mha |

A faixa P10–P90 é larga (~±22 % na produção): o milho gaúcho é mais exposto à
seca de verão que a soja, e a mediana supõe clima próximo do normal.

**Alerta:** a tendência tecnológica estimada é de **+3,0 %/ano** no rendimento
(contra +1,8 %/ano na soja) — coerente com a série (o rendimento estadual saiu
de ~3.800 kg/ha em 2008 para ~7.500 em 2019 e ficou nessa faixa desde então),
mas ainda assim frágil para extrapolar três anos à frente. Convém conferir os
níveis do SIDRA/PAM contra a CONAB antes de usar o número.

---

## 2. O que a validação mostrou

### Rendimento (erro municipal, kg/ha)

| Modelo | RMSE | MAE | Viés |
|---|---|---|---|
| Persistência (ano anterior) | 2.233 | 1.642 | +191 |
| Só-tendência (sem clima) | 2.433 | 1.945 | +1.350 |
| **Modelo (efeito fixo + tendência + clima)** | **2.236** | **1.748** | **+891** |

O modelo com clima **não bate mais os dois baselines em RMSE** — fica
praticamente empatado com a persistência (2.236 vs 2.233) e continua batendo
só-tendência. A margem que já era fina na Fase 1 desapareceu com 2024 na
amostra. O sinal do clima no milho é mais fraco que na soja:

- **R² *within* = 0,25** (soja: 0,56); resíduo típico **±37 %** (soja: ±25 %).
- A dispersão de rendimento entre municípios é muito maior — lavoura
  tecnificada/irrigada no S/SO convive com produção de subsistência no NO. Os
  efeitos fixos absorvem parte disso, mas não a variação intra-município.

### Erro na produção estadual, por ano de teste

| 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|
| −1,8 % | +12,1 % | +0,7 % | **+37,1 %** | **+36,9 %** | +12,2 % | −11,0 % | **+52,3 %** |

Mesma falha da soja: as secas de La Niña (2019/20 e 2020/21) continuam
**super-previstas em ~+37 %**. O milho, com janela crítica em dez–jan, é
atingido em cheio pelo veranico de janeiro dessas safras, e nenhuma feature
disponível captura o quão severa e localizada foi a estiagem. **2024 entrou
como o pior ano da série (+52,3 %)** — bem maior que qualquer erro anterior, e
sem uma explicação climática óbvia (não foi um ano de seca); é um sinal de que
o modelo de milho precisa de mais atenção antes de ser usado com confiança.

### Área colhida

| Método | MAPE municipal | Viés estadual |
|---|---|---|
| Média dos últimos 3 anos | 36,0 % | +2,0 % |
| **Tendência log-linear amortecida** | **26,0 %** | **−2,7 %** |

A tendência amortecida vence mesmo numa cultura de **área em declínio** — o
estimador aceita inclinação negativa sem ajuste. O MAPE (26 %) é bem maior que
na soja (13 %): a área de milho por município é volátil (muitos produtores
pequenos entram e saem da cultura ano a ano). A razão área colhida/plantada
fica em ~0,97–1,00 em toda a série (mínimo 0,90 em 2012, seca severa), então
**não se modela abandono** — igual à soja.

### Investigação do viés (2026-11)

Três hipóteses testadas no mesmo backtest walk-forward 2017–2024:

| Variante | RMSE | Viés | Erro estadual médio | Cobertura P10–P90 | CRPS |
|---|---|---|---|---|---|
| Base (tendência linear, +3,0 %/ano) | 2.236 | +891 | 20,5 % | 67 % | 23,5 % |
| + excesso hídrico no ciclo | 2.251 | +918 | 20,7 % | 67 % | 23,2 % |
| − `deficit_x_calor` | 2.231 | +922 | 20,5 % | 67 % | 23,6 % |
| Joelho K=6 | **1.886** | **+212** | **11,6 %** | **83 %** | **14,6 %** |
| Joelho K=8 / K=10 | 1.984 / 2.089 | +471 / +666 | 14,4 / 17,4 % | 67 % | 17,3 / 20,1 % |

Excesso de chuva e a poda do termo com sinal trocado não mudam nada. O joelho
(inclinação própria nos últimos K anos) parecia resolver — **mas reprovou nas
duas safras que o modelo previu sem ter visto**, conferidas na CONAB (equiv.
SIDRA pela razão média 1,013):

| Safra | CONAB (equiv.) | Linear | Joelho K=6 | K=8 | K=10 |
|---|---|---|---|---|---|
| 2024/25 | 7.692 | **7.383 (−4 %) ✓** | 5.272 (−31 %) ✗ | 5.552 (−28 %) ✗ | 5.983 (−22 %) ✗ |
| 2025/26 | 7.456 | **7.279 (−2 %) ✓** | 5.171 (−31 %) ✗ | 5.354 (−28 %) ✗ | 5.778 (−23 %) ✗ |

Leitura: as safras de teste do backtest (2020–2024) concentram as quebras de
seca que o clima do modelo **subestima**; o termo de tendência recente absorve
esse erro como se fosse uma queda de patamar, o que "acerta" o backtest e erra
o nível assim que vêm safras normais. **Mantida a tendência linear única.** O
viés do backtest fica documentado como consequência da resposta atenuada à
seca severa — o mesmo resíduo estrutural da soja (provável erro de medida do
clima por estação mais próxima, que encolhe os coeficientes), e não da
tendência. A correção de verdade passa por um clima melhor medido (grade
fina; ver próximos passos do `RELATORIO.md`).

---

## 3. Decisões e diferenças em relação à soja

| Item | Soja | Milho | Comentário |
|---|---|---|---|
| Janela crítica | jan–fev | **dez–jan** | Polinização do milho é ~1 mês antes do enchimento de grão da soja. Correlações confirmam: chuva dez–jan e contagem de dias secos são os sinais mais fortes. |
| Limiar de calor | 34 °C | **32 °C** | Estresse térmico na polinização começa mais cedo. |
| Regime de área | expansão | **declínio** | Só muda a mensagem de diagnóstico; o modelo de área é o mesmo. |
| Alvo (log vs nível) | log vence | **quase empate** | No milho o alvo aditivo tem RMSE um pouco menor (2.088 vs 2.236), mas **mais viés** (+933 vs +891). Mantido o **log** como padrão (menos viés, melhor extrapolação para secas). `--nivel` inverte. |

**Ruído de colinearidade:** o coeficiente de `deficit_x_calor` saiu **positivo**
(+0,0002) no milho — sinal contrário ao esperado e ao da soja. Com seca e calor
fortemente correlacionados na janela crítica, o termo de interação e o de
déficit puro disputam o mesmo efeito. Não compromete o backtest (o modelo ainda
bate os baselines), mas é candidato a poda num conjunto de features específico
para o milho.

---

## 4. Limitações

- **O modelo climático não bate mais a persistência em RMSE** (2.236 vs 2.233,
  com 2024 na amostra) — continua batendo só-tendência, mas a vantagem sobre o
  baseline mais simples que havia na Fase 1 desapareceu.
- **Tendência ainda relevante (+3,0 %/ano)** — extrapolação de 3 anos é frágil;
  validar níveis contra a CONAB.
- **Secas de La Niña super-previstas** (~+37 %) — o mesmo resíduo estrutural da
  soja, provavelmente falta de *feature* (umidade de solo em grade fina, o quão
  localizada foi a estiagem). **2024 somou um erro ainda maior (+52 %) sem ser
  ano de seca** — motivo novo de atenção, ainda sem explicação.
- **Resíduo alto (±37 %)** — a variância de rendimento do milho no RS é grande e
  em boa parte não climática (manejo, cultivar, irrigação, escala).
- **PAM não separa 1ª e 2ª safra** — no RS a 2ª safra de milho é marginal, então
  a tabela 1612 serve; registrar a premissa se isso mudar.
- **Clima por proximidade de estação**, não interpolado — herdado do pipeline da
  soja.

---

## 5. Próximos passos possíveis

- Conjunto de features específico do milho: podar `deficit_x_calor`, testar
  `precip_semeadura_mm` (o milho é mais sensível à água na implantação que a
  soja).
- Testar `--nivel` como padrão para o milho se a redução de RMSE se confirmar
  com mais anos.
- ERA5-Land / umidade de solo em grade fina — o único candidato com chance de
  mover o erro das secas de La Niña (vale para as duas culturas).
