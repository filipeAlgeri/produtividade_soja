"""
Validação cruzada: SIDRA/PAM x CONAB
======================================

Mesma ideia de `validacao_emater.py`, trocando a fonte de comparação: a CONAB
publica a "Série Histórica de Grãos" em planilha (área/produção/rendimento
por UF e safra), diferente da Emater-RS/Ascar (só PDF). Os números da CONAB
para o RS são extraídos dessa planilha por `coleta_conab.py` e salvos em
`dados/conab/{cultura}_rs_conab.csv` (ver `culturas.py:path_conab`); este
script só lê e compara -- não baixa nada.

É opcional e roda fora do orquestrador (`executar_pipeline.py`): nenhuma etapa
seguinte depende da sua saída, é um relatório de auditoria dos níveis do
SIDRA, não um insumo do modelo.

Uso:
  python validacao_conab.py                  # soja (padrão)
  python validacao_conab.py --cultura milho
  python validacao_conab.py --limiar 15       # limiar de alerta em % (padrão: 10)

Saída: resultados/validacao/{cultura}/sidra_vs_conab.csv e
       resultados/validacao/{cultura}/02_sidra_vs_conab.png
"""

import argparse

import pandas as pd

from culturas import adicionar_argumento_cultura, get_cultura
from validacao_comum import LIMIAR_ALERTA_PADRAO, carregar_sidra_estadual, comparar, graficos

NOME_FONTE = "CONAB"
COLUNA_OUTRA = "conab"


def main():
    parser = argparse.ArgumentParser(
        description="Validação cruzada: níveis estaduais do SIDRA/PAM x CONAB"
    )
    adicionar_argumento_cultura(parser)
    parser.add_argument("--limiar", type=float, default=LIMIAR_ALERTA_PADRAO,
                         help=f"Limiar de divergência %% para alerta (padrão: {LIMIAR_ALERTA_PADRAO})")
    args = parser.parse_args()

    cultura = get_cultura(args.cultura)

    try:
        conab = pd.read_csv(cultura.path_conab)
    except FileNotFoundError:
        print(f"Sem dados da CONAB para '{cultura.slug}' ainda "
              f"({cultura.path_conab} não existe). Rode "
              f"'python coleta_conab.py --cultura {cultura.slug}' (após baixar a "
              f"planilha da CONAB) para gerar esse CSV.")
        return

    sidra_est = carregar_sidra_estadual(cultura.path_sidra_limpo)
    comp = comparar(sidra_est, conab, args.limiar, COLUNA_OUTRA)

    if comp.empty:
        print(f"Nenhum ano em comum entre SIDRA e CONAB para '{cultura.slug}'.")
        return

    dir_saida = cultura.dir_validacao
    dir_saida.mkdir(parents=True, exist_ok=True)
    comp.to_csv(dir_saida / "sidra_vs_conab.csv", index=False)
    graficos(comp, dir_saida, NOME_FONTE, "02_sidra_vs_conab.png", COLUNA_OUTRA)

    print("=" * 70)
    print(f"VALIDAÇÃO CRUZADA — {cultura.nome} (RS, nível estadual)")
    print("=" * 70)
    print(comp.to_string(index=False))
    print(f"\nDivergência média absoluta por variável (%):")
    print(comp.groupby("variavel")["divergencia_%"].apply(lambda s: s.abs().mean()).round(1))
    n_alerta = comp["alerta"].sum()
    if n_alerta:
        print(f"\n{n_alerta} ano(s)/variável(is) com divergência acima de {args.limiar}%:")
        print(comp[comp["alerta"]].to_string(index=False))
    print(f"\nCSV e gráfico em: {dir_saida.resolve()}/")


if __name__ == "__main__":
    main()
