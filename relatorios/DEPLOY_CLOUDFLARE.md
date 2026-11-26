# Deploy do site — Cloudflare Workers (passo a passo)

Runbook para publicar `site/` em `safra-clima-rs.com.br`. Só você pode
executar estes passos (exigem sua conta GitHub/Cloudflare) — este documento é
o roteiro para fazer isso, não um script automático.

> **Nota de quem seguiu este runbook antes de 12/09/2026:** a versão anterior
> descrevia o fluxo clássico "Cloudflare Pages" (campos Framework preset /
> Root directory / Build output directory). O assistente de criação da
> Cloudflare mudou para um fluxo unificado de **Workers** (título "Configure
> your Worker project", com campos Build command / Deploy command / Path),
> que usa Wrangler por baixo em vez do antigo pipeline de build do Pages.
> Reescrito abaixo para bater com essa tela; a lógica de fundo (Git
> integration, sem segredo, preview por branch) é a mesma.

## Decisão: integração Git da Cloudflare (Workers), sem GitHub Actions para o deploy

A Cloudflare tem dois jeitos de publicar um site estático a partir do GitHub:

1. **Integração Git** (recomendado abaixo) — você conecta o repositório uma
   vez; a própria Cloudflare clona, builda (o *build image* dela já traz
   Python + Node) e roda `wrangler deploy`. Zero segredo para gerenciar, zero
   workflow do GitHub para manter, e de brinde: **preview automático de cada
   branch/PR**.
2. **GitHub Actions rodando `wrangler deploy` você mesmo** — mais controle,
   mas exige guardar um token da Cloudflare como *secret* do repositório e
   manter um workflow. Só vale a pena se o Plano A esbarrar em alguma
   limitação do *build image* da Cloudflare (ver "Plano B" no fim deste
   documento).

Fica só o **Plano A**.

## O que isso publica: um Worker com "static assets", não um Pages clássico

A Cloudflare vem unificando Pages dentro de Workers. O que a integração Git
cria é um **Worker que serve arquivos estáticos** — configurado por um
arquivo `site/wrangler.jsonc` **já commitado no repo**:

```jsonc
{
  "name": "safra-clima-rs",
  "compatibility_date": "2025-01-01",
  "assets": {
    "directory": "./dist",
    "not_found_handling": "404-page"
  }
}
```

Isso diz ao Wrangler: sirva os arquivos de `site/dist/` (a saída do
`astro build`), sem nenhum código de servidor — puramente estático, mesma
ideia do Pages. Validado localmente com `npx wrangler deploy --dry-run`
(dentro de `site/`) antes de qualquer coisa ir para a Cloudflare de verdade.

## Pré-requisitos

- [ ] Repositório no GitHub **público**, com os commits das Fases 0–3 em
      `main` (rode `git push origin main` da sua máquina — o sandbox onde
      isso foi construído não tem credenciais do GitHub configuradas).
- [ ] Conta Cloudflare gratuita — crie em <https://dash.cloudflare.com/sign-up>
      se ainda não tiver.
- [ ] Domínio `safra-clima-rs.com.br` (já registrado, fora da Cloudflare).

## Passo 1 — Conectar o repositório

1. Painel Cloudflare → **Workers & Pages** → **Create application** →
   **Connect to Git** (ou "Import a repository").
2. Autorize o app da Cloudflare no GitHub (pode restringir ao repositório
   `produtividade_soja` em vez de liberar todos).
3. Selecione `filipeAlgeri/produtividade_soja` e avance até
   **"Set up your application"**.

## Passo 2 — Preencher a tela "Set up your application"

| Campo | Valor |
|---|---|
| Project name | `safra-clima-rs` |
| Build command | `pip install pandas && npm ci && npm run deploy:build` |
| Deploy command | `npx wrangler deploy` *(já vem preenchido — não mexer)* |

`npm run deploy:build` (script em `site/package.json`) roda
`python3 build_dados.py && astro build` — gera o JSON do contrato e builda o
Astro em sequência, na ordem certa.

Abra **Advanced settings** e preencha:

| Campo | Valor |
|---|---|
| Non-production branch deploy command | `npx wrangler versions upload` *(já vem preenchido — não mexer)* |
| **Path** | `site` ⚠️ **campo mais fácil de esquecer** — vem com `/` (raiz do repo); troque para `site`, porque é onde ficam o `package.json`, o `build_dados.py` e o `wrangler.jsonc` |
| API token | já vem selecionado (algo como "produtividade-soja build token") — deixe como está, a Cloudflare criou sozinha |
| Builds for non-production branches | manter marcado (dá preview automático de PR/branch) |
| Protect with Cloudflare Access | deixar desligado por enquanto (é um site público) |

Clique **Deploy**.

## Passo 3 — Primeiro deploy

Acompanhe o log de build. Erros mais prováveis:

- **`pip: command not found` ou `python3: command not found`** — o *build
  image* atual da Cloudflare não tem Python disponível na sua conta/região.
  Pule para o "Plano B" abaixo.
- **`npm error Missing script` / `astro build` não acha `public/data/*.json`**
  — confira se o *Build command* está **exatamente** como no Passo 2 (o `&&`
  garante a ordem: instala pandas → instala deps do Node → gera o JSON →
  builda o Astro).
- **`Could not resolve "./dist"` no `wrangler deploy`** — o Path (Passo 2)
  não está `site`; sem isso o Wrangler procura `wrangler.jsonc`/`dist/` na
  raiz do repo, onde eles não existem.
- **`ModuleNotFoundError: pandas`** — o `pip install pandas` não rodou antes
  do resto; confira a ordem exata do *Build command*.

Ao terminar com sucesso, a Cloudflare mostra uma URL
`https://safra-clima-rs.<seu-subdomínio>.workers.dev` — abra e confira as 8
rotas (`/`, `/culturas/soja`, `/culturas/milho`, `/culturas/trigo`, `/clima`,
`/previsoes`, `/metodologia`, e uma 404 de teste em qualquer URL inventada).

## Passo 4 — Domínio próprio (`safra-clima-rs.com.br`)

No Worker recém-criado → aba **Settings → Domains & Routes** → **Add** →
**Custom domain** → digite `safra-clima-rs.com.br`. O caminho daqui depende
de onde o DNS do domínio está hospedado hoje:

### Opção recomendada — delegar o DNS para a Cloudflare (gratuito)

1. Painel Cloudflare → **Add a site** (na home da conta, não dentro do
   Worker) → digite `safra-clima-rs.com.br` → plano **Free**.
2. A Cloudflare varre os registros DNS atuais e mostra **2 nameservers**
   (algo como `ana.ns.cloudflare.com` / `bob.ns.cloudflare.com`).
3. No painel do **registrador** onde o domínio foi comprado, troque os
   nameservers do domínio para esses dois. (Isso não derruba e-mail ou outro
   serviço já apontado pelo domínio — a Cloudflare importa os registros
   existentes; confira depois que os importantes vieram junto, principalmente
   registros `MX` de e-mail, antes de finalizar a troca.)
4. Propagação leva de minutos a ~24h. A Cloudflare avisa por e-mail quando o
   domínio fica "Active" na conta.
5. Volte em **Settings → Domains & Routes** do Worker → adicione
   `safra-clima-rs.com.br` (e, se quiser, `www.safra-clima-rs.com.br`) — com
   o domínio já na conta, a Cloudflare cria o registro DNS certo sozinha e
   emite o certificado HTTPS automaticamente.

Vantagem de ir por aqui: além do domínio próprio, destrava DNS gratuito,
proteção básica contra abuso e (se quiser mais tarde) Cloudflare Web
Analytics/Workers extras na mesma conta.

### Alternativa — manter o DNS onde está hoje

Só funciona bem para um **subdomínio** (ex.: `www.safra-clima-rs.com.br`),
porque a maioria dos registradores não aceita registro `CNAME` no domínio
raiz (`safra-clima-rs.com.br` sem `www`):

1. Em **Settings → Domains & Routes** do Worker → adicione
   `www.safra-clima-rs.com.br`.
2. No DNS atual, crie um registro `CNAME` de `www` apontando para o endereço
   que a Cloudflare indicar (ex.: `safra-clima-rs.<subdomínio>.workers.dev`).
3. Para o domínio raiz funcionar também, o registrador precisa suportar um
   registro tipo `ALIAS`/`ANAME` (nem todos suportam) apontando a raiz para o
   mesmo destino, ou você configura um redirecionamento de
   `safra-clima-rs.com.br` → `www.safra-clima-rs.com.br` pelo painel do
   registrador.

Se o registrador não tiver `ALIAS`/`ANAME` nem redirecionamento de domínio
raiz, a opção anterior (delegar para a Cloudflare) é o caminho mais simples.

## Passo 5 — no dia a dia

- **Todo push em `main`** dispara um novo build+deploy de produção
  automaticamente. Nada a fazer além de `git push`.
- **Todo mês (dia 20)** a rotina `atualiza-lspa.yml` abre um PR contra `main` com a estimativa nova do IBGE (LSPA); o deploy só acontece quando o PR é mesclado. Ver README, seção "Atualização mensal do LSPA".
- **Toda branch/PR** ganha uma URL de preview própria — útil para revisar uma
  mudança do site antes de ir para `main`.
- **Atualizar os dados** (nova safra fechada pela PAM, novo ano do INMET):
  rode o pipeline (`pipeline/executar_pipeline.py --todas`), confira os
  relatórios, `git push` os CSVs atualizados em `dados/`/`resultados/` — o
  próximo deploy da Cloudflare já reflete os números novos (o *Build command*
  reroda `build_dados.py` do zero a cada deploy).

## Depois do deploy — analytics (Umami)

Decidido em [`PLANO_SITE.md`](PLANO_SITE.md) § 4: [Umami Cloud](https://umami.is)
no plano gratuito, para saber de que região vem o acesso (Cloudflare Web
Analytics só quebra por país). Roteiro curto:

1. Crie uma conta em <https://cloud.umami.is> (plano Hobby/gratuito).
2. Adicione um site novo (nome: `safra-clima-rs`, domínio:
   `safra-clima-rs.com.br`).
3. Copie o `<script>` de rastreamento que o Umami gera (tem um
   `data-website-id` único) e cole em
   [`site/src/layouts/Base.astro`](../site/src/layouts/Base.astro), dentro do
   `<head>`.
4. Commit, push, redeploy (automático). Confira no painel do Umami se os
   acessos aparecem.

## Plano B — GitHub Actions rodando `wrangler deploy` (só se o Plano A não servir)

Use isto **apenas** se o *build image* da Cloudflare não tiver Python
disponível (Passo 3) ou se você quiser todo o CI num workflow só do GitHub.
Como o deploy já é `wrangler deploy` de qualquer forma (Passo 2), a diferença
do Plano A é só *onde* esse comando roda: no build service da Cloudflare, ou
numa Action sua. Precisa de 2 segredos no repositório (**Settings → Secrets
and variables → Actions**):

- `CLOUDFLARE_API_TOKEN` — crie em <https://dash.cloudflare.com/profile/api-tokens>
  com o template **"Edit Cloudflare Workers"**.
- `CLOUDFLARE_ACCOUNT_ID` — painel Cloudflare → barra lateral direita de
  qualquer página da conta ("Account ID").

Depois, crie `.github/workflows/deploy.yml` com:

```yaml
name: Deploy site (Cloudflare Workers)

on:
  push:
    branches: [main]
  workflow_dispatch:

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install pandas

      - uses: actions/setup-node@v4
        with:
          node-version-file: site/.nvmrc
          cache: npm
          cache-dependency-path: site/package-lock.json

      - run: npm ci
        working-directory: site
      - run: npm run deploy:build
        working-directory: site

      - run: npx wrangler deploy
        working-directory: site
        env:
          CLOUDFLARE_API_TOKEN: ${{ secrets.CLOUDFLARE_API_TOKEN }}
          CLOUDFLARE_ACCOUNT_ID: ${{ secrets.CLOUDFLARE_ACCOUNT_ID }}
```

Se for este o caminho, **desligue a integração Git** no projeto que você
criou no Passo 1 (Settings → Build → desconectar), senão os dois tentam
publicar ao mesmo tempo a cada push.
