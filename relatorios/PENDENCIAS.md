# Pendências e pontos de atenção

Lista única do que está em aberto no projeto — o que é, o que afeta e onde
está o detalhe. Atualizada em 2026-12-02 (retreino com o filtro de dias completos do INMET).
Ao resolver um item, apague-o daqui e registre a solução no relatório
correspondente.

## Modelo

- **Milho é o modelo mais fraco.** Erro médio de 19,1 % na produção estadual
  (backtest 2018–2025; soja 10,5 %, trigo 10,4 % em 2018–2024) e viés positivo
  (superestima: +932 kg/ha no município). Na previsão durante a safra (corte 28/02), a faixa
  P10–P90 acertou só **54 %** das safras de teste (soja 77 %). Causa provável:
  o modelo subestima a quebra nas secas severas (clima por estação mais
  próxima). O "joelho" na tendência foi testado e reprovado. Detalhe:
  `RELATORIO_milho.md`, seção "Investigação do viés".
- **Faixa P10–P90 ainda estreita nas secas.** Rendimento: 8 de 13 safras
  dentro da faixa (soja e milho), 6 de 12 (trigo), contra ~10 esperadas. As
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
- **Trigo 2025 está fora do modelo.** As estações do INMET pareadas têm
  falhas grandes em set–dez/2025 (só 21 de 45 com ≥ 90 % dos dias em set/out,
  18 em dez): nenhum município ficou com a janela crítica e a colheita
  completas, e o ano sai pelo corte `FRACAO_MIN_PRODUCAO_ANO` de
  `projecao_clima.py`. As projeções do trigo usam o treino até 2024
  (`resultados/projecao/trigo/treino.json`; o site mostra o ano por cultura,
  `meta.ano_fim_modelo_cultura`). Caminhos: esperar dado melhor,
  usar a rede nova de estações ou preencher as falhas com a NASA POWER
  traduzida (como no nowcast). Detalhe: `RELATORIO.md`, "Dias sem registro no
  INMET".
- **Clima de 2026 tem falhas e é provisório.** Nas estações pareadas, a
  cobertura de dias cai em jan–jul/2026 (jul: ~50 %); 20–30 das 45 estações
  ficam abaixo de 90 % nas janelas da safra 2026 e sairão do treino quando
  2026 entrar. O ZIP usado vai só até 31/10/2026: ao sair o completo,
  recoletar com `coleta_inmet_rs.py --ano-inicio 2026 --ano-fim 2026
  --incremental` e conferir se as falhas diminuíram.

## Rotinas e operação

- **Previsão durante a safra de soja e milho 2026/27:** publicar de janeiro a
  março (janela crítica). Roteiro: README, "Previsão durante a safra".
- **Rotina mensal do LSPA:** antes da primeira execução, habilitar no GitHub
  Settings → Actions → General → "Allow GitHub Actions to create and approve
  pull requests". Depois de mesclar cada PR da rotina, trazer `main` para
  `staging`. Primeiro teste real (`workflow_dispatch`) ainda não feito. Roteiro:
  README, "Atualização mensal do LSPA".
- **Python local:** o `python3` do sistema é 3.12.0a6 (alpha) e não roda o
  numpy; os testes rodam com `.venv-dev/bin/python -m pytest` (Python 3.12
  estável via `.venv-uv/`; ver `pipeline/requirements-dev.txt`). O `venv/` do
  pipeline não tem pytest.
