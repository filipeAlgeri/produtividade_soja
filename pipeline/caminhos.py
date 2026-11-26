"""
Raízes de diretório do projeto (Fase 0 da reorganização para o site)
======================================================================

Fonte única das pastas onde o pipeline lê e escreve dados. Os scripts moraram
soltos na raiz do repositório até a Fase 0; agora vivem em `pipeline/` e os
dados/resultados em `dados/` e `resultados/`, um nível acima. Nenhum script
deve montar esses caminhos na mão -- importe daqui.

Baseado em `Path(__file__)`, não no diretório de trabalho: funciona tanto
rodando `python algum_script.py` de dentro de `pipeline/` quanto via
`executar_pipeline.py` (que invoca os scripts por caminho relativo, herdando
o cwd de quem o chamou).
"""

from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent  # raiz do repositório

DIR_DADOS = RAIZ / "dados"
DIR_SIDRA = DIR_DADOS / "sidra"      # {cultura}_rs_bruto.csv, {cultura}_rs_limpo.csv
DIR_CLIMA = DIR_DADOS / "clima"      # inmet_rs_*.csv, nasa_power_umidade_solo.csv, pareamento_municipio_estacao.csv
DIR_AUX = DIR_DADOS / "aux"          # oni_rs.csv, ipca_anual.csv
DIR_PAINEL = DIR_DADOS / "painel"    # painel_{cultura}_clima_rs.csv, painel_{cultura}_clima_features.csv
DIR_EMATER = DIR_DADOS / "emater"    # {cultura}_rs_emater.csv -- estimativa estadual da Emater-RS/Ascar, mantida à mão
DIR_CONAB = DIR_DADOS / "conab"      # {cultura}/{areaPlantadaUF,producaoUF,produtividadeUF}.xls (baixados à mão) + {cultura}_rs_conab.csv
DIR_LSPA = DIR_DADOS / "lspa"        # {cultura}_rs_lspa.csv -- estimativa estadual mensal do IBGE (LSPA), coleta_lspa.py

DIR_RESULTADOS = RAIZ / "resultados"
DIR_EDA = DIR_RESULTADOS / "eda"
DIR_MODELO = DIR_RESULTADOS / "modelo"
DIR_PROJECAO = DIR_RESULTADOS / "projecao"
DIR_SINTESE = DIR_RESULTADOS / "sintese"
DIR_VALIDACAO = DIR_RESULTADOS / "validacao"

# Cache local dos ZIPs anuais do INMET (~1,6 GB, gitignored) -- fica fora de
# dados/ de propósito: não é dado tratado, é só o download bruto reaproveitável.
DIR_INMET_ZIPS = RAIZ / "inmet_rs" / "zips"

for _dir in (DIR_SIDRA, DIR_CLIMA, DIR_AUX, DIR_PAINEL, DIR_EMATER, DIR_CONAB, DIR_LSPA,
             DIR_EDA, DIR_MODELO, DIR_PROJECAO, DIR_SINTESE, DIR_VALIDACAO, DIR_INMET_ZIPS):
    _dir.mkdir(parents=True, exist_ok=True)
