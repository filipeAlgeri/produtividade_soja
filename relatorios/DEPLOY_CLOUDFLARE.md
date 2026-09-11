# Deploy do site — Cloudflare Pages (passo a passo)

Runbook para publicar `site/` em `safra-clima-rs.com.br`. Só você pode
executar estes passos (exigem sua conta GitHub/Cloudflare) — este documento é
o roteiro para fazer isso, não um script automático.

## Decisão: integração Git da Cloudflare, sem GitHub Actions para o deploy

A Cloudflare Pages tem dois jeitos de publicar:

1. **Integração Git** (recomendado abaixo) — você conecta o repositório uma
   vez; a própria Cloudflare clona, builda (o *build image* dela já traz
   Python + Node) e publica a cada push. Zero segredo para gerenciar, zero
   workflow do GitHub para manter, e de brinde: **preview automático de cada
   branch/PR** num subdomínio próprio.
2. **Upload direto via GitHub Actions + Wrangler** — mais controle, mas exige
   guardar um token da Cloudflare como *secret* do repositório e manter um
   workflow. Só vale a pena se o Plano A esbarrar em alguma limitação do
   *build image* da Cloudflare (ver "Plano B" no fim deste documento).

Fica só o **Plano A**. Mais simples é melhor aqui: o build inteiro (Python +
Node) é determinístico e não precisa de nada exclusivo do GitHub Actions.

## Pré-requisitos

- [ ] Repositório no GitHub **público**, com os commits das Fases 0–2 em
      `main` (rode `git push origin main` da sua máquina — o sandbox onde
      isso foi construído não tem credenciais do GitHub configuradas).
- [ ] Conta Cloudflare gratuita — crie em <https://dash.cloudflare.com/sign-up>
      se ainda não tiver.
- [ ] Domínio `safra-clima-rs.com.br` (já registrado, fora da Cloudflare).

## Passo 1 — Conectar o repositório

1. Painel Cloudflare → **Workers & Pages** → **Create application** → aba
   **Pages** → **Connect to Git**.
2. Autorize o app "Cloudflare Pages" no GitHub (pode restringir ao repositório
   `produtividade_soja` em vez de liberar todos).
3. Selecione o repositório e clique em **Begin setup**.

## Passo 2 — Configurações de build

Na tela "Set up builds and deployments", preencha exatamente:

| Campo | Valor |
|---|---|
| Project name | `safra-clima-rs` (vira `safra-clima-rs.pages.dev` até o domínio próprio entrar) |
| Production branch | `main` |
| Framework preset | **Astro** (se não aparecer, escolha "None" e preencha os campos abaixo na mão) |
| Root directory | `site` |
| Build command | `pip install pandas && npm run deploy:build` |
| Build output directory | `dist` |

`npm run deploy:build` (definido em `site/package.json`) roda
`python3 build_dados.py && astro build` — gera o JSON do contrato e builda o
Astro em sequência, na ordem certa.

Em **Environment variables** (mesma tela ou em Settings → Build depois):

| Variável | Valor | Por quê |
|---|---|---|
| `PYTHON_VERSION` | `3.12` | fixa a versão do Python do build |

A versão do Node **não precisa ser configurada manualmente** — a Cloudflare
lê `site/.nvmrc` (já commitado, fixado em `22`) automaticamente. Só defina
`NODE_VERSION` na mão se, por algum motivo, isso não for detectado.

## Passo 3 — Primeiro deploy

Clique em **Save and Deploy**. Acompanhe o log de build. Se falhar:

- **`pip: command not found` ou `python3: command not found`** — o *build
  image* atual da Cloudflare não tem Python disponível na sua conta/região.
  Pule para o "Plano B" abaixo.
- **`astro build` falha por não achar `public/data/*.json`** — confira se o
  *build command* está exatamente como acima (o `&&` garante que
  `build_dados.py` roda antes do `astro build`; se rodar separado e um dos
  dois falhar silenciosamente, o outro não percebe).
- **`ModuleNotFoundError: pandas`** — o `pip install pandas` do *build
  command* não rodou antes do `npm run deploy:build`; confira a ordem exata.

Ao terminar com sucesso, a Cloudflare mostra a URL
`https://safra-clima-rs.pages.dev` — abra e confira as 7 rotas
(`/`, `/culturas/soja`, `/culturas/milho`, `/culturas/trigo`, `/clima`,
`/previsoes`, `/metodologia`).

## Passo 4 — Domínio próprio (`safra-clima-rs.com.br`)

No projeto Pages → aba **Custom domains** → **Set up a custom domain** →
digite `safra-clima-rs.com.br`. O caminho daqui depende de onde o DNS do
domínio está hospedado hoje:

### Opção recomendada — delegar o DNS para a Cloudflare (gratuito)

1. Painel Cloudflare → **Add a site** (na home da conta, não dentro do
   projeto Pages) → digite `safra-clima-rs.com.br` → plano **Free**.
2. A Cloudflare varre os registros DNS atuais e mostra **2 nameservers**
   (algo como `ana.ns.cloudflare.com` / `bob.ns.cloudflare.com`).
3. No painel do **registrador** onde o domínio foi comprado, troque os
   nameservers do domínio para esses dois. (Isso não derruba e-mail ou outro
   serviço já apontado pelo domínio — a Cloudflare importa os registros
   existentes; confira depois que os importantes vieram junto, principalmente
   registros `MX` de e-mail, antes de finalizar a troca.)
4. Propagação leva de minutos a ~24h. A Cloudflare avisa por e-mail quando o
   domínio fica "Active" na conta.
5. Volte no projeto Pages → **Custom domains** → adicione
   `safra-clima-rs.com.br` (e, se quiser, `www.safra-clima-rs.com.br`) — com
   o domínio já na conta, a Cloudflare cria o registro DNS certo sozinha e
   emite o certificado HTTPS automaticamente.

Vantagem de ir por aqui: além do domínio próprio no Pages, destrava DNS
gratuito, proteção básica contra abuso e (se quiser mais tarde) o Cloudflare
Web Analytics/Workers na mesma conta.

### Alternativa — manter o DNS onde está hoje

Só funciona bem para um **subdomínio** (ex.: `www.safra-clima-rs.com.br`),
porque a maioria dos registradores não aceita registro `CNAME` no domínio
raiz (`safra-clima-rs.com.br` sem `www`):

1. No projeto Pages → **Custom domains** → adicione
   `www.safra-clima-rs.com.br`.
2. No DNS atual, crie um registro `CNAME` de `www` apontando para
   `safra-clima-rs.pages.dev`.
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
- **Toda branch/PR** ganha uma URL de preview própria
  (`<hash>.safra-clima-rs.pages.dev`) — útil para revisar uma mudança do site
  antes de ir para `main`.
- **Atualizar os dados** (nova safra fechada pela PAM, novo ano do INMET):
  rode o pipeline (`pipeline/executar_pipeline.py --todas`), confira os
  relatórios, `git push` os CSVs atualizados em `dados/`/`resultados/` — o
  próximo deploy da Cloudflare já reflete os números novos (o `build command`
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

## Plano B — GitHub Actions + Wrangler (só se o Plano A não servir)

Use isto **apenas** se o *build image* da Cloudflare não tiver Python
disponível (Passo 3) ou se você quiser todo o CI num workflow só do GitHub.
Precisa de 2 segredos no repositório (**Settings → Secrets and variables →
Actions**):

- `CLOUDFLARE_API_TOKEN` — crie em <https://dash.cloudflare.com/profile/api-tokens>
  com o template **"Edit Cloudflare Workers"** ou um token custom com permissão
  **Account → Cloudflare Pages → Edit**.
- `CLOUDFLARE_ACCOUNT_ID` — painel Cloudflare → barra lateral direita de
  qualquer página da conta ("Account ID").

Depois, crie `.github/workflows/deploy.yml` com:

```yaml
name: Deploy site (Cloudflare Pages)

on:
  push:
    branches: [main]
  workflow_dispatch:

jobs:
  deploy:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      deployments: write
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

      - uses: cloudflare/pages-action@v1
        with:
          apiToken: ${{ secrets.CLOUDFLARE_API_TOKEN }}
          accountId: ${{ secrets.CLOUDFLARE_ACCOUNT_ID }}
          projectName: safra-clima-rs
          directory: site/dist
```

Se for este o caminho, crie o projeto Pages do mesmo jeito do Passo 1–2, mas
escolha **Direct Upload** em vez de **Connect to Git** (senão a Cloudflare
tenta buildar pelo próprio Git integration *e* pelo Actions ao mesmo tempo).
