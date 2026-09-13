"""
Validação cruzada combinada: SIDRA/PAM x Emater-RS/Ascar x CONAB
===================================================================

Quando pelo menos duas fontes independentes (Emater-RS/Ascar e/ou CONAB) têm
dado para o mesmo ano de uma cultura, este script junta as três séries num só
CSV/gráfico -- útil quando Emater e CONAB divergem entre si, não só do SIDRA.
Não substitui `validacao_emater.py`/`validacao_conab.py` (comparações
par-a-par), é um terceiro relatório opcional.

É opcional e roda fora do orquestrador (`executar_pipeline.py`).

Uso:
  python validacao_fontes.py                  # soja (padrão)
  python validacao_fontes.py --cultura milho
  python validacao_fontes.py --limiar 15

Saída: resultados/validacao/{cultura}/sidra_vs_todas_fontes.csv e
       resultados/validacao/{cultura}/03_sidra_vs_todas_fontes.png
"""

import argparse

import pandas as pd

from culturas import adicionar_argumento_cultura, get_cultura
from validacao_comum import (
    LIMIAR_ALERTA_PADRAO, carregar_sidra_estadual, comparar_multiplas, graficos_combinados,
)

ROTULOS_FONTES = {
    "emater": "Emater-RS/Ascar",
    "conab": "CONAB",
}


def main():
    parser = argparse.ArgumentParser(
        description="Validação cruzada combinada: SIDRA/PAM x Emater-RS/Ascar x CONAB"
    )
    adicionar_argumento_cultura(parser)
    parser.add_argument("--limiar", type=float, default=LIMIAR_ALERTA_PADRAO,
                         help=f"Limiar de divergência %% para alerta (padrão: {LIMIAR_ALERTA_PADRAO})")
    args = parser.parse_args()

    cultura = get_cultura(args.cultura)

    fontes = {}
    for coluna, path in (("emater", cultura.path_emater), ("conab", cultura.path_conab)):
        try:
            fontes[coluna] = pd.read_csv(path)
        except FileNotFoundError:
            print(f"Sem dados de {ROTULOS_FONTES[coluna]} para '{cultura.slug}' ainda ({path} não existe) -- ignorando essa fonte.")

    if len(fontes) < 2:
        print(f"\nMenos de 2 fontes de comparação disponíveis para '{cultura.slug}' "
              f"({len(fontes)}/2 mínimo) -- nada a combinar. Preencha os CSVs da "
              f"Emater e/ou rode coleta_conab.py e tente de novo.")
        return

    sidra_est = carregar_sidra_estadual(cultura.path_sidra_limpo)
    comp = comparar_multiplas(sidra_est, fontes, args.limiar)

    if comp.empty:
        print(f"Nenhum ano em comum entre SIDRA e as fontes disponíveis para '{cultura.slug}'.")
        return

    dir_saida = cultura.dir_validacao
    dir_saida.mkdir(parents=True, exist_ok=True)
    comp.to_csv(dir_saida / "sidra_vs_todas_fontes.csv", index=False)
    rotulos_presentes = {c: ROTULOS_FONTES[c] for c in fontes}
    graficos_combinados(comp, dir_saida, rotulos_presentes, "03_sidra_vs_todas_fontes.png")

    print("=" * 70)
    print(f"VALIDAÇÃO CRUZADA COMBINADA — {cultura.nome} (RS, nível estadual)")
    print(f"Fontes: SIDRA/PAM x {' x '.join(rotulos_presentes.values())}")
    print("=" * 70)
    print(comp.to_string(index=False))
    print(f"\nCSV e gráfico em: {dir_saida.resolve()}/")


if __name__ == "__main__":
    main()
