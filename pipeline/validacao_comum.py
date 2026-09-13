"""
Funções compartilhadas pelas validações cruzadas SIDRA x {Emater, CONAB, ...}
==============================================================================

Extraído de `validacao_emater.py` para ser reaproveitado por
`validacao_conab.py` e `validacao_fontes.py` (comparativo combinado) sem
duplicar a lógica de agregação estadual, merge e gráficos.
"""

import matplotlib.pyplot as plt
import pandas as pd

from culturas import RENOMEAR_SIDRA

VARIAVEIS_COMPARAVEIS = [
    "area_plantada_ha",
    "area_colhida_ha",
    "quantidade_produzida_t",
    "rendimento_kg_ha",
]

LIMIAR_ALERTA_PADRAO = 10.0  # % de divergência a partir do qual vale investigar


def carregar_sidra_estadual(path_sidra_limpo: str) -> pd.DataFrame:
    """Agrega o SIDRA/PAM municipal para o total do RS, por ano."""
    df = pd.read_csv(path_sidra_limpo).rename(columns=RENOMEAR_SIDRA)

    est = df.groupby("ano")[["area_plantada_ha", "area_colhida_ha",
                              "quantidade_produzida_t"]].sum()
    # Rendimento estadual = produção total / área colhida total (não a média
    # simples dos municípios, que sobre-pesaria município pequeno).
    est["rendimento_kg_ha"] = est["quantidade_produzida_t"] * 1000 / est["area_colhida_ha"]
    return est.reset_index()


def comparar(sidra_est: pd.DataFrame, outra: pd.DataFrame, limiar: float,
             coluna_outra: str) -> pd.DataFrame:
    """Uma linha por (ano, variável), com os dois valores e a divergência %."""
    linhas = []
    fusao = sidra_est.merge(outra, on="ano", how="inner", suffixes=("_sidra", f"_{coluna_outra}"))
    for _, row in fusao.iterrows():
        for var in VARIAVEIS_COMPARAVEIS:
            v_sidra = row.get(f"{var}_sidra")
            v_outra = row.get(f"{var}_{coluna_outra}")
            if pd.isna(v_sidra) or pd.isna(v_outra) or v_outra == 0:
                continue
            div_pct = 100 * (v_sidra - v_outra) / v_outra
            linhas.append({
                "ano": int(row["ano"]),
                "variavel": var,
                "sidra": v_sidra,
                coluna_outra: v_outra,
                "divergencia_%": round(div_pct, 1),
                "alerta": abs(div_pct) > limiar,
            })
    return pd.DataFrame(linhas)


def graficos(comp: pd.DataFrame, dir_saida, nome_fonte: str, nome_arquivo: str,
             coluna_outra: str) -> None:
    variaveis = [v for v in VARIAVEIS_COMPARAVEIS if v in comp["variavel"].unique()]
    fig, eixos = plt.subplots(1, len(variaveis), figsize=(5 * len(variaveis), 4.2))
    if len(variaveis) == 1:
        eixos = [eixos]
    for ax, var in zip(eixos, variaveis):
        g = comp[comp["variavel"] == var].sort_values("ano")
        ax.plot(g["ano"], g["sidra"], marker="o", ms=4, label="SIDRA/PAM")
        ax.plot(g["ano"], g[coluna_outra], marker="s", ms=4, label=nome_fonte)
        ax.set_title(var)
        ax.set_xlabel("Ano")
        ax.grid(alpha=0.3)
        ax.legend()
    fig.suptitle(f"SIDRA/PAM x {nome_fonte} -- totais estaduais (RS)")
    fig.tight_layout()
    fig.savefig(dir_saida / nome_arquivo, dpi=150)
    plt.close(fig)


def comparar_multiplas(sidra_est: pd.DataFrame, fontes: dict, limiar: float) -> pd.DataFrame:
    """Como `comparar`, mas com N fontes de uma vez (merge externo por ano).

    `fontes` é um dict {nome_coluna: DataFrame}, ex. {"emater": df_emater,
    "conab": df_conab}. Uma linha por (ano, variável); a divergência % de cada
    fonte contra o SIDRA só é calculada nos anos em que as duas cobrem
    (colunas em falta ficam NaN).
    """
    fusao = sidra_est.rename(columns={c: f"{c}_sidra" for c in VARIAVEIS_COMPARAVEIS})
    for nome, df in fontes.items():
        fusao = fusao.merge(
            df.rename(columns={c: f"{c}_{nome}" for c in VARIAVEIS_COMPARAVEIS}),
            on="ano", how="outer",
        )
    fusao = fusao.sort_values("ano")

    linhas = []
    for _, row in fusao.iterrows():
        for var in VARIAVEIS_COMPARAVEIS:
            v_sidra = row.get(f"{var}_sidra")
            linha = {"ano": int(row["ano"]), "variavel": var, "sidra": v_sidra}
            for nome in fontes:
                v_outra = row.get(f"{var}_{nome}")
                linha[nome] = v_outra
                if pd.isna(v_sidra) or pd.isna(v_outra) or v_outra == 0:
                    linha[f"divergencia_%_{nome}"] = None
                else:
                    linha[f"divergencia_%_{nome}"] = round(100 * (v_sidra - v_outra) / v_outra, 1)
            if pd.isna(v_sidra) and all(pd.isna(row.get(f"{var}_{n}")) for n in fontes):
                continue
            linhas.append(linha)
    return pd.DataFrame(linhas)


def graficos_combinados(comp: pd.DataFrame, dir_saida, nomes_fontes: dict,
                         nome_arquivo: str) -> None:
    """`nomes_fontes` é {nome_coluna: rótulo legível}, ex. {"emater": "Emater-RS/Ascar"}."""
    marcadores = ["s", "^", "D", "v"]
    variaveis = [v for v in VARIAVEIS_COMPARAVEIS if v in comp["variavel"].unique()]
    fig, eixos = plt.subplots(1, len(variaveis), figsize=(5 * len(variaveis), 4.2))
    if len(variaveis) == 1:
        eixos = [eixos]
    for ax, var in zip(eixos, variaveis):
        g = comp[comp["variavel"] == var].sort_values("ano")
        ax.plot(g["ano"], g["sidra"], marker="o", ms=4, label="SIDRA/PAM")
        for (nome, rotulo), marcador in zip(nomes_fontes.items(), marcadores):
            if nome in g.columns and g[nome].notna().any():
                ax.plot(g["ano"], g[nome], marker=marcador, ms=4, label=rotulo)
        ax.set_title(var)
        ax.set_xlabel("Ano")
        ax.grid(alpha=0.3)
        ax.legend()
    fig.suptitle("SIDRA/PAM x todas as fontes -- totais estaduais (RS)")
    fig.tight_layout()
    fig.savefig(dir_saida / nome_arquivo, dpi=150)
    plt.close(fig)
