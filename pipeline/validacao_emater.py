"""
Validação cruzada: SIDRA/PAM x Emater-RS/Ascar
================================================

O SIDRA/PAM (tabela 1612) é a única fonte de área/produção/rendimento usada
no restante do pipeline. Este script confere os NÍVEIS agregados por ano em
todo o RS contra a estimativa de safra da Emater-RS/Ascar -- uma fonte
independente, mas que só publica em boletins ("Informativo Conjuntural", PDF)
e releases de imprensa, sem API nem planilha. Por isso os números da Emater
são mantidos à mão em `dados/emater/{cultura}_rs_emater.csv` (ver
`culturas.py:path_emater`); este script só lê e compara -- não baixa nada.

Lógica de agregação/merge/gráfico compartilhada com `validacao_conab.py` e
`validacao_fontes.py` está em `validacao_comum.py`.

É opcional e roda fora do orquestrador (`executar_pipeline.py`): nenhuma etapa
seguinte depende da sua saída, é um relatório de auditoria dos níveis do
SIDRA, não um insumo do modelo.

Uso:
  python validacao_emater.py                  # soja (padrão)
  python validacao_emater.py --cultura milho
  python validacao_emater.py --limiar 15       # limiar de alerta em % (padrão: 10)

Saída: resultados/validacao/{cultura}/sidra_vs_emater.csv e
       resultados/validacao/{cultura}/01_sidra_vs_emater.png
"""

import argparse

import pandas as pd

from culturas import adicionar_argumento_cultura, get_cultura
from validacao_comum import LIMIAR_ALERTA_PADRAO, carregar_sidra_estadual, comparar, graficos

NOME_FONTE = "Emater-RS/Ascar"
COLUNA_OUTRA = "emater"


def main():
    parser = argparse.ArgumentParser(
        description="Validação cruzada: níveis estaduais do SIDRA/PAM x Emater-RS/Ascar"
    )
    adicionar_argumento_cultura(parser)
    parser.add_argument("--limiar", type=float, default=LIMIAR_ALERTA_PADRAO,
                         help=f"Limiar de divergência %% para alerta (padrão: {LIMIAR_ALERTA_PADRAO})")
    args = parser.parse_args()

    cultura = get_cultura(args.cultura)

    try:
        emater = pd.read_csv(cultura.path_emater)
    except FileNotFoundError:
        print(f"Sem dados da Emater-RS/Ascar para '{cultura.slug}' ainda "
              f"({cultura.path_emater} não existe). Preencha esse CSV à mão a "
              f"partir do Informativo Conjuntural para rodar esta validação.")
        return

    sidra_est = carregar_sidra_estadual(cultura.path_sidra_limpo)
    comp = comparar(sidra_est, emater, args.limiar, COLUNA_OUTRA)

    if comp.empty:
        print(f"Nenhum ano em comum entre SIDRA e Emater-RS/Ascar para '{cultura.slug}'.")
        return

    dir_saida = cultura.dir_validacao
    dir_saida.mkdir(parents=True, exist_ok=True)
    comp.to_csv(dir_saida / "sidra_vs_emater.csv", index=False)
    graficos(comp, dir_saida, NOME_FONTE, "01_sidra_vs_emater.png", COLUNA_OUTRA)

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
