"""
Síntese multicultura (Fase 3)
=============================

Consolida os três pipelines (soja, milho, trigo) numa comparação única:

  1. Tabela cultura x driver de clima x coeficiente + desempenho no backtest.
  2. Projeção estadual dos 3 anos seguintes das três culturas lado a lado.
  3. Competição por área:
     - evolução da área colhida estadual das três culturas (2000-hoje);
     - participação do milho na área de grãos de verão (soja + milho);
     - intensidade de "trigo sobre soja" (área trigo Y / área soja Y) -- proxy
       de dupla safra de inverno;
     - substituição soja <-> milho no nível municipal (correlação das variações
       anuais de área log dentro de cada município).

Entradas: dados/sidra/{cultura}_rs_limpo.csv, resultados/projecao/{cultura}/*.csv
Saídas:   resultados/sintese/  (CSVs + PNGs) e um resumo no terminal.

Depende de: pandas, numpy, matplotlib
"""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from culturas import CULTURAS
from caminhos import DIR_SINTESE

DIR_SAIDA = DIR_SINTESE
CULTURAS_ORDEM = ["soja", "milho", "trigo"]
CORES = {"soja": "#2c7a3f", "milho": "#e08e2a", "trigo": "#4c72b0"}

# Drivers de clima por cultura: coeficientes do estimador within (ver
# projecao_clima.py / RELATORIO_*.md). soja e milho em log-rendimento; trigo em
# nível (kg/ha). Mantidos aqui como tabela de referência para a síntese.
COEFS = {
    "soja": {"alvo": "log", "r2_within": 0.56, "resid": "±25%",
             "coef": {"deficit_hidrico_ciclo_mm": -0.00069, "deficit_x_calor": -0.00355,
                      "dias_secos_decfev_d": -0.00964, "dias_calor_decfev_d": -0.01686,
                      "tendencia_ano": +0.0180}},
    "milho": {"alvo": "log", "r2_within": 0.25, "resid": "±37%",
              "coef": {"deficit_hidrico_ciclo_mm": -0.00072, "deficit_x_calor": +0.00021,
                       "dias_secos_decfev_d": -0.00646, "dias_calor_decfev_d": -0.01763,
                       "tendencia_ano": +0.0298}},
    "trigo": {"alvo": "nível (kg/ha)", "r2_within": 0.32, "resid": "±25%",
              "coef": {"dias_geada_critico_d": -65.4, "precip_critico_mm": -1.55,
                       "precip_colheita_mm": -0.92, "temp_max_critico_c": -126.4,
                       "tendencia_ano": +32.1}},
}


def carregar_areas() -> pd.DataFrame:
    """Painel município x ano com área colhida (ha) e rendimento (kg/ha) das três culturas."""
    partes = []
    for slug in CULTURAS_ORDEM:
        d = pd.read_csv(CULTURAS[slug].path_sidra_limpo)
        d = d[pd.to_numeric(d["ano"], errors="coerce").notna()].copy()
        d["ano"] = d["ano"].astype(int)
        d = d.rename(columns={"216": "area", "112": "rend"})
        d = d[["codigo_municipio", "ano", "area", "rend"]]
        d["cultura"] = slug
        partes.append(d)
    longo = pd.concat(partes, ignore_index=True)
    longo["area"] = pd.to_numeric(longo["area"], errors="coerce").fillna(0.0)
    return longo


def tabela_comparativa() -> pd.DataFrame:
    """cultura x (alvo, R² within, resíduo, RMSE modelo/só-tend/persist, projeção 2024)."""
    linhas = []
    for slug in CULTURAS_ORDEM:
        dir_proj = CULTURAS[slug].dir_projecao
        bt = pd.read_csv(dir_proj / "backtest_municipal.csv")
        rmse = bt.groupby("metodo")["rmse"].mean()
        proj = pd.read_csv(dir_proj / "projecao_estadual.csv").iloc[0]
        area_bt = pd.read_csv(dir_proj / "backtest_area.csv")
        mape = area_bt[area_bt["metodo"] == "tendencia"]["mape_%"].mean()
        linhas.append({
            "cultura": CULTURAS[slug].nome,
            "alvo": COEFS[slug]["alvo"],
            "R2_within": COEFS[slug]["r2_within"],
            "resid_rend": COEFS[slug]["resid"],
            "rmse_modelo": round(rmse["modelo"], 0),
            "rmse_so_tend": round(rmse["so_tend"], 0),
            "rmse_persist": round(rmse["persist"], 0),
            "ganho_vs_melhor_baseline_%": round(
                100 * (1 - rmse["modelo"] / min(rmse["so_tend"], rmse["persist"])), 1),
            "area_mape_tendencia_%": round(mape, 1),
            "proj2024_rend_p50": round(proj["rend_ponderado_p50"], 0),
            "proj2024_area_Mha": round(proj["area_colhida_ha_p50"] / 1e6, 2),
            "proj2024_prod_Mt": round(proj["prod_t_p50"] / 1e6, 1),
        })
    return pd.DataFrame(linhas)


def tabela_drivers() -> pd.DataFrame:
    """cultura x driver de clima x coeficiente (long form)."""
    linhas = []
    for slug in CULTURAS_ORDEM:
        for driver, v in COEFS[slug]["coef"].items():
            linhas.append({"cultura": slug, "driver": driver, "coef": v})
    return pd.DataFrame(linhas)


def serie_area_estadual(longo: pd.DataFrame) -> pd.DataFrame:
    piv = (longo.groupby(["ano", "cultura"])["area"].sum()
           .unstack("cultura").reindex(columns=CULTURAS_ORDEM) / 1e6)
    return piv


def competicao_verao(longo: pd.DataFrame) -> pd.DataFrame:
    """Participação do milho na área de grãos de verão (soja + milho), por ano."""
    v = longo[longo["cultura"].isin(["soja", "milho"])]
    piv = v.groupby(["ano", "cultura"])["area"].sum().unstack("cultura")
    piv["share_milho_%"] = 100 * piv["milho"] / (piv["soja"] + piv["milho"])
    return piv


def intensidade_trigo_sobre_soja(longo: pd.DataFrame) -> pd.Series:
    a = longo.groupby(["ano", "cultura"])["area"].sum().unstack("cultura")
    return (a["trigo"] / a["soja"]).rename("trigo/soja")


def substituicao_municipal(longo: pd.DataFrame) -> dict:
    """
    Correlação, dentro de cada município, entre a variação anual de log-área de
    soja e a de milho. Negativa => substituição (uma cresce quando a outra cai).
    """
    w = (longo[longo["cultura"].isin(["soja", "milho"])]
         .pivot_table(index=["codigo_municipio", "ano"], columns="cultura", values="area"))
    w = w[(w["soja"] > 0) & (w["milho"] > 0)].sort_index()
    dif = (np.log(w).groupby(level="codigo_municipio").diff().dropna())
    r_pooled = dif["soja"].corr(dif["milho"])

    por_muni = []
    for cod, g in dif.groupby(level="codigo_municipio"):
        if len(g) >= 8 and g["soja"].std() > 0 and g["milho"].std() > 0:
            por_muni.append(g["soja"].corr(g["milho"]))
    por_muni = pd.Series(por_muni).dropna()
    return {"r_pooled": r_pooled, "r_mediano_municipal": por_muni.median(),
            "n_municipios": len(por_muni), "frac_negativa": (por_muni < 0).mean()}


# ---------------------------------------------------------------------------
# Gráficos
# ---------------------------------------------------------------------------

def graficos(longo, area_est, verao, trigo_soja, subst):
    DIR_SAIDA.mkdir(exist_ok=True)

    # 1. área colhida estadual das três culturas
    fig, ax = plt.subplots(figsize=(9, 5))
    for c in CULTURAS_ORDEM:
        ax.plot(area_est.index, area_est[c], marker="o", ms=3, color=CORES[c], label=c)
    ax.set_title("Área colhida estadual — RS (milhões de ha)")
    ax.set_xlabel("Ano"); ax.set_ylabel("milhões de ha"); ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(DIR_SAIDA / "01_area_estadual.png", dpi=150); plt.close(fig)

    # 2. participação do milho na área de verão + intensidade trigo/soja
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 4.5))
    a1.plot(verao.index, verao["share_milho_%"], marker="o", color=CORES["milho"])
    a1.set_title("Milho: participação na área de grãos de verão\n(soja + milho)")
    a1.set_xlabel("Ano"); a1.set_ylabel("%"); a1.grid(alpha=0.3)
    a2.plot(trigo_soja.index, 100 * trigo_soja.values, marker="o", color=CORES["trigo"])
    a2.set_title("Trigo sobre soja: área trigo(Y) / área soja(Y)\n(proxy de dupla safra de inverno)")
    a2.set_xlabel("Ano"); a2.set_ylabel("%"); a2.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(DIR_SAIDA / "02_competicao_area.png", dpi=150); plt.close(fig)

    # 3. substituição municipal soja x milho (variações anuais de log-área)
    w = (longo[longo["cultura"].isin(["soja", "milho"])]
         .pivot_table(index=["codigo_municipio", "ano"], columns="cultura", values="area"))
    w = w[(w["soja"] > 0) & (w["milho"] > 0)].sort_index()
    dif = np.log(w).groupby(level="codigo_municipio").diff().dropna()
    fig, ax = plt.subplots(figsize=(6.5, 6))
    ax.scatter(dif["milho"], dif["soja"], s=6, alpha=0.25, color="#4a7c9e")
    lim = np.nanpercentile(np.abs(dif.values), 98)
    ax.set_xlim(-lim, lim); ax.set_ylim(-lim, lim)
    ax.axhline(0, color="k", lw=0.6); ax.axvline(0, color="k", lw=0.6)
    ax.set_xlabel("Δ log área de milho (ano a ano, município)")
    ax.set_ylabel("Δ log área de soja")
    ax.set_title(f"Substituição soja ↔ milho no município\n"
                 f"r pooled = {subst['r_pooled']:+.2f} · "
                 f"r mediano municipal = {subst['r_mediano_municipal']:+.2f}")
    ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(DIR_SAIDA / "03_substituicao_municipal.png", dpi=150); plt.close(fig)


def main():
    DIR_SAIDA.mkdir(exist_ok=True)
    longo = carregar_areas()

    comp = tabela_comparativa()
    drivers = tabela_drivers()
    area_est = serie_area_estadual(longo)
    verao = competicao_verao(longo)
    trigo_soja = intensidade_trigo_sobre_soja(longo)
    subst = substituicao_municipal(longo)

    comp.to_csv(DIR_SAIDA / "comparativo_culturas.csv", index=False)
    drivers.to_csv(DIR_SAIDA / "drivers_clima.csv", index=False)
    area_est.to_csv(DIR_SAIDA / "area_estadual.csv")
    verao.to_csv(DIR_SAIDA / "competicao_verao.csv")

    graficos(longo, area_est, verao, trigo_soja, subst)

    print("=" * 70)
    print("SÍNTESE MULTICULTURA — soja · milho · trigo (RS)")
    print("=" * 70)
    print("\n1. COMPARATIVO DOS MODELOS DE RENDIMENTO\n")
    print(comp.to_string(index=False))
    print("\n2. DRIVERS DE CLIMA (coeficiente do estimador within)\n")
    print(drivers.pivot_table(index="driver", columns="cultura", values="coef")
          .reindex(columns=CULTURAS_ORDEM).to_string())
    print("\n3. ÁREA COLHIDA ESTADUAL (milhões de ha) — início / meio / fim\n")
    print(area_est.loc[[area_est.index.min(), 2012, area_est.index.max()]].round(2).to_string())
    print("\n4. COMPETIÇÃO POR ÁREA\n")
    print(f"  Participação do milho na área de verão (soja+milho): "
          f"{verao['share_milho_%'].iloc[0]:.0f}% ({verao.index.min()}) -> "
          f"{verao['share_milho_%'].iloc[-1]:.0f}% ({verao.index.max()})")
    print(f"  Trigo sobre soja (área trigo/área soja): "
          f"{100*trigo_soja.iloc[0]:.0f}% ({trigo_soja.index.min()}) -> "
          f"{100*trigo_soja.iloc[-1]:.0f}% ({trigo_soja.index.max()})")
    print(f"  Substituição soja<->milho no município (Δ log área ano a ano):")
    print(f"    r pooled = {subst['r_pooled']:+.2f} | "
          f"r mediano municipal = {subst['r_mediano_municipal']:+.2f} | "
          f"{subst['frac_negativa']*100:.0f}% dos {subst['n_municipios']} municípios com r<0")
    print(f"\nCSVs e gráficos em: {DIR_SAIDA.resolve()}/")


if __name__ == "__main__":
    main()
