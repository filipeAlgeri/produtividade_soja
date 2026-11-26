# Pendências e pontos de atenção

Lista única do que está em aberto no projeto — o que é, o que afeta e onde
está o detalhe. Atualizada em 2026-11-26 (retreino com a safra 2024/25).
Ao resolver um item, apague-o daqui e registre a solução no relatório
correspondente.

## Modelo

- **Milho é o modelo mais fraco.** Erro médio de 22,3 % na produção estadual
  (backtest 2018–2025; soja 9,9 %, trigo 10,3 %) e viés positivo (superestima:
  +785 kg/ha no município). Na previsão durante a safra (corte 28/02), a faixa
  P10–P90 acertou só **54 %** das safras de teste (soja 77 %). Causa provável:
  o modelo subestima a quebra nas secas severas (clima por estação mais
  próxima). O "joelho" na tendência foi testado e reprovado. Detalhe:
  `RELATORIO_milho.md`, seção "Investigação do viés".
- **Faixa P10–P90 ainda estreita nas secas.** Rendimento: 9 de 13 safras
  dentro da faixa (soja e milho), 8 de 13 (trigo), contra ~10 esperadas. As
  falhas são secas fortes abaixo do P10. Detalhe: `RELATORIO.md`, "Calibração
  da faixa".
- **Clima em grade fina (BR-DWGD, CHIRPS, ERA5-Land)** é o candidato com
  mais chance de corrigir os dois itens acima. Não iniciado.

## Clima e estações

- **Estação B807 (Porto Alegre – Belém Novo) parou em 2024.** Os 4 municípios
  pareados com ela ficam sem clima de 2025 em diante e saem do treino nesses
  anos. Opção: reparear só esses municípios com a estação mais próxima que
  continua ativa (regra a decidir).
- **Rede nova do INMET (2025, ~98 estações no RS) não é usada.** O pareamento
  só aceita estações com dado até 2024 (`ANO_CORTE_ESTACOES` em
  `parear_estacoes_municipios.py`), para não trocar a estação de municípios
  que têm histórico. Reavaliar quando a rede nova tiver alguns anos de dado.
- **Clima de 2026 é provisório** (ZIP do INMET até 31/10/2026). Ao sair o ZIP
  completo de 2026, recoletar com `coleta_inmet_rs.py --ano-inicio 2026
  --ano-fim 2026 --incremental`.

## Rotinas e operação

- **Previsão durante a safra de soja e milho 2026/27:** publicar de janeiro a
  março (janela crítica). Roteiro: README, "Previsão durante a safra".
- **Rotina mensal do LSPA:** antes da primeira execução, habilitar no GitHub
  Settings → Actions → General → "Allow GitHub Actions to create and approve
  pull requests". Depois de mesclar cada PR da rotina, trazer `main` para
  `staging`. Primeiro teste real (`workflow_dispatch`) ainda não feito. Roteiro:
  README, "Atualização mensal do LSPA".
- **Python local:** o `python3` do sistema é 3.12.0a6 (alpha) e não roda o
  numpy; os testes usam `.venv-dev/` (ver `pipeline/requirements-dev.txt`).
  Vale instalar um Python estável.
