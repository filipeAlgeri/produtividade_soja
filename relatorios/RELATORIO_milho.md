# Projeção do Milho Gaúcho — Relatório da Fase 1

Aplicação do mesmo pipeline da soja ([`RELATORIO.md`](RELATORIO.md)) ao **milho
em grão** do RS, com as janelas fenológicas e limiares próprios da cultura
(`culturas.py`). Dados 100 % públicos (SIDRA/IBGE tabela 1612, categoria C81
2711; INMET). Clima reaproveitado da coleta da soja.

| | |
|---|---|
| Cobertura | 2008–2023 · 491 municípios · 5.915 observações município-ano |
| Alvo | rendimento (kg/ha) → produção (t) |
| Método | efeitos fixos por município + Monte Carlo, alvo em log-rendimento |
| Validação | backtest walk-forward 2016–2023 |
| Janela crítica | **dez (Y-1) – jan (Y)** (pendoamento/polinização) |
| Limiar de calor | 32 °C (contra 34 °C na soja) |

---

## 1. A projeção

| Safra | Produção mediana | P10–P90 | Rendimento | Área colhida |
|---|---|---|---|---|
| 2024 | **6,5 Mt** | 4,6 – 7,8 Mt | 7.913 kg/ha | 0,83 Mha |
| 2025 | **7,0 Mt** | 4,9 – 8,4 Mt | 8.268 kg/ha | 0,85 Mha |
| 2026 | **7,5 Mt** | 5,3 – 9,1 Mt | 8.515 kg/ha | 0,88 Mha |

A faixa P10–P90 é larga (~±25 % na produção): o milho gaúcho é mais exposto à
seca de verão que a soja, e a mediana supõe clima próximo do normal.

**Alerta:** a tendência tecnológica estimada é de **+4,3 %/ano** no rendimento
(contra +2,2 %/ano na soja) — coerente com a série (o rendimento estadual saiu
de ~3.800 kg/ha em 2008 para ~7.500 em 2019), mas íngreme para extrapolar três
anos à frente. Convém conferir os níveis do SIDRA/PAM contra a CONAB antes de
usar o número.

---

## 2. O que a validação mostrou

### Rendimento (erro municipal, kg/ha)

| Modelo | RMSE | MAE | Viés |
|---|---|---|---|
| Persistência (ano anterior) | 2.116 | 1.539 | +268 |
| Só-tendência (sem clima) | 2.426 | 1.932 | +1.298 |
| **Modelo (efeito fixo + tendência + clima)** | **2.034** | **1.559** | **+655** |

O modelo com clima **bate os dois baselines em RMSE** — o critério de aceite da
Fase 1. Mas a margem é fina: a persistência empata em MAE e tem menos viés. O
sinal do clima no milho é mais fraco que na soja:

- **R² *within* = 0,31** (soja: 0,59); resíduo típico **±36 %** (soja: ±24 %).
- A dispersão de rendimento entre municípios é muito maior — lavoura
  tecnificada/irrigada no S/SO convive com produção de subsistência no NO. Os
  efeitos fixos absorvem parte disso, mas não a variação intra-município.

### Erro na produção estadual, por ano de teste

| 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---|---|---|---|---|---|---|
| +16,7 % | −2,2 % | +12,2 % | +0,4 % | **+38,1 %** | **+38,1 %** | +13,1 % | −10,7 % |

Mesma falha da soja: as secas de La Niña (2019/20 e 2020/21) são **super-previstas
em ~+38 %**. O milho, com janela crítica em dez–jan, é atingido em cheio pelo
veranico de janeiro dessas safras, e nenhuma feature disponível captura o quão
severa e localizada foi a estiagem.

### Área colhida

| Método | MAPE municipal | Viés estadual |
|---|---|---|
| Média dos últimos 3 anos | 37,9 % | +5,2 % |
| **Tendência log-linear amortecida** | **26,4 %** | **−1,5 %** |

A tendência amortecida vence mesmo numa cultura de **área em declínio** — o
estimador aceita inclinação negativa sem ajuste. O MAPE (26 %) é bem maior que
na soja (11 %): a área de milho por município é volátil (muitos produtores
pequenos entram e saem da cultura ano a ano). A razão área colhida/plantada
fica em ~0,97–1,00 em toda a série (mínimo 0,90 em 2012, seca severa), então
**não se modela abandono** — igual à soja.

---

## 3. Decisões e diferenças em relação à soja

| Item | Soja | Milho | Comentário |
|---|---|---|---|
| Janela crítica | jan–fev | **dez–jan** | Polinização do milho é ~1 mês antes do enchimento de grão da soja. Correlações confirmam: chuva dez–jan e contagem de dias secos são os sinais mais fortes. |
| Limiar de calor | 34 °C | **32 °C** | Estresse térmico na polinização começa mais cedo. |
| Regime de área | expansão | **declínio** | Só muda a mensagem de diagnóstico; o modelo de área é o mesmo. |
| Alvo (log vs nível) | log vence | **quase empate** | No milho o alvo aditivo tem RMSE um pouco menor (1.926 vs 2.034), mas **mais viés** (+726 vs +655). Mantido o **log** como padrão (menos viés, melhor extrapolação para secas). `--nivel` inverte. |

**Ruído de colinearidade:** o coeficiente de `deficit_x_calor` saiu **positivo**
(+0,0005) no milho — sinal contrário ao esperado e ao da soja. Com seca e calor
fortemente correlacionados na janela crítica, o termo de interação e o de
déficit puro disputam o mesmo efeito. Não compromete o backtest (o modelo ainda
bate os baselines), mas é candidato a poda num conjunto de features específico
para o milho.

---

## 4. Limitações

- **Tendência íngreme (+4,3 %/ano)** — extrapolação de 3 anos é frágil; validar
  níveis contra a CONAB.
- **Secas de La Niña super-previstas** (~+38 %) — o mesmo resíduo estrutural da
  soja, provavelmente falta de *feature* (umidade de solo em grade fina, o quão
  localizada foi a estiagem).
- **Resíduo alto (±36 %)** — a variância de rendimento do milho no RS é grande e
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
