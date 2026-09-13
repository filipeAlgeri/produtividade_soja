# Plano — Site de Informações Agrícolas do RS

Transformar o pipeline atual (coleta → limpeza → modelagem → projeção de safra
para soja, milho e trigo no RS) em um **site público** onde o visitante possa:

1. **Séries históricas por cultura** (soja, milho, trigo) — rendimento (kg/ha),
   área plantada e colhida (ha), quantidade produzida (t) e valor da produção
   (R$), a **nível estadual e municipal**, 2000–2023.
2. **Áreas plantadas** — a mesma série de área, com destaque para a disputa de
   área no verão (soja × milho) e a série de trigo no inverno.
3. **Preços** — temos, sim, histórico de preço, exibido **a nível estadual**
   (o preço implícito é ruidoso em municípios pequenos; no nível municipal
   mostramos só valor da produção):
   - **preço implícito** = valor da produção ÷ quantidade produzida, para as três
     culturas (SIDRA/PAM);
   - **preço real da soja** já deflacionado pelo IPCA (`preco_soja_real` no
     painel de features);
   - **ONI** (El Niño / La Niña) como contexto climático.
4. **Clima no RS** — climatologia mensal (precipitação e temperatura), séries
   anuais e, por município, o clima da estação meteorológica pareada e os
   índices intra-safra (dias secos, dias de calor, geadas, déficit hídrico).
5. **Previsões de colheita do ano corrente** — distribuição P10 / P50 / P90 de
   rendimento, área e produção (estadual e municipal), com o *backtest*
   walk-forward como aval de credibilidade.

Decisões já tomadas: **site estático** com JSON pré-computado, hospedagem
gratuita; **MVP** = estadual completo + municipal por gráfico/tabela pesquisável
(mapa coroplético entrou na v2, ver § 3 e § 6); previsões **exibidas** (pré-computadas, sem
recálculo pelo usuário); domínio **safra-clima-rs.com.br** (já registrado);
repositório **público**; frontend em **Astro**; disclaimer/licença explícitos
no rodapé e na página de metodologia. Ver § 8 para o fechamento de todas as
decisões, incluindo analytics.

---

## 1. Por que site estático resolve

Os dados de base mudam **uma vez por ano** (SIDRA/PAM publica a safra fechada;
o INMET consolida o histórico). Não há nada dinâmico por visitante. Então:

- **Nenhum servidor para manter.** O site é um punhado de arquivos HTML/JS/JSON
  servidos de um CDN.
- **Grátis de verdade e sem limite prático de uso** — Cloudflare Pages ou
  GitHub Pages não cobram por banda em um site desse porte.
- **Carrega instantâneo** e não "dorme" como um free tier de backend.
- **Reprodutível**: o site é uma função pura dos CSVs versionados no repo.

A arquitetura tem **três camadas** e uma **costura** entre elas:

```
  pipeline/ (Python, anual)        →  já existe
        │  gera CSVs
        ▼
  dados/*.csv  (versionados no git)
        │
        ▼
  site/build_dados.py  (Python, novo, fino)   →  lê CSV, escreve JSON
        │
        ▼
  ─────────── CONTRATO DE DADOS (JSON com schema estável) ───────────   ◄── a costura
        │
        ▼
  site/src/  (frontend estático, novo)  →  só conhece o JSON
        │
        ▼
  Cloudflare Pages / GitHub Pages   (deploy via GitHub Actions)
```

**A costura é o contrato de dados** (os arquivos JSON e o formato deles). O
frontend só sabe ler esse JSON. *Como* o JSON é gerado — uma vez por ano na mão,
ou toda semana por um job agendado — fica escondido atrás da costura. Essa é a
resposta à sua pergunta sobre o futuro (§ 7).

---

## 2. O contrato de dados (`site/build_dados.py`) — ✅ implementado (Fase 1)

Schema completo e atualizado em [`site/CONTRATO.md`](../site/CONTRATO.md); a
tabela abaixo é só um resumo (2 desvios do esboço original, ambos por
simplicidade e documentados no CONTRATO: clima municipal ficou embutido em
`serie/{cultura}.json` em vez de um `clima/municipal.json` à parte — os campos
de clima intra-safra dependem da janela fenológica de cada cultura, então não
dá para compartilhar um arquivo entre as três; e `municipios.json` ainda não
tem lat/lon, porque o mapa é v2).

| Arquivo JSON | Conteúdo | Tamanho gzip (real) |
|---|---|---|
| `data/meta.json` | culturas, anos cobertos, data de geração, fontes | < 1 KB |
| `data/municipios.json` | `[{codigo, nome}]`, 497 municípios | 5 KB |
| `data/estadual/{cultura}.json` | série anual estadual: área, produção, rendimento ponderado, valor da produção (nominal + real), preço implícito (nominal + real) | 1 KB cada |
| `data/serie/{cultura}.json` | série anual por município: SIDRA + clima intra-safra da janela da cultura | 192–308 KB cada |
| `data/clima/estadual.json` | climatologia mensal (P10–P90) + série anual estadual | 1 KB |
| `data/previsoes/{cultura}.json` | projeção estadual + municipal (P10/P50/P90) + backtest (RMSE/MAE/viés) | 37–47 KB cada |
| `data/sintese.json` | comparação entre as três culturas | 1 KB |

Build roda em segundos (`cd site && python build_dados.py`, só depende de
`pandas` + `pipeline/culturas.py`/`caminhos.py` para a lista de culturas e as
raízes de `dados/`/`resultados/` — não roda nenhuma etapa pesada). O JSON
gerado (`site/public/data/`) é gitignored: recriável a qualquer momento, o CI
da Fase 3 regenera antes de cada deploy.

Regras do contrato (para não quebrar o frontend quando os dados evoluírem):

- **Campos só são adicionados, nunca renomeados/removidos** sem bump de versão em
  `meta.json`.
- Todo número vem **já calculado e arredondado** (nada de o frontend fazer
  regressão ou ponderação).
- Valores ausentes = `null`, nunca `0` nem `""`.
- O frontend **busca (`fetch`) o JSON em runtime**, não embute no bundle — assim
  um dado novo só precisa reexportar o JSON, sem rebuildar o frontend.

Os PNGs de diagnóstico já existentes (`resultados/eda/`, `resultados/modelo/`)
entram no MVP como imagens de "ficha técnica" na página de metodologia; podem
virar gráficos interativos na v2.

---

## 3. O frontend (`site/src/`) — ✅ implementado (Fase 2)

Stack: [Astro](https://astro.build) 7 (HTML estático, zero JS por padrão) +
[ECharts](https://echarts.apache.org) 6 via **import modular**
(`echarts/core` + só os módulos usados — `LineChart`, `BarChart`,
`ScatterChart`, `CustomChart`; ~600 KB, um chunk só, compartilhado e
cacheado entre as páginas que têm gráfico). Tabela municipal é vanilla JS
(busca + ordenação por coluna, sem lib — ~450 linhas não precisa de
virtualização). Mapa coroplético por município (rendimento/produção/área,
seletor de ano) usa o **mesmo ECharts** já carregado — nenhuma lib de mapa
nova — com a malha municipal do RS baixada uma vez da API de Malhas
Territoriais do IBGE e cacheada (`site/src/lib/graficos/mapa.js`, dado em
`geo/municipios_rs.geojson`, ver `CONTRATO.md`).

Todo dado é buscado por `fetch` em runtime (nunca embutido no build) — fiel
ao contrato da Fase 1: atualizar `site/public/data/*.json` não exige
rebuildar o frontend.

**Páginas entregues** (as 5 do esboço original; "download CSV do recorte" e
"clima por município" na página de clima ficaram para a v2 — o clima
intra-safra por município já aparece embutido na tabela/gráfico de cada
cultura, só não tem export):

| Rota | Conteúdo |
|---|---|
| `/` | Previsões do ano em destaque (3 cards), o que o site oferece |
| `/culturas/{soja,milho,trigo}` | Números do último ano, série estadual (área+rendimento), valor da produção (nominal x real), preço implícito (nominal x real), seletor de município + gráfico, tabela municipal pesquisável/ordenável |
| `/clima` | Climatologia mensal (faixa P10–P90 de chuva + temperatura) e série anual estadual |
| `/previsoes` | Fan chart (histórico + P10/P50/P90) e backtest (RMSE/MAE/viés) por cultura |
| `/metodologia` | Fontes, como o modelo funciona, comparação entre culturas, limitações, disclaimer explícito |

Idioma: pt-BR. Responsivo (testado em 390px) e com suporte a tema escuro via
`prefers-color-scheme` (os gráficos ECharts leem as cores do tema em runtime
de custom properties do CSS, não ficam presos ao claro).

**Validação:** build real das 7 rotas + smoke test em Chrome headless (sem
erros de console/rede em nenhuma) + inspeção visual (claro/escuro/mobile). No
caminho, corrigido um bug de dados real: a série anual de clima usava
`inmet_rs_anual_estadual.csv`, que soma a chuva de todas as estações do ano
em vez de tirar uma média — crescia de ~400 mm (2000, 1 estação) a ~86.000 mm
(2023, 45 estações). Recalculada em `build_dados.py` com a mesma lógica
estação→ano→estado da climatologia mensal; números agora batem com a seca de
2020/21 e a chuva de 2023 já descritas nos relatórios.

---

## 4. Hospedagem e CI/CD — ✅ preparado (Fase 3), pendente de execução manual

**Decisão final: integração Git da Cloudflare**, não um
`.github/workflows/deploy.yml` de deploy. O produto concreto acabou sendo um
**Worker com "static assets"** (`site/wrangler.jsonc`, servindo `site/dist/`)
— a Cloudflare vem unificando Pages dentro de Workers, e é essa a tela que o
assistente de criação mostra hoje, não mais o Pages clássico (Framework
preset/Root directory/Build output directory) descrito numa versão anterior
deste plano. O *build image* da própria Cloudflare já traz Python + Node,
então ela mesma clona, roda `build_dados.py` + `astro build` + `wrangler
deploy` a cada push — zero segredo para guardar, zero workflow de deploy para
manter, e preview automático de branch/PR de brinde. Um
`.github/workflows/build-check.yml` **já commitado** cobre a única lacuna
real (pegar build quebrado antes do merge, num PR) sem precisar de nenhum
segredo nem publicar nada. Detalhes exatos (inclusive o campo "Path" que tem
que apontar para `site`, fácil de esquecer) em
[`DEPLOY_CLOUDFLARE.md`](DEPLOY_CLOUDFLARE.md).

Roteiro completo, passo a passo (conta Cloudflare, configurações exatas de
build, domínio próprio, e um Plano B com GitHub Actions + Wrangler caso o
*build image* da Cloudflare não tenha Python disponível):
[`relatorios/DEPLOY_CLOUDFLARE.md`](DEPLOY_CLOUDFLARE.md).

Isso é trabalho que só você pode fazer (exige sua conta GitHub/Cloudflare) —
o que ficou pronto do lado do código: `site/package.json` tem um script
`deploy:build` (`build_dados.py && astro build`, a mesma sequência que o
*build command* da Cloudflare usa) e `site/.nvmrc` fixa a versão do Node,
detectada automaticamente pelo painel da Cloudflare.

Repositório **público** — decidido (Actions ilimitado, dados já são
públicos).

**Domínio.** `safra-clima-rs.com.br` já está registrado. Caminho recomendado
no runbook: delegar o DNS do domínio para a Cloudflare (gratuito, o próprio
painel mostra os 2 nameservers para trocar no registrador) — depois disso,
adicionar o domínio em Settings → Domains & Routes do Worker é automático
(registro DNS certo + HTTPS emitidos sozinhos). Sem custo recorrente além do
já pago pelo domínio.

### Analytics — de que regiões vêm os acessos

Como o site é focado no RS, a pergunta relevante é **de qual estado/região do
Brasil** vem o acesso — não só "Brasil vs. resto do mundo". Isso muda a
recomendação:

- **Cloudflare Web Analytics** (nativo da Cloudflare, um clique, sem cookies, sem
  banner de consentimento) é a opção mais simples e gratuita, mas só quebra por
  **país** — não serve para responder "de que região do RS/Brasil".
- **Recomendado: [Umami Cloud](https://umami.is)**, plano gratuito. Um único
  `<script>` na página, sem servidor para manter, sem cookies (não precisa de
  banner de consentimento), e o painel já quebra visitas por país/região/cidade
  (geolocalização por IP, sem guardar IP bruto) — dá exatamente "de que regiões
  vêm os usuários". Conferir o limite de eventos/mês do plano gratuito no
  cadastro; para o volume esperado de um site regional deve sobrar folga.
- **v2, se quiser controle total dos dados de acesso:** um Cloudflare Worker
  próprio como beacon de analytics, gravando em Workers KV/D1 (ambos com tier
  gratuito generoso) — o objeto de requisição do Worker já vem com
  país/região/cidade do visitante. Mais setup, zero dependência de terceiro,
  mesma filosofia de custo zero do resto do site. Fica como evolução, não
  bloqueia o MVP.

---

## 5. Reorganização de diretórios (Fase 0) — ✅ concluída

Árvore antiga: 11 scripts e ~19 CSVs soltos na raiz. Árvore nova, já aplicada:

```
safra-clima-rs/                     (sugestão de novo nome do repo)
├── pipeline/                       ← todos os .py atuais, movidos
│   ├── culturas.py
│   ├── caminhos.py                 ← NOVO: base paths (dados/, resultados/)
│   ├── executar_pipeline.py
│   ├── coleta_sidra_pam.py
│   ├── coleta_inmet_rs.py
│   ├── coleta_umidade_solo.py
│   ├── parear_estacoes_municipios.py
│   ├── eda_clima.py
│   ├── modelagem_clima.py
│   ├── features_intrasafra.py
│   ├── projecao_clima.py
│   ├── sintese_multicultura.py
│   └── requirements.txt
├── dados/                          ← CSVs versionados (hoje na raiz)
│   ├── sidra/      {cultura}_rs_bruto.csv, {cultura}_rs_limpo.csv
│   ├── clima/      inmet_rs_{diario,mensal,anual_estadual}.csv,
│   │               nasa_power_umidade_solo.csv, pareamento_municipio_estacao.csv
│   ├── aux/        oni_rs.csv, ipca_anual.csv
│   └── painel/     painel_{cultura}_clima_rs.csv, painel_{cultura}_clima_features.csv
├── resultados/                     ← saídas do pipeline (hoje eda_output/ etc.)
│   ├── eda/{cultura}/
│   ├── modelo/{cultura}/
│   ├── projecao/{cultura}/
│   └── sintese/
├── relatorios/                     ← os .md de análise
│   ├── RELATORIO.md, RELATORIO_milho.md, RELATORIO_trigo.md, RELATORIO_multicultura.md
│   ├── PLANO_EXPANSAO_CULTURAS.md
│   └── PLANO_SITE.md               (este arquivo)
├── site/                           ← NOVO
│   ├── build_dados.py              CSV → JSON (o contrato)
│   ├── CONTRATO.md                 schema do JSON
│   ├── src/                        páginas + componentes (Astro)
│   ├── public/data/                JSON gerado (gitignored; recriável)
│   └── package.json
├── .github/workflows/deploy.yml    ← NOVO
├── inmet_rs/zips/                   (cache local do INMET, já no .gitignore)
└── README.md                       índice do monorepo
```

### Impacto no código (feito)

`culturas.py` já centralizava a maior parte das convenções de caminho (as
`@property` `path_sidra_limpo`, `dir_eda`, etc.). O que foi feito:

1. Criado `pipeline/caminhos.py` com `DIR_SIDRA`, `DIR_CLIMA`, `DIR_AUX`,
   `DIR_PAINEL`, `DIR_EDA`, `DIR_MODELO`, `DIR_PROJECAO`, `DIR_SINTESE` e
   `DIR_INMET_ZIPS` — resolvidos a partir de `Path(__file__)`, não do
   diretório de trabalho, então funcionam rodando de qualquer lugar.
2. As `@property` de `Cultura` (em `culturas.py`) agora prefixam essas raízes
   em vez de devolver nomes de arquivo soltos.
3. Ajustadas as constantes de módulo fora de `culturas.py`: `PATH_INMET_MENSAL`
   em `executar_pipeline.py`; `PATH_CLIMA_MENSAL`/`PATH_CLIMA_DIARIO`/
   `PATH_UMIDADE_SOLO`/`PATH_PAREAMENTO`/`PATH_ONI`/`PATH_IPCA` em
   `features_intrasafra.py`, `eda_clima.py` e `parear_estacoes_municipios.py`;
   `PATH_ESTACOES`/`PATH_SAIDA` em `coleta_umidade_solo.py`; os `DIR_SAIDA`
   de `coleta_inmet_rs.py`, `modelagem_clima.py`, `projecao_clima.py` e
   `sintese_multicultura.py`; e as leituras de `{cultura}_rs_limpo.csv` e
   `projecao_output/{cultura}/*.csv` em `sintese_multicultura.py`, que
   passaram a usar `CULTURAS[slug].path_sidra_limpo` / `.dir_projecao`.
4. Validado rodando `executar_pipeline.py --a-partir-de 3 --ate 7` para as
   três culturas + `sintese_multicultura.py`, todos OK. Os únicos diffs de
   conteúdo nas saídas foram o timestamp do `statsmodels` nos `.txt` de
   modelagem e um refresh natural do cache de IPCA (mais um mês de 2026
   publicado) — nenhum coeficiente, R² ou número de projeção mudou.

**Risco:** baixo, mas mecânico — um caminho esquecido quebra uma etapa. Mitigado
pelo próprio orquestrador (confere o arquivo de saída de cada etapa) e pela
rodada completa acima. Feito num branch isolado (`fase0-reorg-site`), antes de
qualquer código de site.

---

## 6. Roadmap por fases

| Fase | Entrega | Depende de | Esforço |
|---|---|---|---|
| **0. Reorganização** ✅ | Árvore nova, caminhos centralizados em `caminhos.py`, pipeline `--todas` passando | — | feito |
| **1. Contrato de dados** ✅ | `site/build_dados.py` gera todos os JSON; `site/CONTRATO.md`; validação de tamanho (gzip) | Fase 0 | feito |
| **2. Frontend MVP** ✅ (falta o deploy) | Astro + páginas culturas/clima/previsões/metodologia; gráficos ECharts; tabela municipal | Fase 1 | feito |
| **3. CI/CD** ✅ preparado, ⏳ execução manual | Integração Git da Cloudflare Pages (runbook em `DEPLOY_CLOUDFLARE.md`) + `build-check.yml`; falta você rodar os passos de conta/domínio/Umami | Fase 2 | feito (código); ~30–60 min de você |
| **4. v2** | Mapa coroplético ✅ (ECharts + malha do IBGE, sem lib nova — ver § 3), comparador de culturas/municípios, permalinks com estado na URL, download por recorte | Fase 3 | mapa: feito; resto ~2–4 dias |
| **5. Atualização intra-ano** (opcional/futuro) | Coletor incremental de clima via API + modo "safra parcial" na projeção + cron semanal | Fase 3 | ver § 7 |

Manutenção anual (depois de pronto): rodar o pipeline quando a PAM fechar
(~algumas horas, a maior parte é download do INMET), `git push`, o CI publica.

---

## 7. E se, no futuro, eu quiser consumir APIs externas com mais frequência?

**Cenário:** acompanhar as condições meteorológicas ao longo do ano e
**atualizar as previsões** antes da safra fechar — em vez de só uma vez por ano.

**Resposta curta: poucas modificações, e nenhuma reescrita** — desde que a
costura do § 1 (o contrato de dados) seja respeitada agora. Detalhando:

### O que NÃO muda

- **O frontend inteiro.** Ele lê `data/previsoes/{cultura}.json` com um formato
  fixo. Se esse JSON passa a ser regenerado toda semana em vez de todo ano, o
  site não percebe — só mostra números mais novos e a data de `meta.json`.
- **`site/build_dados.py`** (ou quase nada): ele lê os CSVs de saída do pipeline.
- **A hospedagem e o custo.** Continua site estático, continua R$ 0.

### O que você ADICIONA (incremental, isolado)

1. **Um coletor de clima quase-em-tempo-real** — script novo e autônomo em
   `pipeline/`, no mesmo molde dos `coleta_*.py` atuais. Fontes gratuitas com
   dado corrente: API de estações do INMET, NASA POWER (diário, ~2 dias de
   atraso), ou [Open-Meteo](https://open-meteo.com) (grátis, sem chave). Escreve
   no mesmo formato de `inmet_rs_diario.csv`.

2. **Modo "safra parcial" na projeção.** `projecao_clima.py` **já separa** clima
   *observado* de cenário *simulado* (é o que ele faz no backtest: prevê o ano T
   com o clima real de T). Estender para: "use o clima observado dos meses já
   decorridos da safra-alvo e simule por Monte Carlo só os meses que faltam".
   É uma flag e ~50–100 linhas, não um modelo novo.

3. **Um agendamento.** Um segundo GitHub Action com `schedule: cron` (ex.:
   semanal, out–abr) que roda: coletor incremental → `projecao_clima.py --parcial`
   → `build_dados.py` → deploy. GitHub Actions agendado é gratuito.

4. **No site**, no máximo: um selo "previsão atualizada em DD/MM, com clima
   observado até o mês M" lendo um campo novo de `meta.json`. Aditivo.

### Quando você precisaria de um backend (e como evitar)

Só se quiser **recálculo disparado pelo usuário** (ele mexe num controle e o
modelo roda na hora). Você já optou por não ter isso. Enquanto a atualização for
por lote (agendada), o site estático serve indefinidamente.

### Decisões de agora que mantêm a porta aberta

- `build_dados.py` lê de `dados/` com schema estável (Fase 0/1).
- Frontend carrega JSON por `fetch` em runtime, **não** embutido no bundle.
- `meta.json` carrega `data_atualizacao` e `clima_observado_ate` desde o MVP
  (mesmo que no MVP seja sempre "safra fechada").
- `projecao_clima.py` mantém a fronteira "clima observado × cenário simulado"
  explícita (já mantém).

Com isso, a Fase 5 é **acréscimo**, não refatoração.

---

## 8. Decisões fechadas

| Item | Decisão |
|---|---|
| Nome / domínio | `safra-clima-rs.com.br` (já registrado) |
| Repositório | Público |
| Frontend | Astro (implica Node/npm no dev e no CI, não no servidor) |
| Disclaimer/licença | Explícito no rodapé e na página de metodologia — dados públicos (IBGE/INMET), previsões são estimativas estatísticas com incerteza declarada |
| Valor da produção | Nominal **e** deflacionado pelo IPCA, lado a lado |
| Escopo de preço | Só nível estadual; nível municipal mostra valor da produção, não preço |
| Analytics | Umami Cloud (free), por dar região/país/cidade sem cookie — ver § 4 |

**Fase 0 concluída** (branch `fase0-reorg-site`, pendente de revisão/merge).
Próximo passo: Fase 1 — `site/build_dados.py`, já com uma árvore estável de
`dados/`/`resultados/` para apontar.
