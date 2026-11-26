#!/usr/bin/env bash
# Rotina mensal do LSPA -- chamada por .github/workflows/atualiza-lspa.yml.
# Roda a partir da raiz do repositório, já em checkout de main, com Python
# (pipeline/requirements-lspa.txt), Node e o `gh` autenticado (GH_TOKEN).
#
#   1. Se main ainda não tem o coletor (rotina mesclada em staging, release
#      pendente), encerra com sucesso -- nada a fazer ainda.
#   2. Se já existe um PR de LSPA aberto (branch auto/lspa-*), trabalha NA
#      BRANCH DELE: o levantamento novo entra no mesmo PR. Fica sempre um só
#      PR de LSPA aberto, sem conflito entre meses.
#   3. Roda o coletor (exit != 0 = falha de rede/validação: nada gravado, a
#      rotina falha e o GitHub avisa). Sem mudança: encerra.
#   4. Confere que o site builda; commita dados/lspa e cria ou atualiza o PR.
#
# LSPA_DRY_RUN=1: não faz push nem chama o gh para criar/editar (teste local).
set -euo pipefail

roda() {  # comandos com efeito fora da máquina
  if [ "${LSPA_DRY_RUN:-0}" = "1" ]; then echo "[dry-run] $*"; else "$@"; fi
}

if [ ! -f pipeline/coleta_lspa.py ]; then
  echo "main ainda não tem pipeline/coleta_lspa.py (release pendente) -- nada a fazer."
  exit 0
fi

aberto=$(gh pr list --state open --base main --json headRefName \
  --jq '[.[] | select(.headRefName | startswith("auto/lspa-"))][0].headRefName // ""')
if [ -n "$aberto" ]; then
  echo "PR de LSPA já aberto ($aberto): o levantamento novo entra nele."
  git fetch origin "$aberto"
  git switch "$aberto"
  branch="$aberto"
else
  branch="auto/lspa-$(date -u +%Y%m)"
fi

(cd pipeline && python coleta_lspa.py --resumo-em ../resumo.md)

if [ -z "$(git status --porcelain dados/lspa)" ]; then
  echo "Nada novo no LSPA -- encerrando sem PR."
  exit 0
fi

(cd site && npm ci && python build_dados.py && npm run build)

git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
if [ -z "$aberto" ]; then git switch -c "$branch"; fi
# vários levantamentos de uma vez (meses sem rodar): o título leva o mais recente
titulo="Dados: $(grep '^## ' resumo.md | tail -1 | sed 's/^## //')"
git add dados/lspa
git commit -m "$titulo"
roda git push -u origin "$branch"
if [ -n "$aberto" ]; then
  roda gh pr edit "$branch" --title "$titulo" --body-file resumo.md
else
  roda gh pr create --base main --head "$branch" --title "$titulo" --body-file resumo.md
fi
