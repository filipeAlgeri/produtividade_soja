# Projeção do Trigo Gaúcho — Relatório da Fase 2

O trigo é o caso **estruturalmente diferente** do pipeline: cultura de inverno,
safra toda dentro do ano civil, e riscos climáticos **invertidos** em relação à
soja e ao milho — não é seca de verão, é **geada** e **excesso de chuva** na
floração e na colheita. Dados 100 % públicos (SIDRA/IBGE tabela 1612, categoria
C81 2716; INMET). Clima reaproveitado.

| | |
|---|---|
| Cobertura | 2008–2023 · 397 municípios · 4.422 observações município-ano |
| Alvo | rendimento **kg/ha** (resposta aditiva — ver § 3) → produção (t) |
| Método | efeitos fixos por município + Monte Carlo |
| Validação | backtest walk-forward 2016–2023 |
| Janela crítica | **set – out (Y)** (espigamento/floração), tudo no ano da safra |
| Riscos | geada na floração · chuva na floração (giberela) · chuva na colheita (germinação na espiga) · calor no enchimento |

---

## 1. A projeção

| Safra | Produção mediana | P10–P90 | Rendimento | Área colhida |
|---|---|---|---|---|
| 2024 | **4,5 Mt** | 3,9 – 5,3 Mt | 2.714 kg/ha | 1,67 Mha |
| 2025 | **5,1 Mt** | 4,3 – 6,0 Mt | 2.715 kg/ha | 1,87 Mha |
| 2026 | **5,8 Mt** | 4,8 – 7,1 Mt | 2.755 kg/ha | 2,14 Mha |

**A área projetada é o ponto fraco** (ver § 4): a tendência amortecida
extrapola a expansão forte de 2020–2022 e projeta ~1,7 Mha para 2024, quando a
área de fato recuou depois da frustração de 2023. O número de rendimento
(clima normal) é sólido; o de produção herda o viés da área.

---

## 2. O que a validação mostrou

### Rendimento (erro municipal, kg/ha)

| Modelo | RMSE | MAE | Viés |
|---|---|---|---|
| Persistência (ano anterior) | 1.163 | 974 | −11 |
| Só-tendência (sem clima) | 885 | 757 | −106 |
| **Modelo (efeito fixo + tendência + clima)** | **753** | **625** | **−2** |

O modelo com clima **domina os dois baselines** com folga — e aqui a margem é
grande, ao contrário do milho. A persistência é péssima para o trigo (RMSE
1.163): o rendimento oscila demais de um ano para o outro (frustração total em
2014, 2017, 2023; safras cheias em 2013, 2016, 2019, 2022) e o ano anterior não
informa quase nada. **É a cultura onde o clima mais agrega.**

R² *within* = 0,33; resíduo típico **±25 %** (602 kg/ha sobre ~2.400).

### Coeficientes (alvo aditivo, kg/ha)

| Variável | Coef. | Leitura |
|---|---|---|
| `dias_geada_critico_d` | **−50** | cada dia de geada (mín. ≤ 2 °C) na floração custa ~50 kg/ha |
| `temp_max_critico_c` | **−131** | cada °C de máxima média set–out encurta o enchimento |
| `precip_critico_mm` | **−1,5** | chuva na floração → giberela/fusariose |
| `precip_colheita_mm` | **−0,9** | chuva na colheita → germinação na espiga, queda do PH |
| `ano_c` | +30 | ganho tecnológico ~30 kg/ha/ano |

**Os quatro sinais climáticos batem a teoria agronômica** — chuva e calor
entram *negativos*, o oposto da soja. A parametrização de cultura de inverno
(janelas sem deslocamento de ano + feature de geada diária a partir de `tmin`)
funcionou de primeira.

**Detalhe do painel:** a correlação *bruta* de rendimento com dias de geada é
~0 (municípios frios do S/SE do estado têm mais geada *e* trigo estruturalmente
diferente). Só depois do efeito fixo de município o sinal negativo aparece
(−50 kg/ha). É o argumento para usar painel e não regressão simples.

### Erro na produção estadual, por ano de teste

| 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---|---|---|---|---|---|---|
| −25,6 % | **+59,3 %** | +3,5 % | −25,2 % | +37,9 % | −3,5 % | −5,9 % | +4,8 % |

Erros anuais maiores que soja/milho — trigo é intrinsecamente mais difícil.
Mas em **2023** (desastre de chuva na colheita, El Niño) o modelo acertou
(+4,8 %) enquanto só-tendência errou +65 % e persistência +98 %: as features de
chuva na floração e na colheita capturaram o evento. As piores falhas (2017
+59 %, 2016/2019 −25 %) parecem falta de *feature* — pressão de doença não é só
o total de chuva, e há acamamento e geada tardia pontual que o dado mensal/de
estação não resolve.

### Área colhida

| Método | MAPE municipal | Viés estadual |
|---|---|---|
| Média dos últimos 3 anos | 51,4 % | −4,9 % |
| **Tendência log-linear amortecida** | **39,8 %** | −4,6 % |

Ambos ruins. A área de trigo por município é **muito volátil** — a decisão de
semear é anual, com baixo custo afundado, e compete com pousio, aveia, canola e
com a janela do milho safrinha. Nenhum dos dois métodos serve bem; a tendência
é só marginalmente melhor. Ver § 4.

---

## 3. Decisões e diferenças em relação a soja/milho

| Item | Soja / Milho | Trigo |
|---|---|---|
| Deslocamento de ano | safra a cavaleiro (out/Y-1 … abr/Y) | **tudo em Y** (jun–dez) — testou a parametrização da Fase 0 |
| Janela crítica | jan–fev / dez–jan | **set–out** (espigamento/floração) |
| Sinal da chuva no crítico | **positivo** (falta d'água derruba) | **negativo** (excesso → doença) |
| Feature dominante | déficit hídrico rectificado | **geada + chuva + calor**, todos negativos |
| Déficit hídrico do ciclo | termo central do modelo | **não usado** (não faz sentido no inverno) |
| Alvo (log vs nível) | log (soja) / quase-empate (milho) | **nível** — log tinha viés −134 vs −2 do aditivo; `alvo_log=False` na config |
| Limiar de calor | 34 / 32 °C | 30 °C (dia quente no enchimento de out) |
| Regime de área | expansão / declínio | **volátil** |

### Features novas (só cultura de inverno)

`features_intrasafra.py` ganhou um bloco condicional (`cultura.perfil ==
"inverno"`) que adiciona, a partir do `tmin`/chuva diários:
`dias_geada_critico_d` (dias com mínima ≤ 2 °C na floração) e
`dias_chuva_forte_critico_d` (dias com > 20 mm na floração). Soja e milho não
são afetados — os painéis dessas culturas ficam byte a byte iguais.

---

## 4. Limitações

- **Área super-projetada** — a tendência amortecida extrapola a expansão
  2020–2022 e não vê a retração de 2024 pós-frustração de 2023. É o maior erro
  da projeção de produção. O modelo de **resposta de oferta ao preço** (Nerlov)
  é o candidato óbvio — e é justamente o que **não foi implementado** aqui
  (`projetar_area` não tem termo de preço). Para a soja esse modelo perdeu no
  backtest (elasticidade ~0), mas o trigo é o caso onde ele pode ganhar: é o
  **próximo passo prioritário** (§ 5).
- **Preço no modelo de rendimento: testado e rejeitado.** Anexar
  `preco_trigo_real` às features de rendimento piora tudo (RMSE 753 → 885, viés
  −2 → +216). Esperado — preço não é driver de rendimento.
- **ONI: testado e rejeitado.** `oni_son` nas features piora o backtest (RMSE
  753 → 782, viés −2 → −251). A hipótese de que a teleconexão ENSO seria mais
  forte na primavera gaúcha **não se confirmou** como ganho preditivo — o
  mesmo veredito da soja no verão.
- **Falhas de 2016/2017/2019** (~±25–60 % na produção estadual) — provável
  falta de feature de doença, acamamento e geada tardia localizada.
- **Resíduo ±25 %**, clima por proximidade de estação — herdado do pipeline.

---

## 5. Próximos passos

1. **Modelo de área com preço (Nerlov) para o trigo** — adicionar um termo de
   elasticidade da área semeada ao preço real defasado em `projetar_area`, com
   backtest walk-forward contra a tendência amortecida. É a única mudança com
   chance real de mover o erro de produção do trigo.
2. Testar `dias_chuva_forte_critico_d` (já no painel) no lugar de
   `precip_critico_mm` — correlação bruta parecida, pode capturar melhor o
   evento de giberela.
3. Feature de **geada tardia** (dias de geada em out, depois do espigamento
   pleno) separada da geada de set.
