"""
Projeção Futura da Safra de Soja no RS
=======================================

Projeta rendimento (kg/ha) e produção (t) de soja, por município e para o
estado, para os próximos anos.

Ideia central (decomposição), por padrão em LOG do rendimento -- a resposta ao
clima vira multiplicativa (uma seca tira X% da lavoura, escalando com o
potencial do município) em vez de subtrair sempre os mesmos kg/ha:

    log(rendimento_it) = efeito_fixo_municipio_i
                       + tendencia_tecnologica * ano
                       + resposta_ao_clima(features_it)
                       + residuo_it

Passos:
  1. Estima os coeficientes por um estimador WITHIN (efeitos fixos de município),
     implementado na mão (demeaning) para ficar transparente e fácil de
     extrapolar. A tendência tecnológica entra como 'ano' centrado. `--nivel`
     modela kg/ha (resposta aditiva) em vez de log.
  2. Para cada ano futuro, gera N cenários de clima por reamostragem
     (bootstrap) de anos históricos completos -- assim a estrutura espacial e as
     correlações entre variáveis de clima de um ano real são preservadas.
  3. Roda o modelo em cada cenário, aplicando um resíduo reamostrado por
     município (multiplicativo no modo log), e agrega município -> estado
     ponderando pela área colhida projetada.
  4. Reporta a DISTRIBUIÇÃO (P10 / P50 / P90), não um número único.
  5. Backtesting walk-forward: treina até o ano T, prevê T com o clima OBSERVADO
     de T (isola a qualidade do modelo da qualidade do cenário de clima) e
     compara com baselines ingênuos (persistência e só-tendência) e com o outro
     alvo (log vs nível).

Conjunto de preditores de clima (escolhido automaticamente): ver
CONJUNTOS_FEATURES abaixo -- do mais rico (déficit hídrico não-linear +
contagens de dias, exige o painel diário) ao clima anual agregado (MVP).

Área colhida futura: tendência log-linear amortecida por município (a razão
área colhida / plantada é ~1 em todo o RS, então não se modela abandono).
`--area-fixa` volta à premissa simples de média dos últimos 3 anos.

Depende de: pandas, numpy, matplotlib
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

PATH_PAINEL_FEATURES = "painel_soja_clima_features.csv"
PATH_PAINEL_ANUAL = "painel_soja_clima_rs.csv"
DIR_SAIDA = Path("./projecao_output")

RENOMEAR_SIDRA = {
    "109": "area_plantada_ha",
    "216": "area_colhida_ha",
    "214": "quantidade_produzida_t",
    "112": "rendimento_kg_ha",
    "215": "valor_producao_mil_r",
}

# Conjuntos de preditores de clima, em ordem de preferência. O primeiro cujo
# painel tiver TODAS as colunas de `requer` é o escolhido; `features` é o que
# entra no modelo (pode conter colunas derivadas por derivar_features()).
# Todos foram comparados por backtesting walk-forward (menor RMSE fora da amostra).
CONJUNTOS_FEATURES = [
    # Melhor conjunto (backtest). Combina:
    #  - deficit_hidrico_ciclo_mm: quanto a chuva nov-mar ficou ABAIXO do normal
    #    da estação (rectified: excesso de chuva não "credita"); é a não-linearidade
    #    que faltava -- o rendimento desaba na cauda seca, não responde linearmente.
    #  - deficit_x_calor: seca e calor juntos derrubam mais que a soma dos dois.
    #  - contagens de dias secos e de dias de calor (máx > 34 °C) em dez-fev.
    # precip_colheita_mm foi testada e removida: no ano seco a chuva de março não
    # recupera a lavoura já perdida, e o coeficiente positivo inflava a previsão.
    {
        "rotulo": "intra-safra diário + déficit hídrico não-linear",
        "requer": ["precip_ciclo_anom_mm", "dias_calor_decfev_d",
                   "dias_secos_decfev_d"],
        "features": ["deficit_hidrico_ciclo_mm", "deficit_x_calor",
                     "dias_secos_decfev_d", "dias_calor_decfev_d"],
    },
    # Sem os índices de dez-fev: contagens de dias na janela crítica jan-fev.
    {
        "rotulo": "intra-safra diário (contagem de dias jan-fev)",
        "requer": ["dias_secos_critico_d", "dias_calor_critico_d",
                   "precip_critico_mm", "precip_colheita_mm"],
        "features": ["dias_secos_critico_d", "dias_calor_critico_d",
                     "precip_critico_mm", "precip_colheita_mm"],
    },
    # Sem o dado diário: janelas fenológicas a partir do clima mensal.
    {
        "rotulo": "intra-safra mensal (janelas fenológicas)",
        "requer": ["precip_critico_mm", "precip_colheita_mm",
                   "temp_max_critico_c", "meses_secos_ciclo"],
        "features": ["precip_critico_mm", "precip_colheita_mm",
                     "temp_max_critico_c", "meses_secos_ciclo"],
    },
    {
        "rotulo": "anual agregado (MVP)",
        "requer": ["precip_total_mm", "temp_media_c", "meses_com_geada"],
        "features": ["precip_total_mm", "temp_media_c", "meses_com_geada"],
    },
]


def derivar_features(df: pd.DataFrame) -> pd.DataFrame:
    """Colunas derivadas (transformações não-lineares) usadas por alguns
    conjuntos. Só cria a coluna se os insumos existirem."""
    if "precip_ciclo_anom_mm" in df.columns:
        # déficit = o quanto ficou ABAIXO do normal (0 se choveu na média ou mais)
        df["deficit_hidrico_ciclo_mm"] = (-df["precip_ciclo_anom_mm"]).clip(lower=0)
        if "dias_calor_decfev_d" in df.columns:
            df["deficit_x_calor"] = (
                df["deficit_hidrico_ciclo_mm"] * df["dias_calor_decfev_d"] / 100.0
            )
    return df

# Antes de ~2008 a série do INMET tem pouquíssimas estações ativas, o que deixa
# o painel raso e enviesado. Começamos a modelagem a partir daqui.
ANO_INICIO_MODELO = 2008

# Janela de anos históricos usada para sortear cenários de clima e resíduos.
JANELA_CENARIOS = 15

SEED = 42


# ---------------------------------------------------------------------------
# Carga e escolha do conjunto de preditores
# ---------------------------------------------------------------------------

def escolher_painel_e_features(painel_arg: str | None):
    """Decide qual arquivo e qual conjunto de features usar."""
    if painel_arg:
        caminho = painel_arg
    elif Path(PATH_PAINEL_FEATURES).exists():
        caminho = PATH_PAINEL_FEATURES
    else:
        caminho = PATH_PAINEL_ANUAL

    colunas = set(pd.read_csv(caminho, nrows=1).rename(columns=RENOMEAR_SIDRA).columns)
    for conj in CONJUNTOS_FEATURES:
        if set(conj["requer"]).issubset(colunas):
            return caminho, conj["rotulo"], conj["features"]

    raise ValueError(
        f"O painel '{caminho}' não tem nenhum conjunto de features de clima "
        f"conhecido. Colunas disponíveis: {sorted(colunas)}"
    )


def carregar_painel(path: str, features: list) -> pd.DataFrame:
    df = pd.read_csv(path).rename(columns=RENOMEAR_SIDRA)
    df = derivar_features(df)
    obrigatorias = ["rendimento_kg_ha", "area_colhida_ha"] + features
    df = df.dropna(subset=obrigatorias)
    df = df[df["ano"] >= ANO_INICIO_MODELO].copy()
    df = df.sort_values(["codigo_municipio", "ano"]).reset_index(drop=True)
    return df


# ---------------------------------------------------------------------------
# Estimador WITHIN (efeitos fixos de município) feito na mão
# ---------------------------------------------------------------------------

class ModeloWithin:
    """
    Estimador de efeitos fixos por município (within / demeaning).

    y_it - ybar_i = (X_it - Xbar_i) . beta + erro
    efeito_i      = ybar_i - Xbar_i . beta

    X = [features de clima...] + ano centrado em `ano_ref` (tendência tecnológica).

    log_y=True modela log(rendimento): a resposta ao clima passa a ser
    MULTIPLICATIVA (uma seca tira X% do rendimento, escalando com o potencial do
    município) em vez de tirar sempre os mesmos kg/ha. É a forma não-linear que
    melhor extrapola para as secas extremas -- ver o backtest do README.
    """

    def __init__(self, features_clima, ano_ref, log_y: bool = True):
        self.features_clima = list(features_clima)
        self.ano_ref = ano_ref
        self.log_y = log_y
        self.preditores = self.features_clima + ["ano_c"]
        self.beta = None
        self.efeitos = None
        self.efeito_medio = None
        self.resid_por_municipio = {}
        self.resid_global = None          # resíduos na escala nativa (log se log_y)
        self.r2_within = np.nan

    def _montar_X(self, df: pd.DataFrame) -> pd.DataFrame:
        X = df[self.features_clima].copy()
        X["ano_c"] = np.asarray(df["ano"], dtype=float) - self.ano_ref
        return X[self.preditores]

    def _y(self, df: pd.DataFrame) -> np.ndarray:
        y = df["rendimento_kg_ha"].to_numpy(float)
        return np.log(y) if self.log_y else y

    def ajustar(self, df: pd.DataFrame) -> "ModeloWithin":
        y = self._y(df)
        X = self._montar_X(df).to_numpy(float)
        muni = df["codigo_municipio"].to_numpy()

        y_bar = pd.Series(y).groupby(muni).transform("mean").to_numpy(float)
        X_df = self._montar_X(df)
        X_df["codigo_municipio"] = df["codigo_municipio"].values
        X_bar = X_df.groupby("codigo_municipio").transform("mean").to_numpy(float)

        yd = y - y_bar
        Xd = X - X_bar

        beta, *_ = np.linalg.lstsq(Xd, yd, rcond=None)
        self.beta = pd.Series(beta, index=self.preditores)

        efeito_linha = y_bar - X_bar @ beta
        self.efeitos = pd.Series(efeito_linha, index=muni).groupby(level=0).first()
        self.efeito_medio = float(self.efeitos.mean())

        resid = y - (efeito_linha + X @ beta)
        self.resid_global = resid
        for cod in np.unique(muni):
            self.resid_por_municipio[cod] = resid[muni == cod]

        ss_res = np.sum((yd - Xd @ beta) ** 2)
        ss_tot = np.sum(yd ** 2)
        self.r2_within = 1 - ss_res / ss_tot if ss_tot > 0 else np.nan
        return self

    def prever_media(self, codigos, ano, clima: pd.DataFrame) -> np.ndarray:
        """Predição determinística (sem resíduo), em kg/ha. `clima` deve ter as
        colunas de self.features_clima, uma linha por município de `codigos`."""
        efeitos = np.array([self.efeitos.get(c, self.efeito_medio) for c in codigos])
        X = clima[self.features_clima].to_numpy(float).copy()
        ano_c = np.full((len(codigos), 1), ano - self.ano_ref)
        X = np.hstack([X, ano_c])
        pred = efeitos + X @ self.beta.to_numpy()
        return np.exp(pred) if self.log_y else pred

    def _amostrar_residuo(self, codigos, rng) -> np.ndarray:
        out = np.empty(len(codigos))
        for i, c in enumerate(codigos):
            pool = self.resid_por_municipio.get(c)
            if pool is None or len(pool) < 3:
                pool = self.resid_global
            out[i] = rng.choice(pool)
        return out

    def perturbar(self, media_kg_ha: np.ndarray, codigos, rng) -> np.ndarray:
        """Aplica um resíduo reamostrado por município à predição média
        (multiplicativo se log_y, aditivo caso contrário)."""
        r = self._amostrar_residuo(codigos, rng)
        return media_kg_ha * np.exp(r) if self.log_y else media_kg_ha + r


# ---------------------------------------------------------------------------
# Cenários de clima e área
# ---------------------------------------------------------------------------

def tabela_clima_por_ano(df: pd.DataFrame, anos_janela, features) -> dict:
    sub = df[df["ano"].isin(anos_janela)]
    return {ano: bloco.set_index("codigo_municipio")[features]
            for ano, bloco in sub.groupby("ano")}


def clima_medio_municipio(df: pd.DataFrame, anos_janela, features) -> pd.DataFrame:
    sub = df[df["ano"].isin(anos_janela)]
    return sub.groupby("codigo_municipio")[features].mean()


JANELA_AREA = 8          # anos recentes usados para estimar a tendência de área
AMORTECIMENTO_AREA = 0.6  # fração da inclinação log-linear que é extrapolada
ENCOLHIMENTO_AREA = 4.0   # força da atração da inclinação para a mediana estadual


def projetar_area(df: pd.DataFrame, anos_futuros, fixa: bool = False) -> pd.DataFrame:
    """
    Projeta a área colhida por município para cada ano futuro.

    A razão área_colhida / área_plantada é ~1,00 em toda a série do RS (mesmo em
    anos de seca severa raramente cai de 0,97), então não modelamos abandono --
    basta projetar a área.

    fixa=True  -> premissa simples: média dos últimos 3 anos observados. Tende a
                  subestimar o total estadual, que cresce ~3%/ano.
    fixa=False -> tendência log-linear amortecida, ancorada no último valor
                  observado, com a inclinação encolhida para a mediana estadual
                  (municípios com série curta/ruidosa seguem mais o estado).

    Retorna DataFrame [codigo_municipio, ano, area_pred, area_logsd].
    """
    hist = df.sort_values("ano")[["codigo_municipio", "ano", "area_colhida_ha"]]

    # inclinação log-linear por município na janela recente
    inclinacoes, logsd, ultimo = {}, {}, {}
    for cod, g in hist.groupby("codigo_municipio"):
        h = g.tail(JANELA_AREA)
        h = h[h["area_colhida_ha"] > 0]
        ultimo[cod] = (h["ano"].iloc[-1], h["area_colhida_ha"].iloc[-1]) if len(h) else None
        if len(h) >= 3:
            x = h["ano"].to_numpy(float) - h["ano"].mean()
            y = np.log(h["area_colhida_ha"].to_numpy(float))
            b, a = np.polyfit(x, y, 1)
            inclinacoes[cod] = (b, len(h))
            logsd[cod] = float(np.std(y - (a + b * x)))

    b_estado = float(np.median([b for b, n in inclinacoes.values() if n >= 5])) if inclinacoes else 0.0
    logsd_tipico = float(np.median(list(logsd.values()))) if logsd else 0.05

    linhas = []
    for cod, ult in ultimo.items():
        if ult is None:
            continue
        ano_u, area_u = ult
        media3 = hist[hist["codigo_municipio"] == cod]["area_colhida_ha"].tail(3).mean()

        b_i, n_i = inclinacoes.get(cod, (b_estado, 0))
        w = n_i / (n_i + ENCOLHIMENTO_AREA)
        b_final = AMORTECIMENTO_AREA * (w * b_i + (1 - w) * b_estado)
        sd = max(logsd.get(cod, logsd_tipico), 0.04)

        for ano in anos_futuros:
            h_ahead = ano - ano_u
            if fixa:
                pred = media3
            else:
                pred = area_u * np.exp(b_final * h_ahead)
            linhas.append({
                "codigo_municipio": cod, "ano": ano,
                "area_pred": pred,
                "area_logsd": sd * np.sqrt(max(h_ahead, 1)),  # incerteza cresce com o horizonte
            })

    return pd.DataFrame(linhas)


# ---------------------------------------------------------------------------
# Projeção Monte Carlo
# ---------------------------------------------------------------------------

def projetar(df: pd.DataFrame, modelo: "ModeloWithin", anos_futuros,
             n_sim: int, features, area_fixa: bool = False, com_residuo: bool = True):
    rng = np.random.default_rng(SEED)

    anos_hist = sorted(df["ano"].unique())
    anos_janela = anos_hist[-JANELA_CENARIOS:]
    clima_por_ano = tabela_clima_por_ano(df, anos_janela, features)
    clima_fallback = clima_medio_municipio(df, anos_janela, features)
    anos_sorteaveis = list(clima_por_ano.keys())
    fallback_medio = clima_fallback.mean()

    area_proj = projetar_area(df, anos_futuros, fixa=area_fixa)
    area_por_ano = {ano: g.set_index("codigo_municipio") for ano, g in area_proj.groupby("ano")}

    municipios = sorted(set(modelo.efeitos.index) & set(area_proj["codigo_municipio"]))

    linhas_muni, linhas_estado = [], []

    for ano in anos_futuros:
        ap = area_por_ano[ano].reindex(municipios)
        area_pred = ap["area_pred"].to_numpy(float)
        area_logsd = ap["area_logsd"].to_numpy(float)

        rend_sim = np.empty((n_sim, len(municipios)))
        area_sim = np.empty((n_sim, len(municipios)))
        for s in range(n_sim):
            ano_clima = rng.choice(anos_sorteaveis)
            base = clima_por_ano[ano_clima].reindex(municipios)
            base = base.fillna(clima_fallback.reindex(municipios)).fillna(fallback_medio)

            media = modelo.prever_media(municipios, ano, base)
            if com_residuo:
                media = modelo.perturbar(media, municipios, rng)
            rend_sim[s] = np.clip(media, 0, None)
            area_sim[s] = area_pred * np.exp(rng.normal(0, area_logsd))

        prod_sim = rend_sim * area_sim / 1000.0  # kg/ha * ha / 1000 = t

        for j, cod in enumerate(municipios):
            r, p, a = rend_sim[:, j], prod_sim[:, j], area_sim[:, j]
            linhas_muni.append({
                "codigo_municipio": cod, "ano": ano,
                "area_colhida_ha_p50": np.percentile(a, 50),
                "rend_p10": np.percentile(r, 10), "rend_p50": np.percentile(r, 50),
                "rend_p90": np.percentile(r, 90),
                "prod_t_p10": np.percentile(p, 10), "prod_t_p50": np.percentile(p, 50),
                "prod_t_p90": np.percentile(p, 90),
            })

        prod_estado = prod_sim.sum(axis=1)
        area_estado = area_sim.sum(axis=1)
        rend_estado = prod_estado * 1000.0 / area_estado
        linhas_estado.append({
            "ano": ano,
            "area_colhida_ha_p50": np.percentile(area_estado, 50),
            "rend_ponderado_p10": np.percentile(rend_estado, 10),
            "rend_ponderado_p50": np.percentile(rend_estado, 50),
            "rend_ponderado_p90": np.percentile(rend_estado, 90),
            "prod_t_p10": np.percentile(prod_estado, 10),
            "prod_t_p50": np.percentile(prod_estado, 50),
            "prod_t_p90": np.percentile(prod_estado, 90),
        })

    return pd.DataFrame(linhas_muni), pd.DataFrame(linhas_estado), municipios


# ---------------------------------------------------------------------------
# Backtesting walk-forward
# ---------------------------------------------------------------------------

def _serie_estadual_observada(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("ano")
    prod = g["quantidade_produzida_t"].sum()
    area = g["area_colhida_ha"].sum()
    return pd.DataFrame({"prod_t_obs": prod, "rend_ponderado_obs": prod * 1000.0 / area})


def backtest(df: pd.DataFrame, features, ano_ref: int, primeiro_teste: int,
             log_y: bool = True):
    """
    Para cada ano de teste T: treina em [ANO_INICIO_MODELO, T-1], prevê T com o
    clima OBSERVADO de T. Compara 3 métodos no nível municipal:
      - modelo  : efeito fixo + tendência + clima
      - so_tend : efeito fixo + tendência (sem clima)
      - persist : rendimento do município no ano T-1
    """
    anos_teste = [a for a in sorted(df["ano"].unique()) if a >= primeiro_teste]
    registros, estado_rows = [], []

    for T in anos_teste:
        treino = df[df["ano"] < T]
        teste = df[df["ano"] == T]
        if treino["ano"].nunique() < 4 or teste.empty:
            continue

        m = ModeloWithin(features, ano_ref, log_y=log_y).ajustar(treino)
        m_tend = ModeloWithin([], ano_ref, log_y=log_y).ajustar(treino)

        comuns = teste[teste["codigo_municipio"].isin(m.efeitos.index)].copy()
        cods = comuns["codigo_municipio"].to_numpy()

        pred_modelo = m.prever_media(cods, T, comuns[features].reset_index(drop=True))
        pred_tend = m_tend.prever_media(cods, T, comuns[features].reset_index(drop=True))

        ano_ant = df[df["ano"] == T - 1].set_index("codigo_municipio")["rendimento_kg_ha"]
        pred_persist = np.array([ano_ant.get(c, np.nan) for c in cods])

        obs = comuns["rendimento_kg_ha"].to_numpy()
        area_t = comuns["area_colhida_ha"].to_numpy()

        for nome, pred in [("modelo", pred_modelo), ("so_tend", pred_tend),
                           ("persist", pred_persist)]:
            mask = ~np.isnan(pred)
            err = pred[mask] - obs[mask]
            registros.append({
                "ano_teste": T, "metodo": nome, "n": int(mask.sum()),
                "rmse": float(np.sqrt(np.mean(err ** 2))),
                "mae": float(np.mean(np.abs(err))),
                "vies": float(np.mean(err)),
            })
            prod_pred = np.nansum(pred[mask] * area_t[mask]) / 1000.0
            prod_obs = np.sum(obs[mask] * area_t[mask]) / 1000.0
            estado_rows.append({
                "ano_teste": T, "metodo": nome,
                "prod_t_pred": prod_pred, "prod_t_obs": prod_obs,
                "erro_pct": 100 * (prod_pred - prod_obs) / prod_obs,
            })

    return pd.DataFrame(registros), pd.DataFrame(estado_rows)


def backtest_area(df: pd.DataFrame, primeiro_teste: int) -> pd.DataFrame:
    """
    Walk-forward só da projeção de área: para cada ano T, projeta a área colhida
    com dados até T-1 e compara com a observada. Confronta a tendência
    amortecida com a premissa simples (média dos últimos 3 anos).
    """
    linhas = []
    for T in [a for a in sorted(df["ano"].unique()) if a >= primeiro_teste]:
        treino = df[df["ano"] < T]
        obs = df[df["ano"] == T].set_index("codigo_municipio")["area_colhida_ha"]
        if treino["ano"].nunique() < 4 or obs.empty:
            continue
        for rotulo, fixa in [("tendencia", False), ("media_3anos", True)]:
            pr = projetar_area(treino, [T], fixa=fixa).set_index("codigo_municipio")["area_pred"]
            comum = obs.index.intersection(pr.index)
            e = (pr.loc[comum] - obs.loc[comum]) / obs.loc[comum]
            linhas.append({
                "ano_teste": T, "metodo": rotulo,
                "mape_%": float(e.abs().mean() * 100),
                "erro_estadual_%": float(
                    100 * (pr.loc[comum].sum() - obs.loc[comum].sum()) / obs.loc[comum].sum()
                ),
            })
    return pd.DataFrame(linhas)


# ---------------------------------------------------------------------------
# Gráficos
# ---------------------------------------------------------------------------

def grafico_projecao_estadual(df, estado, dir_saida):
    hist = _serie_estadual_observada(df)
    area_hist = df.groupby("ano")["area_colhida_ha"].sum() / 1e6
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(17, 5))

    ax1.plot(hist.index, hist["rend_ponderado_obs"], marker="o", color="#2c7a3f", label="Observado")
    ax1.plot(estado["ano"], estado["rend_ponderado_p50"], marker="s", color="#b5651d", label="Projeção (mediana)")
    ax1.fill_between(estado["ano"], estado["rend_ponderado_p10"], estado["rend_ponderado_p90"],
                     alpha=0.25, color="#b5651d", label="P10-P90")
    ax1.set_title("Rendimento estadual ponderado por área (kg/ha)")
    ax1.set_xlabel("Ano"); ax1.set_ylabel("kg/ha"); ax1.grid(alpha=0.3); ax1.legend()

    ax2.plot(area_hist.index, area_hist.values, marker="o", color="#2c7a3f", label="Observado")
    ax2.plot(estado["ano"], estado["area_colhida_ha_p50"] / 1e6, marker="s", color="#b5651d",
             label="Projeção (tendência)")
    ax2.set_title("Área colhida estadual (milhões de ha)")
    ax2.set_xlabel("Ano"); ax2.set_ylabel("milhões de ha"); ax2.grid(alpha=0.3); ax2.legend()

    ax3.plot(hist.index, hist["prod_t_obs"] / 1e6, marker="o", color="#2c7a3f", label="Observado")
    ax3.plot(estado["ano"], estado["prod_t_p50"] / 1e6, marker="s", color="#b5651d", label="Projeção (mediana)")
    ax3.fill_between(estado["ano"], estado["prod_t_p10"] / 1e6, estado["prod_t_p90"] / 1e6,
                     alpha=0.25, color="#b5651d", label="P10-P90")
    ax3.set_title("Produção estadual de soja (milhões de t)")
    ax3.set_xlabel("Ano"); ax3.set_ylabel("milhões de t"); ax3.grid(alpha=0.3); ax3.legend()

    fig.tight_layout()
    fig.savefig(dir_saida / "01_projecao_estadual.png", dpi=150)
    plt.close(fig)


def grafico_backtest(estado_bt, dir_saida):
    if estado_bt.empty:
        return
    fig, ax = plt.subplots(figsize=(9, 5))
    obs = estado_bt[estado_bt["metodo"] == "modelo"].drop_duplicates("ano_teste")
    ax.plot(obs["ano_teste"], obs["prod_t_obs"] / 1e6, marker="o", color="black",
            linewidth=2, label="Observado")
    cores = {"modelo": "#2c7a3f", "persist": "#8a6d3b", "so_tend": "#4a7c9e"}
    for metodo, bloco in estado_bt.groupby("metodo"):
        ax.plot(bloco["ano_teste"], bloco["prod_t_pred"] / 1e6, marker="s",
                alpha=0.8, color=cores.get(metodo), label=f"Previsto ({metodo})")
    ax.set_title("Backtesting walk-forward -- produção estadual")
    ax.set_xlabel("Ano de teste"); ax.set_ylabel("milhões de t")
    ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout()
    fig.savefig(dir_saida / "02_backtest_estadual.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Projeção futura da safra de soja no RS")
    parser.add_argument("--anos", type=int, nargs="+", default=None,
                        help="Anos a projetar (padrão: os 3 anos após o último observado)")
    parser.add_argument("--n-sim", type=int, default=1000, help="Número de simulações Monte Carlo")
    parser.add_argument("--sem-backtest", action="store_true", help="Pula o backtesting")
    parser.add_argument("--painel", default=None,
                        help="Painel a usar (padrão: features intra-safra se existir, senão o anual)")
    parser.add_argument("--area-fixa", action="store_true",
                        help="Usa área = média dos últimos 3 anos, em vez da tendência amortecida")
    parser.add_argument("--nivel", action="store_true",
                        help="Modela o rendimento em kg/ha (resposta aditiva) em vez de "
                             "log-rendimento (resposta multiplicativa, padrão)")
    args = parser.parse_args()
    log_y = not args.nivel

    DIR_SAIDA.mkdir(exist_ok=True)

    caminho, rotulo_feat, features = escolher_painel_e_features(args.painel)
    df = carregar_painel(caminho, features)

    ano_max = int(df["ano"].max())
    ano_ref = int(df["ano"].median())
    anos_futuros = args.anos or [ano_max + 1, ano_max + 2, ano_max + 3]

    print("=" * 70)
    print("PROJEÇÃO FUTURA DA SAFRA DE SOJA -- RS")
    print("=" * 70)
    print(f"Painel:            {caminho}")
    print(f"Preditores clima:  {rotulo_feat}")
    print(f"                   {features}")
    print(f"Cobertura:         {df['ano'].min()}-{ano_max}  |  "
          f"{df['codigo_municipio'].nunique()} municípios  |  {len(df)} obs")
    print(f"Ano de referência: {ano_ref} (centro da tendência)")
    print(f"Anos a projetar:   {anos_futuros}")
    print(f"Simulações:        {args.n_sim}")
    print(f"Área futura:       {'média dos últimos 3 anos' if args.area_fixa else 'tendência log-linear amortecida'}")
    print(f"Alvo do modelo:    {'log-rendimento (resposta multiplicativa)' if log_y else 'rendimento kg/ha (resposta aditiva)'}")

    # ---- 1. estima o modelo ----
    modelo = ModeloWithin(features, ano_ref, log_y=log_y).ajustar(df)
    print("\n" + "-" * 70)
    print("COEFICIENTES (estimador within / efeitos fixos de município)")
    if log_y:
        print("alvo = log(rendimento): cada coef. é uma variação relativa aproximada")
        print("(ex.: -0,004 => ~ -0,4% no rendimento por unidade da variável)")
    print("-" * 70)
    for k, v in modelo.beta.items():
        print(f"  {k:26s} {v:12.5f}")
    print(f"\n  R² within: {modelo.r2_within:.3f}   "
          f"(fração da variação {'do log-rendimento' if log_y else 'do rendimento'} "
          f"DENTRO de cada município)")
    if log_y:
        print(f"  Desvio-padrão dos resíduos: {modelo.resid_global.std():.3f} em log "
              f"(~ ±{100 * modelo.resid_global.std():.0f}% no rendimento)")
    else:
        print(f"  Desvio-padrão dos resíduos: {modelo.resid_global.std():.1f} kg/ha")

    # ---- 2. projeção Monte Carlo ----
    proj_muni, proj_estado, municipios = projetar(
        df, modelo, anos_futuros, n_sim=args.n_sim, features=features,
        area_fixa=args.area_fixa,
    )
    proj_muni.to_csv(DIR_SAIDA / "projecao_municipio.csv", index=False)
    proj_estado.to_csv(DIR_SAIDA / "projecao_estadual.csv", index=False)

    print("\n" + "-" * 70)
    print(f"PROJEÇÃO ESTADUAL ({len(municipios)} municípios cobertos)")
    print("-" * 70)
    with pd.option_context("display.float_format", lambda x: f"{x:,.0f}"):
        print(proj_estado.to_string(index=False))
    print(f"\nCSVs salvos em: {DIR_SAIDA}/projecao_municipio.csv e projecao_estadual.csv")

    grafico_projecao_estadual(df, proj_estado, DIR_SAIDA)
    print(f"Gráfico salvo: {DIR_SAIDA / '01_projecao_estadual.png'}")

    # ---- 3. backtesting ----
    if not args.sem_backtest:
        primeiro_teste = max(ANO_INICIO_MODELO + 5, ano_max - 7)
        bt_muni, bt_estado = backtest(df, features, ano_ref, primeiro_teste, log_y=log_y)

        print("\n" + "-" * 70)
        print("BACKTESTING WALK-FORWARD -- erro no rendimento municipal (kg/ha)")
        print("-" * 70)
        resumo = (bt_muni.groupby("metodo")[["rmse", "mae", "vies"]]
                  .mean().round(1).reindex(["modelo", "so_tend", "persist"]))
        print(resumo.to_string())

        # o outro alvo, para o usuário ver o efeito da escala do modelo
        bt_alt, _ = backtest(df, features, ano_ref, primeiro_teste, log_y=not log_y)
        alt = bt_alt[bt_alt["metodo"] == "modelo"][["rmse", "mae", "vies"]].mean().round(1)
        rotulo_alt = "aditivo (kg/ha)" if log_y else "multiplicativo (log)"
        print(f"\n  Para comparar, 'modelo' no alvo {rotulo_alt}: "
              f"RMSE={alt['rmse']:.0f}  MAE={alt['mae']:.0f}  viés={alt['vies']:+.0f}")
        print("\n  Leitura: 'modelo' só agrega valor se tiver RMSE menor que "
              "'so_tend' e 'persist'.")

        print("\n  Erro percentual na produção estadual, por ano:")
        piv = (bt_estado.pivot_table(index="ano_teste", columns="metodo", values="erro_pct")
               .reindex(columns=["modelo", "so_tend", "persist"]).round(1))
        print(piv.to_string())

        bt_muni.to_csv(DIR_SAIDA / "backtest_municipal.csv", index=False)
        bt_estado.to_csv(DIR_SAIDA / "backtest_estadual.csv", index=False)
        grafico_backtest(bt_estado, DIR_SAIDA)

        bt_area = backtest_area(df, primeiro_teste)
        if not bt_area.empty:
            print("\n" + "-" * 70)
            print("BACKTESTING DA PROJEÇÃO DE ÁREA COLHIDA")
            print("-" * 70)
            resumo_area = bt_area.groupby("metodo")[["mape_%", "erro_estadual_%"]].mean().round(2)
            print(resumo_area.to_string())
            print("\n  'erro_estadual_%' negativo e persistente = a premissa subestima a área,"
                  "\n  que cresce ~3%/ano; a tendência amortecida corrige esse viés.")
            bt_area.to_csv(DIR_SAIDA / "backtest_area.csv", index=False)

        print(f"\n  CSVs e gráfico de backtest salvos em: {DIR_SAIDA}/")

    print("\n" + "=" * 70)
    print(f"Projeção concluída. Saídas em: {DIR_SAIDA.resolve()}")
    print("=" * 70)


if __name__ == "__main__":
    main()
