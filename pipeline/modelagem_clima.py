"""
Modelagem: Regressão Múltipla e Painel com Efeitos Fixos
============================================================

Lê o painel final (painel_soja_clima_rs.csv) e ajusta:

  1. Regressão linear múltipla (OLS "pooled", ignorando a estrutura de painel)
     - Diagnóstico de resíduos (normalidade, heterocedasticidade)
     - VIF (variance inflation factor) para multicolinearidade formal
  2. Regressão em painel com efeitos fixos por município
     - Controla por características de solo/latitude etc. que não mudam no tempo
     - É o modelo mais defensável estatisticamente para este tipo de dado

Depende de: statsmodels, linearmodels (para o efeito fixo em painel)
Instale com: pip install statsmodels linearmodels --break-system-packages
"""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from statsmodels.stats.diagnostic import het_breuschpagan
from statsmodels.stats.outliers_influence import variance_inflation_factor
from statsmodels.stats.stattools import jarque_bera

from culturas import RENOMEAR_SIDRA, adicionar_argumento_cultura, get_cultura
from caminhos import DIR_MODELO

DIR_SAIDA = DIR_MODELO   # sobrescrito em __main__ com a subpasta da cultura


def carregar_painel(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df = df.rename(columns=RENOMEAR_SIDRA)
    df = df.dropna(subset=["rendimento_kg_ha", "precip_total_mm", "temp_media_c"])
    return df


# ----------------------------------------------------------------------------
# 1. Regressão pooled (OLS simples)
# ----------------------------------------------------------------------------

def rodar_ols_pooled(df: pd.DataFrame):
    print("=" * 70)
    print("1. REGRESSÃO OLS POOLED")
    print("=" * 70)

    # 'ano' entra como tendência linear -- captura ganho tecnológico/genético
    # ao longo do tempo (é uma simplificação; ver painel de efeitos fixos abaixo
    # para um controle mais completo)
    formula = "rendimento_kg_ha ~ precip_total_mm + temp_media_c + meses_com_geada + ano"
    modelo = smf.ols(formula, data=df).fit()
    print(modelo.summary())

    with open(DIR_SAIDA / "ols_pooled_summary.txt", "w") as f:
        f.write(modelo.summary().as_text())
    print(f"\nResumo salvo em: {DIR_SAIDA / 'ols_pooled_summary.txt'}")

    return modelo


# ----------------------------------------------------------------------------
# Diagnósticos
# ----------------------------------------------------------------------------

def diagnosticar_residuos(modelo, df: pd.DataFrame):
    print("\n" + "=" * 70)
    print("2. DIAGNÓSTICO DE RESÍDUOS")
    print("=" * 70)

    residuos = modelo.resid
    ajustados = modelo.fittedvalues

    # Teste de normalidade dos resíduos (Jarque-Bera)
    jb_stat, jb_p, skew, kurtosis = jarque_bera(residuos)
    print(f"Jarque-Bera: estatística={jb_stat:.3f}, p-valor={jb_p:.3f}")
    if jb_p < 0.05:
        print("  -> Resíduos provavelmente NÃO seguem distribuição normal (p < 0.05).")
        print("     Considere transformações (ex: log) ou métodos robustos.")
    else:
        print("  -> Sem evidência forte contra normalidade dos resíduos.")

    # Teste de heterocedasticidade (Breusch-Pagan)
    exog = modelo.model.exog
    bp_stat, bp_p, _, _ = het_breuschpagan(residuos, exog)
    print(f"\nBreusch-Pagan: estatística={bp_stat:.3f}, p-valor={bp_p:.3f}")
    if bp_p < 0.05:
        print("  -> Evidência de heterocedasticidade (p < 0.05).")
        print("     Considere erros-padrão robustos (ex: modelo.fit(cov_type='HC3')).")
    else:
        print("  -> Sem evidência forte de heterocedasticidade.")

    # Gráficos de diagnóstico
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    axes[0].scatter(ajustados, residuos, alpha=0.5, color="#2c7a3f")
    axes[0].axhline(0, color="black", linestyle="--", linewidth=1)
    axes[0].set_xlabel("Valores ajustados")
    axes[0].set_ylabel("Resíduos")
    axes[0].set_title("Resíduos x Ajustados")
    axes[0].grid(alpha=0.3)

    sm.qqplot(residuos, line="45", fit=True, ax=axes[1])
    axes[1].set_title("QQ-plot dos resíduos")

    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "01_diagnostico_residuos.png", dpi=150)
    plt.close(fig)
    print(f"\nGráfico salvo: {DIR_SAIDA / '01_diagnostico_residuos.png'}")


def calcular_vif(df: pd.DataFrame, variaveis: list):
    print("\n" + "=" * 70)
    print("3. VIF (VARIANCE INFLATION FACTOR)")
    print("=" * 70)
    print("Regra prática: VIF > 5 indica multicolinearidade preocupante; > 10 é grave.\n")

    X = sm.add_constant(df[variaveis])
    vif_dados = pd.DataFrame({
        "variavel": X.columns,
        "VIF": [variance_inflation_factor(X.values, i) for i in range(X.shape[1])],
    })
    vif_dados = vif_dados[vif_dados["variavel"] != "const"]
    print(vif_dados.round(2).to_string(index=False))

    if (vif_dados["VIF"] > 5).any():
        print("\nAviso: pelo menos uma variável com VIF > 5. Considere remover uma das")
        print("variáveis correlacionadas ou combiná-las (ex: um índice climático único).")

    return vif_dados


# ----------------------------------------------------------------------------
# 2. Painel com efeitos fixos por município
# ----------------------------------------------------------------------------

def rodar_painel_efeitos_fixos(df: pd.DataFrame):
    print("\n" + "=" * 70)
    print("4. PAINEL COM EFEITOS FIXOS POR MUNICÍPIO")
    print("=" * 70)

    try:
        from linearmodels.panel import PanelOLS
    except ImportError:
        print(
            "Pacote 'linearmodels' não encontrado. Instale com:\n"
            "  pip install linearmodels --break-system-packages\n"
            "Pulando a etapa de painel com efeitos fixos."
        )
        return None

    df_painel = df.set_index(["municipio", "ano"])

    modelo = PanelOLS.from_formula(
        "rendimento_kg_ha ~ precip_total_mm + temp_media_c + meses_com_geada + EntityEffects",
        data=df_painel,
    )
    resultado = modelo.fit(cov_type="clustered", cluster_entity=True)
    print(resultado)

    with open(DIR_SAIDA / "painel_efeitos_fixos_summary.txt", "w") as f:
        f.write(str(resultado))
    print(f"\nResumo salvo em: {DIR_SAIDA / 'painel_efeitos_fixos_summary.txt'}")

    return resultado


# ----------------------------------------------------------------------------
# Comparação final
# ----------------------------------------------------------------------------

def comparar_modelos(ols_modelo, painel_resultado):
    print("\n" + "=" * 70)
    print("5. RESUMO COMPARATIVO")
    print("=" * 70)

    print(f"OLS pooled - R²: {ols_modelo.rsquared:.3f}")
    print("Coeficientes OLS pooled:")
    print(ols_modelo.params.round(2))

    if painel_resultado is not None:
        print(f"\nPainel (efeitos fixos) - R² (within): {painel_resultado.rsquared_within:.3f}")
        print("Coeficientes painel:")
        print(painel_resultado.params.round(2))
        print(
            "\nNota: se os coeficientes climáticos mudarem muito entre OLS pooled e "
            "painel, é sinal de que características fixas do município (solo, relevo, "
            "manejo típico da região) estavam confundindo a relação clima-produtividade "
            "no modelo pooled. O painel é geralmente a estimativa mais confiável aqui."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Modelagem: OLS pooled + painel de efeitos fixos")
    adicionar_argumento_cultura(parser)
    cultura = get_cultura(parser.parse_args().cultura)

    DIR_SAIDA = cultura.dir_modelo
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    print(f"Cultura: {cultura.nome}")

    df = carregar_painel(cultura.path_painel_anual)

    ols_modelo = rodar_ols_pooled(df)
    diagnosticar_residuos(ols_modelo, df)
    calcular_vif(df, ["precip_total_mm", "temp_media_c", "meses_com_geada", "ano"])
    painel_resultado = rodar_painel_efeitos_fixos(df)
    comparar_modelos(ols_modelo, painel_resultado)

    print("\n" + "=" * 70)
    print(f"Modelagem concluída. Saídas em: {DIR_SAIDA.resolve()}")
    print("=" * 70)
