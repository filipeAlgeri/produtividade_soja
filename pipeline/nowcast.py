"""
Previsão DURANTE a safra (nowcast) com o clima já observado
===========================================================
A projeção padrão (projecao_clima.py) sorteia o clima da safra inteira entre
anos históricos. Durante a safra, parte desse clima já aconteceu. Aqui cada
cenário é:

    clima OBSERVADO até a data de corte  +  restante da safra copiado de um
    ano histórico (mesmas datas do calendário)

As variáveis do modelo são calculadas sobre esse diário "costurado" com as
MESMAS funções da etapa 6 (features_intrasafra.py), e os cenários entram no
mesmo Monte Carlo de projecao_clima.projetar() (resíduo por ano, fora da
amostra). Com o corte antes do plantio, o resultado é a projeção climatológica
de sempre; com o corte depois da janela crítica, a incerteza do clima quase
some e sobra a do modelo.

Fonte do clima: NASA POWER (coleta_clima_nasa_power.py), a única atualizada
durante a safra. Dois modos (MODO_PADRAO por cultura):

  "nasa"      -- modelo TREINADO com o painel da NASA (trigo: com essa fonte o
                 modelo é tão bom quanto com o INMET);
  "traduzido" -- modelo do INMET, e as variáveis brutas da NASA convertidas à
                 escala do INMET por uma regressão linear POR ESTAÇÃO, ajustada
                 só com safras anteriores (soja/milho: o modelo treinado na NASA
                 perde para o do INMET; traduzido, fica perto dele e muito
                 melhor que o clima sorteado -- erro estadual 2017-2024 com a
                 safra inteira observada: soja 14,9 % x 35,0 %, milho 22,8 % x
                 42,4 %).

Uso:
  python nowcast.py --cultura trigo                      # safra em curso, corte = último dia com dado
  python nowcast.py --cultura trigo --backtest           # nowcast x climatologia em safras passadas
Saída: resultados/projecao/<c>/nowcast_estadual.csv, nowcast_municipio.csv,
       nowcast_backtest.csv (com --backtest)
"""

import argparse
from datetime import date

import numpy as np
import pandas as pd

import projecao_clima as pc
from caminhos import DIR_CLIMA
from culturas import adicionar_argumento_cultura, get_cultura
from features_intrasafra import (
    PATH_PAREAMENTO, features_diarias_por_estacao_safra, features_por_estacao_safra,
    intervalo_diario, mensal_de_diario,
)

PATH_NASA_DIARIO = DIR_CLIMA / "nasa_power_diario.csv"

MODO_PADRAO = {"trigo": "nasa", "soja": "traduzido", "milho": "traduzido"}

# Variáveis brutas convertidas no modo "traduzido" (as derivadas -- déficit
# hídrico e interação -- são recalculadas depois, por derivar_features).
BRUTAS_TRADUCAO = ["precip_ciclo_anom_mm", "dias_calor_decfev_d", "dias_secos_decfev_d",
                   "precip_critico_mm", "precip_colheita_mm", "temp_max_critico_c",
                   "dias_geada_critico_d"]
MIN_ANOS_TRADUCAO = 8   # anos por estação para a regressão própria; abaixo, a geral


# ---------------------------------------------------------------------------
# Janela da safra e diário "costurado"
# ---------------------------------------------------------------------------

def periodo_safra(cultura, Y: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Primeiro e último dia de todos os meses que alguma feature usa na safra Y."""
    meses = list(cultura.meses_ciclo)
    for jan in list(cultura.janelas.values()) + list(cultura.janelas_diarias.values()):
        meses += list(jan)
    dias = intervalo_diario(meses, Y)
    return dias[0], dias[-1]


def diario_costurado(diario: pd.DataFrame, Y: int, corte: pd.Timestamp,
                     ano_hist: int, ini: pd.Timestamp, fim: pd.Timestamp) -> pd.DataFrame:
    """Diário da safra Y: observado em [ini, corte], e (corte, fim] copiado da
    safra `ano_hist` (mesmo dia do calendário, Y - ano_hist anos antes)."""
    obs = diario[(diario["data"] >= ini) & (diario["data"] <= corte)]
    if corte >= fim:
        return obs
    alvo = pd.date_range(corte + pd.Timedelta(days=1), fim)
    alvo = alvo[~((alvo.month == 2) & (alvo.day == 29))]
    origem = alvo - pd.DateOffset(years=Y - ano_hist)
    mapa = pd.Series(alvo, index=origem)
    hist = diario[diario["data"].isin(mapa.index)].copy()
    hist["data"] = hist["data"].map(mapa)
    return pd.concat([obs, hist], ignore_index=True)


def medias_historicas(diario: pd.DataFrame, cultura, ate_ano: int) -> dict:
    """Médias por estação, nas safras <= ate_ano, das grandezas que o pipeline
    transforma em anomalia (a anomalia de um cenário é contra o histórico, não
    contra ele mesmo)."""
    d = diario[diario["data"].dt.year <= ate_ano + 1]
    fm = features_por_estacao_safra(mensal_de_diario(d), cultura)
    fd = features_diarias_por_estacao_safra(d, cultura)
    fm, fd = fm[fm["ano"] <= ate_ano], fd[fd["ano"] <= ate_ano]
    return {
        "precip_critico_mm": fm.groupby("codigo_estacao")["precip_critico_mm"].mean(),
        "precip_ciclo_nd_mm": fd.groupby("codigo_estacao")["precip_ciclo_nd_mm"].mean(),
    }


def features_cenario(diario_safra: pd.DataFrame, cultura, Y: int, medias: dict) -> pd.DataFrame:
    """Variáveis da safra Y (por estação) a partir de um diário só dessa safra."""
    fm = features_por_estacao_safra(mensal_de_diario(diario_safra), cultura)
    fd = features_diarias_por_estacao_safra(diario_safra, cultura)
    fm, fd = fm[fm["ano"] == Y], fd[fd["ano"] == Y]
    f = fm.merge(fd.drop(columns=["precip_ciclo_anom_mm"], errors="ignore"),
                 on=["codigo_estacao", "ano"], how="outer")
    f["anomalia_precip_critico_mm"] = f["precip_critico_mm"] - f["codigo_estacao"].map(medias["precip_critico_mm"])
    if "precip_ciclo_nd_mm" in f:
        f["precip_ciclo_anom_mm"] = f["precip_ciclo_nd_mm"] - f["codigo_estacao"].map(medias["precip_ciclo_nd_mm"])
    return f


def coef_traducao(painel_inmet: pd.DataFrame, painel_nasa: pd.DataFrame, ate_ano: int) -> dict:
    """{variável: {estação: (b, a)}} de INMET = a + b*NASA, por estação, com as
    safras <= ate_ano em que as duas fontes existem (chave "__geral__" =
    regressão com todas as estações, usada como reserva)."""
    chave = ["codigo_estacao", "ano"]
    cols = [c for c in BRUTAS_TRADUCAO if c in painel_inmet and c in painel_nasa]
    i = painel_inmet[painel_inmet["ano"] <= ate_ano].drop_duplicates(chave)[chave + cols]
    n = painel_nasa[painel_nasa["ano"] <= ate_ano].drop_duplicates(chave)[chave + cols]
    j = i.merge(n, on=chave, suffixes=("", "_nasa"))
    coefs = {}
    for c in cols:
        d = j.dropna(subset=[c, c + "_nasa"])
        if len(d) < 10 or d[c + "_nasa"].std() == 0:
            continue
        por = {"__geral__": tuple(np.polyfit(d[c + "_nasa"], d[c], 1))}
        for est, g in d.groupby("codigo_estacao"):
            if len(g) >= MIN_ANOS_TRADUCAO and g[c + "_nasa"].std() > 0:
                por[est] = tuple(np.polyfit(g[c + "_nasa"], g[c], 1))
        coefs[c] = por
    return coefs


def traduzir(est: pd.DataFrame, coefs: dict) -> pd.DataFrame:
    """Aplica a tradução NASA -> escala INMET às variáveis por estação."""
    est = est.copy()
    for c, por in coefs.items():
        if c in est:
            b_a = est["codigo_estacao"].map(lambda e: por.get(e, por["__geral__"]))
            est[c] = [b * x + a for (b, a), x in zip(b_a, est[c])]
    return est


def tabela_cenarios(diario, cultura, Y, corte, anos_hist, pareamento, features,
                    coefs: dict | None = None) -> pd.DataFrame:
    """Uma linha por (município, cenário): `ano` = ano histórico que completa a
    safra -- é o rótulo que projetar() sorteia como "ano de clima"."""
    ini, fim = periodo_safra(cultura, Y)
    medias = medias_historicas(diario, cultura, ate_ano=Y - 1)
    linhas = []
    for h in anos_hist:
        f = features_cenario(diario_costurado(diario, Y, corte, h, ini, fim), cultura, Y, medias)
        f["ano"] = h
        linhas.append(f)
    est = pd.concat(linhas, ignore_index=True)
    if coefs:
        est = traduzir(est, coefs)
    df = pareamento.merge(est, on="codigo_estacao")
    df = pc.derivar_features(df)
    return df.dropna(subset=features)


# ---------------------------------------------------------------------------
# Nowcast de uma safra
# ---------------------------------------------------------------------------

def carregar_base(cultura, modo: str):
    """Painel de TREINO (NASA no modo "nasa", INMET no "traduzido"), o diário da
    NASA, o pareamento e -- no modo traduzido -- os dois painéis brutos para a
    tradução."""
    path_nasa = cultura.path_painel_features_nasa_power
    path_treino = path_nasa if modo == "nasa" else cultura.path_painel_features
    caminho, rotulo, features = pc.escolher_painel_e_features(cultura, path_treino)
    painel = pc.carregar_painel(caminho, features, cultura.ano_inicio_modelo)
    diario = pd.read_csv(PATH_NASA_DIARIO, parse_dates=["data"])
    par = pd.read_csv(PATH_PAREAMENTO).rename(columns={"codigo_ibge": "codigo_municipio"})
    brutos = None
    if modo == "traduzido":
        brutos = (pd.read_csv(cultura.path_painel_features), pd.read_csv(path_nasa))
    return painel, diario, par[["codigo_municipio", "codigo_estacao"]], features, rotulo, brutos


def nowcast(painel, diario, pareamento, cultura, features, Y: int, corte: pd.Timestamp,
            n_sim: int = 1000, amostras: dict | None = None, brutos=None):
    """Treina com as safras < Y do painel (NASA), monta os cenários parciais da
    safra Y e roda o Monte Carlo. Retorna (municipal, estadual)."""
    treino = painel[painel["ano"] < Y]
    ano_ref = int(treino["ano"].median())
    modelo = pc.ModeloWithin(features, ano_ref, log_y=cultura.alvo_log).ajustar(treino)
    modelo.calcular_residuos_fora_amostra(treino)
    anos_hist = [a for a in sorted(treino["ano"].unique())][-pc.JANELA_CENARIOS:]
    coefs = coef_traducao(*brutos, ate_ano=Y - 1) if brutos else None
    cen = tabela_cenarios(diario[diario["data"] <= corte], cultura, Y, corte, anos_hist,
                          pareamento, features, coefs=coefs)
    # histórico completo (para os anos sorteados) só até o corte -- nada do futuro
    area = pc.projetar_area(treino, [Y])
    muni, est, _ = pc.projetar(cen, modelo, [Y], n_sim=n_sim, features=features,
                               area_proj=area, amostras=amostras)
    return muni, est


def backtest_nowcast(painel, diario, pareamento, cultura, features, mes_dia: tuple[int, int],
                     primeiro: int, n_sim: int = 400, brutos=None) -> pd.DataFrame:
    """Para cada safra T: nowcast com corte em mes_dia (do ano civil em que
    cai essa data dentro da safra) x projeção climatológica (corte antes do
    plantio), ambos treinados com safras < T. Compara com o observado."""
    linhas = []
    for T in [a for a in sorted(painel["ano"].unique()) if a >= primeiro]:
        ini, fim = periodo_safra(cultura, T)
        corte = pd.Timestamp(ini.year, *mes_dia)
        if corte < ini:
            corte = pd.Timestamp(ini.year + 1, *mes_dia)
        teste = painel[painel["ano"] == T].set_index("codigo_municipio")
        for rotulo, c in [("climatologia", ini - pd.Timedelta(days=1)), ("nowcast", corte)]:
            am = {}
            nowcast(painel, diario[diario["data"] <= c], pareamento, cultura, features, T, c,
                    n_sim=n_sim, amostras=am, brutos=brutos)
            a = am[T]
            cods = np.asarray(a["municipios"])
            ok = np.isin(cods, teste.index)
            rend, area = a["rend"][:, ok], a["area"][:, ok]
            obs_area = teste.loc[cods[ok], "area_colhida_ha"].to_numpy(float)
            obs_rend = teste.loc[cods[ok], "rendimento_kg_ha"].to_numpy(float)
            # mesmo peso (área observada) no simulado e no observado: compara só o rendimento
            sim = (rend * obs_area).sum(axis=1) / obs_area.sum()
            obs = float((obs_rend * obs_area).sum() / obs_area.sum())
            p10, p50, p90 = np.percentile(sim, [10, 50, 90])
            linhas.append({
                "ano_teste": T, "metodo": rotulo, "corte": c.date().isoformat(),
                "p10": p10, "p50": p50, "p90": p90, "obs": obs,
                "erro_p50_pct": 100 * (p50 - obs) / obs,
                "dentro_p10_p90": bool(p10 <= obs <= p90),
                "crps_rel_%": 100 * pc._crps_amostral(sim, obs) / obs,
                "largura_rel_%": 100 * (p90 - p10) / p50,
            })
            print(f"  {T} {rotulo:12s} corte {c.date()}  P50 {p50:7.0f} [{p10:6.0f}-{p90:6.0f}]  obs {obs:6.0f}  "
                  f"erro {linhas[-1]['erro_p50_pct']:+5.1f}%", flush=True)
    return pd.DataFrame(linhas)


def main():
    ap = argparse.ArgumentParser(description="Previsão durante a safra com o clima já observado (NASA POWER)")
    adicionar_argumento_cultura(ap)
    ap.add_argument("--safra", type=int, default=None, help="Ano da safra (padrão SIDRA). Padrão: a em curso")
    ap.add_argument("--corte", default=None, help="Data de corte AAAA-MM-DD (padrão: último dia com dado)")
    ap.add_argument("--n-sim", type=int, default=1000)
    ap.add_argument("--modo", choices=["nasa", "traduzido"], default=None,
                    help="Padrão por cultura (MODO_PADRAO)")
    ap.add_argument("--backtest", action="store_true", help="Nowcast x climatologia em safras passadas")
    ap.add_argument("--corte-backtest", default=None,
                    help="MM-DD do corte no backtest (padrão: o mesmo dia do ano do último dado)")
    args = ap.parse_args()

    cultura = get_cultura(args.cultura)
    pc.K_TENDENCIA_RECENTE = cultura.k_tendencia_recente
    modo = args.modo or MODO_PADRAO.get(cultura.slug, "nasa")
    painel, diario, par, features, rotulo, brutos = carregar_base(cultura, modo)
    ultimo_dado = diario["data"].max()
    dir_saida = cultura.dir_projecao
    print(f"Nowcast -- {cultura.nome} | modo {modo} | features: {rotulo}\n  clima NASA POWER até {ultimo_dado.date()}")

    if args.backtest:
        md = tuple(int(x) for x in (args.corte_backtest or ultimo_dado.strftime("%m-%d")).split("-"))
        bt = backtest_nowcast(painel, diario, par, cultura, features, md, cultura.ano_inicio_modelo + 5,
                              brutos=brutos)
        bt["modo"] = modo
        bt.to_csv(dir_saida / "nowcast_backtest.csv", index=False)
        r = bt.groupby("metodo").agg(anos=("ano_teste", "count"), erro_abs_p50=("erro_p50_pct", lambda s: s.abs().mean()),
                                     cobertura=("dentro_p10_p90", "mean"), crps=("crps_rel_%", "mean"),
                                     largura=("largura_rel_%", "mean"))
        print("\n" + r.round(2).to_string())
        return

    hoje = pd.Timestamp(date.today())
    Y = args.safra
    if Y is None:
        mes = hoje.month
        Y = (hoje.year + 1 if mes >= 7 else hoje.year) if cultura.perfil != "inverno" else (hoje.year if mes >= 3 else hoje.year - 1)
    corte = pd.Timestamp(args.corte) if args.corte else ultimo_dado
    ini, fim = periodo_safra(cultura, Y)
    frac = float(np.clip((corte - ini).days / max((fim - ini).days, 1), 0, 1))
    print(f"  safra {Y}: {ini.date()} a {fim.date()} | corte {corte.date()} ({100 * frac:.0f}% do período observado)")
    muni, est = nowcast(painel, diario, par, cultura, features, Y, corte, n_sim=args.n_sim, brutos=brutos)
    est["corte"], est["fracao_observada"], est["modo"] = corte.date().isoformat(), round(frac, 3), modo
    muni["corte"] = corte.date().isoformat()
    est.to_csv(dir_saida / "nowcast_estadual.csv", index=False)
    muni.to_csv(dir_saida / "nowcast_municipio.csv", index=False)
    print(est.round(0).to_string(index=False))


if __name__ == "__main__":
    main()
