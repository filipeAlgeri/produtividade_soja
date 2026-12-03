"""
Projeção Futura da Safra no RS (soja, milho ou trigo)
====================================================

Projeta rendimento (kg/ha) e produção (t) da cultura escolhida (--cultura), por
município e para o estado, para os próximos anos. As janelas fenológicas, os
conjuntos de preditores e o ano inicial de modelagem vêm de culturas.py.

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
`conjuntos_features` da cultura em culturas.py -- do mais rico (déficit hídrico
não-linear + contagens de dias, exige o painel diário) ao clima anual agregado.

Área colhida futura: tendência log-linear amortecida por município (a razão
área colhida / plantada é ~1 em todo o RS, então não se modela abandono).
`--area-fixa` volta à premissa simples de média dos últimos 3 anos.

Depende de: pandas, numpy, matplotlib
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from culturas import RENOMEAR_SIDRA, adicionar_argumento_cultura, get_cultura
from caminhos import DIR_PROJECAO

DIR_SAIDA = DIR_PROJECAO   # sobrescrito em main() com a subpasta da cultura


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

# Janela de anos históricos usada para sortear cenários de clima e resíduos.
JANELA_CENARIOS = 15

SEED = 42

# Correlação entre municípios do erro de projeção de área (0 = independente,
# 1 = um choque único para o estado). Escolhida no backtest probabilístico
# (backtest_probabilistico.csv): com 0 a faixa de PRODUÇÃO estadual ficava
# estreita demais (cobertura P10–P90 de 25–67 %); 0,75 teve o menor CRPS de
# produção nas três culturas (0,5 ficou próximo).
RHO_AREA = 0.75

# Um ano só entra no modelo (treino, backtests e clima sorteado) se os
# municípios com todas as variáveis de clima somarem pelo menos esta fração da
# produção do estado. Abaixo disso, o "estado" do ano seria meia dúzia de
# municípios: o trigo 2025 (falhas do INMET em set-dez/2025) ficou com 1
# município, e o backtest daquele ano media o erro só nele. O corte é baixo de
# propósito: com o filtro de dias completos, anos como 2021 e 2022 (seca) ficam
# com 40-50% da produção -- centenas de municípios, amostra válida para o
# modelo de efeitos fixos; 50% tirava a seca de 2022 do milho.
FRACAO_MIN_PRODUCAO_ANO = 0.25

# Tendência com "joelho": os últimos K anos do treino ganham uma inclinação
# própria (termo max(0, ano - nó)), e a projeção segue a inclinação recente.
# None = tendência linear única (comportamento original). Ver culturas.py
# (k_tendencia_recente) para o valor por cultura.
K_TENDENCIA_RECENTE = None

# Ao EXTRAPOLAR além do último ano de treino (só com o joelho ligado): se a
# inclinação recente for negativa, a tendência congela no último ano em vez de
# continuar caindo. O joelho corrige o nível recente, mas a inclinação dos
# últimos K anos é ruidosa e, em 2018-2024, sai negativa (agrupamento de secas,
# não regressão tecnológica): extrapolada 3 anos daria -15 % no milho.
CONGELAR_INCLINACAO_NEGATIVA = True

# "Quebra" = rendimento mais de 20 % abaixo da mediana projetada.
QUEBRA = 0.20


# ---------------------------------------------------------------------------
# Carga e escolha do conjunto de preditores
# ---------------------------------------------------------------------------

def escolher_painel_e_features(cultura, painel_arg: str | None):
    """Decide qual arquivo e qual conjunto de features usar."""
    if painel_arg:
        caminho = painel_arg
    elif Path(cultura.path_painel_features).exists():
        caminho = cultura.path_painel_features
    else:
        caminho = cultura.path_painel_anual

    colunas = set(pd.read_csv(caminho, nrows=1).rename(columns=RENOMEAR_SIDRA).columns)
    for conj in cultura.conjuntos_features:
        if set(conj["requer"]).issubset(colunas):
            return caminho, conj["rotulo"], conj["features"]

    raise ValueError(
        f"O painel '{caminho}' não tem nenhum conjunto de features de clima "
        f"conhecido. Colunas disponíveis: {sorted(colunas)}"
    )


def _painel_com_dado_oficial(path: str, ano_inicio: int) -> pd.DataFrame:
    bruto = pd.read_csv(path).rename(columns=RENOMEAR_SIDRA)
    bruto = bruto[bruto["ano"] >= ano_inicio]
    return bruto.dropna(subset=["rendimento_kg_ha", "area_colhida_ha"]).copy()


def carregar_area_oficial(path: str, ano_inicio: int) -> pd.DataFrame:
    """Área colhida de todas as linhas com dado oficial, sem exigir clima -- a
    projeção de área não usa clima e deve partir da última área conhecida."""
    return _painel_com_dado_oficial(path, ano_inicio)[["codigo_municipio", "ano", "area_colhida_ha"]]


def carregar_painel(path: str, features: list, ano_inicio: int) -> pd.DataFrame:
    """Painel do modelo: linhas com rendimento, área e todas as `features`, a
    partir de `ano_inicio`, sem os anos de cobertura insuficiente (ver
    FRACAO_MIN_PRODUCAO_ANO).

    df.attrs guarda o que o filtro de clima esconde e a projeção precisa:
      "ultimo_ano_dado": último ano com produção oficial (com ou sem clima);
      "anos_descartados": {ano: fração da produção coberta}."""
    com_dado = _painel_com_dado_oficial(path, ano_inicio)
    df = derivar_features(com_dado).dropna(subset=features).copy()

    cobertura = (df.groupby("ano")["quantidade_produzida_t"].sum()
                 / com_dado.groupby("ano")["quantidade_produzida_t"].sum()).fillna(0.0)
    descartados = cobertura[cobertura < FRACAO_MIN_PRODUCAO_ANO]
    if len(descartados):
        print("Anos fora do modelo (municípios com clima completo < "
              f"{FRACAO_MIN_PRODUCAO_ANO:.0%} da produção): "
              + ", ".join(f"{a} ({c:.0%})" for a, c in descartados.items()))
    df = df[~df["ano"].isin(descartados.index)]
    df = df.sort_values(["codigo_municipio", "ano"]).reset_index(drop=True)
    df.attrs["ultimo_ano_dado"] = int(com_dado["ano"].max())
    df.attrs["anos_descartados"] = {int(a): float(c) for a, c in descartados.items()}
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

    def __init__(self, features_clima, ano_ref, log_y: bool = True, k_tendencia_recente=-1):
        self.features_clima = list(features_clima)
        self.ano_ref = ano_ref
        self.log_y = log_y
        # -1 = usa o padrão do módulo (permite ao backtest trocar o padrão)
        self.k_tendencia = K_TENDENCIA_RECENTE if k_tendencia_recente == -1 else k_tendencia_recente
        self.no_tendencia = None          # ano do "joelho" (definido no ajuste)
        self.ano_max_treino = None
        self.preditores = self.features_clima + ["ano_c"] + (["ano_pos_no"] if self.k_tendencia else [])
        self.beta = None
        self.efeitos = None
        self.efeito_medio = None
        self.resid_por_municipio = {}
        self.resid_global = None          # resíduos na escala nativa (log se log_y)
        self.resid_por_ano = {}           # ano -> Series(resíduo, index=município)
        self.r2_within = np.nan

    def _montar_X(self, df: pd.DataFrame) -> pd.DataFrame:
        X = df[self.features_clima].copy()
        X["ano_c"] = np.asarray(df["ano"], dtype=float) - self.ano_ref
        if self.k_tendencia:
            X["ano_pos_no"] = np.clip(np.asarray(df["ano"], dtype=float) - self.no_tendencia, 0, None)
        return X[self.preditores]

    def _y(self, df: pd.DataFrame) -> np.ndarray:
        y = df["rendimento_kg_ha"].to_numpy(float)
        return np.log(y) if self.log_y else y

    def ajustar(self, df: pd.DataFrame) -> "ModeloWithin":
        self.ano_max_treino = int(df["ano"].max())
        if self.k_tendencia and self.no_tendencia is None:
            self.no_tendencia = self.ano_max_treino - int(self.k_tendencia)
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
        # resíduo de cada município em cada ano -- para sortear o choque de um
        # ano inteiro de uma vez (ver perturbar(modo="ano"))
        anos = df["ano"].to_numpy()
        self.resid_por_ano = {
            int(a): pd.Series(resid[anos == a], index=muni[anos == a])
            for a in np.unique(anos)
        }

        ss_res = np.sum((yd - Xd @ beta) ** 2)
        ss_tot = np.sum(yd ** 2)
        self.r2_within = 1 - ss_res / ss_tot if ss_tot > 0 else np.nan
        return self

    def calcular_residuos_fora_amostra(self, df: pd.DataFrame) -> "ModeloWithin":
        """Troca os resíduos POR ANO pelos resíduos fora da amostra
        (leave-one-year-out): para cada ano a, reajusta o modelo sem a e
        prevê a. O resíduo dentro da amostra é otimista -- o ajuste já "viu"
        aquele ano, e numa seca isso encolhe o erro --, e não carrega a
        incerteza dos próprios coeficientes. O erro fora da amostra é a
        medida honesta de quanto o modelo erra num ano que não conhece, e é
        isso que a faixa P10–P90 precisa refletir. Afeta só perturbar(modo="ano")."""
        anos = df["ano"].to_numpy()
        oos = {}
        for a in np.unique(anos):
            treino = df[anos != a]
            teste = df[anos == a]
            if treino["ano"].nunique() < 3 or treino["codigo_municipio"].nunique() < 10:
                continue
            m = ModeloWithin(self.features_clima, self.ano_ref, log_y=self.log_y,
                             k_tendencia_recente=self.k_tendencia)
            m.no_tendencia = self.no_tendencia
            m.ajustar(treino)
            cods = teste["codigo_municipio"].to_numpy()
            pred = m.prever_media(cods, int(a), teste[self.features_clima].reset_index(drop=True))
            pred = np.log(np.clip(pred, 1e-9, None)) if self.log_y else pred
            oos[int(a)] = pd.Series(self._y(teste) - pred, index=cods)
        if oos:
            self.resid_por_ano = oos
        return self

    def prever_media(self, codigos, ano, clima: pd.DataFrame) -> np.ndarray:
        """Predição determinística (sem resíduo), em kg/ha. `clima` deve ter as
        colunas de self.features_clima, uma linha por município de `codigos`."""
        efeitos = np.array([self.efeitos.get(c, self.efeito_medio) for c in codigos])
        X = clima[self.features_clima].to_numpy(float).copy()
        ano_eff = ano
        if (self.k_tendencia and CONGELAR_INCLINACAO_NEGATIVA
                and self.ano_max_treino is not None and ano > self.ano_max_treino
                and self.beta["ano_c"] + self.beta["ano_pos_no"] < 0):
            ano_eff = self.ano_max_treino  # tendência congelada no último ano de treino
        cols = [np.full((len(codigos), 1), ano_eff - self.ano_ref)]
        if self.k_tendencia:
            cols.append(np.full((len(codigos), 1), max(0, ano_eff - self.no_tendencia)))
        X = np.hstack([X] + cols)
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

    def _amostrar_residuo_ano(self, codigos, rng) -> np.ndarray:
        """Sorteia UM ano histórico e usa o resíduo que cada município teve
        nesse ano. Preserva a correlação espacial do choque não-climático
        (praga, excesso de chuva na colheita, erro de medida do próprio
        SIDRA num ano) -- sorteado município a município, esse choque se
        cancela na soma estadual e a faixa do estado sai estreita demais.
        Município sem observação no ano sorteado cai no sorteio individual."""
        ano = rng.choice(list(self.resid_por_ano))
        r = self.resid_por_ano[ano].reindex(codigos).to_numpy(float, copy=True)
        faltando = np.isnan(r)
        if faltando.any():
            r[faltando] = self._amostrar_residuo(np.asarray(codigos)[faltando], rng)
        return r

    def perturbar(self, media_kg_ha: np.ndarray, codigos, rng, modo: str = "ano") -> np.ndarray:
        """Aplica um resíduo reamostrado à predição média (multiplicativo se
        log_y, aditivo caso contrário). modo="ano": o vetor de resíduos de um
        mesmo ano histórico para todos os municípios (padrão); modo="municipio":
        sorteio independente por município (comportamento antigo)."""
        if modo == "ano":
            r = self._amostrar_residuo_ano(codigos, rng)
        else:
            r = self._amostrar_residuo(codigos, rng)
        return media_kg_ha * np.exp(r) if self.log_y else media_kg_ha + r


# ---------------------------------------------------------------------------
# Cenários de clima e área
# ---------------------------------------------------------------------------

def arquivar_projecao_anterior(dir_saida: Path, primeiro_ano_novo: int) -> Path | None:
    """Antes de um retreino sobrescrever a projeção, guarda a anterior em
    vintages/treino_<último ano de treino>/ -- é ela que permite conferir, quando
    a safra sair, o que o modelo previu SEM ter visto o resultado. Não arquiva
    se a projeção existente é do mesmo treino (rodar de novo não é retreino)."""
    atual = Path(dir_saida) / "projecao_estadual.csv"
    if not atual.exists():
        return None
    treino_antigo = int(pd.read_csv(atual)["ano"].min()) - 1
    if treino_antigo >= primeiro_ano_novo - 1:
        return None
    destino = Path(dir_saida) / "vintages" / f"treino_{treino_antigo}"
    destino.mkdir(parents=True, exist_ok=True)
    for nome in ("projecao_estadual.csv", "projecao_municipio.csv", "treino.json"):
        if (Path(dir_saida) / nome).exists() and not (destino / nome).exists():
            (destino / nome).write_bytes((Path(dir_saida) / nome).read_bytes())
    return destino


def escrever_info_treino(dir_saida: Path, df: pd.DataFrame) -> dict:
    """Grava treino.json ao lado da projeção. O nome das pastas de vintages/ (e
    o "primeiro ano projetado - 1") é o HORIZONTE da projeção -- o último ano
    com dado oficial --, que pode estar à frente do último ano que o modelo de
    rendimento viu: um ano sem clima completo sai do treino (ver
    FRACAO_MIN_PRODUCAO_ANO; o trigo 2025). O site lê ultimo_ano_treino daqui."""
    info = {
        "ultimo_ano_treino": int(df["ano"].max()),
        "ultimo_ano_dado": int(df.attrs.get("ultimo_ano_dado", df["ano"].max())),
        "anos_fora_do_modelo": {str(a): round(c, 4) for a, c in df.attrs.get("anos_descartados", {}).items()},
    }
    (Path(dir_saida) / "treino.json").write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n")
    return info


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
# Modelo de área com resposta de oferta ao preço (Nerlove)
# ---------------------------------------------------------------------------
#
# Ajuste parcial nerloviano com expectativa ingênua de preço (preço esperado =
# preço real do ano anterior) e efeitos fixos de município:
#
#   log A_it = mu_i + b_p * log P_{t-1} + b_a * log A_{i,t-1} + b_t * (t - t_ref)
#
#   elasticidade de curto prazo = b_p
#   elasticidade de longo prazo  = b_p / (1 - b_a)
#   velocidade de ajuste         = 1 - b_a
#
# Estimado pelo estimador WITHIN (demeaning por município). Com painel curto
# (T ~ 15) e defasada da dependente há viés de Nickell (~ -1/T em b_a); para um
# teste exploratório é aceitável -- o que decide é o backtest walk-forward.

class ModeloAreaNerlov:
    def __init__(self, ano_ref: int):
        self.ano_ref = ano_ref
        self.b = None            # [b_p, b_a, b_t]
        self.efeitos = None      # mu_i por município
        self.efeito_medio = None
        self.resid_sd = 0.10
        self.elast_curto = np.nan
        self.elast_longo = np.nan
        self.velocidade = np.nan

    @staticmethod
    def _painel(df: pd.DataFrame, precos: pd.Series) -> pd.DataFrame:
        h = df[df["area_colhida_ha"] > 0][["codigo_municipio", "ano", "area_colhida_ha"]].copy()
        h = h.sort_values(["codigo_municipio", "ano"])
        h["log_area"] = np.log(h["area_colhida_ha"].to_numpy(float))
        h["log_area_lag"] = h.groupby("codigo_municipio")["log_area"].shift(1)
        h["ano_lag"] = h.groupby("codigo_municipio")["ano"].shift(1)
        h = h[h["ano"] - h["ano_lag"] == 1]                     # só anos consecutivos
        h["preco_lag"] = h["ano_lag"].map(precos)               # preço realizado em t-1
        h = h.dropna(subset=["log_area_lag", "preco_lag"])
        h["log_preco_lag"] = np.log(h["preco_lag"].to_numpy(float))
        return h

    def ajustar(self, df: pd.DataFrame, precos: pd.Series) -> "ModeloAreaNerlov":
        h = self._painel(df, precos)
        if len(h) < 50 or h["codigo_municipio"].nunique() < 10:
            raise ValueError("painel insuficiente para o modelo de área Nerlov")

        cols = ["log_preco_lag", "log_area_lag"]
        X = h[cols].to_numpy(float)
        X = np.hstack([X, (h["ano"].to_numpy(float) - self.ano_ref)[:, None]])
        y = h["log_area"].to_numpy(float)
        muni = h["codigo_municipio"].to_numpy()

        y_bar = pd.Series(y).groupby(muni).transform("mean").to_numpy(float)
        X_bar = pd.DataFrame(X).groupby(muni).transform("mean").to_numpy(float)
        b, *_ = np.linalg.lstsq(X - X_bar, y - y_bar, rcond=None)
        self.b = b

        efeito_linha = y_bar - X_bar @ b
        self.efeitos = pd.Series(efeito_linha, index=muni).groupby(level=0).first()
        self.efeito_medio = float(self.efeitos.mean())
        self.resid_sd = float(np.std(y - (efeito_linha + X @ b))) or 0.10

        self.elast_curto = float(b[0])
        self.elast_longo = float(b[0] / (1 - b[1])) if b[1] < 1 else np.nan
        self.velocidade = float(1 - b[1])
        return self

    def projetar(self, df: pd.DataFrame, anos_futuros, precos: pd.Series) -> pd.DataFrame:
        """Projeta recursivamente a partir do último ano observado de cada
        município. Preço futuro desconhecido = último preço real observado."""
        b_p, b_a, b_t = self.b
        preco_flat = float(precos.iloc[-1])
        ult = (df[df["area_colhida_ha"] > 0].sort_values("ano")
               .groupby("codigo_municipio").tail(1).set_index("codigo_municipio"))

        linhas = []
        for cod, mu in self.efeitos.items():
            if cod not in ult.index:
                continue
            ano0 = int(ult.loc[cod, "ano"])
            log_a = float(np.log(ult.loc[cod, "area_colhida_ha"]))
            for ano in range(ano0 + 1, max(anos_futuros) + 1):
                p = precos.get(ano - 1, preco_flat)
                log_a = mu + b_p * np.log(p) + b_a * log_a + b_t * (ano - self.ano_ref)
                if ano in anos_futuros:
                    linhas.append({
                        "codigo_municipio": cod, "ano": ano,
                        "area_pred": float(np.exp(log_a)),
                        "area_logsd": self.resid_sd * np.sqrt(max(ano - ano0, 1)),
                    })
        return pd.DataFrame(linhas)


def projetar_area_nerlov(df, anos_futuros, precos: pd.Series, ano_ref: int) -> pd.DataFrame:
    return ModeloAreaNerlov(ano_ref).ajustar(df, precos).projetar(df, anos_futuros, precos)


# ---------------------------------------------------------------------------
# Projeção Monte Carlo
# ---------------------------------------------------------------------------

def projetar(df: pd.DataFrame, modelo: "ModeloWithin", anos_futuros,
             n_sim: int, features, area_proj: pd.DataFrame, com_residuo: bool = True,
             modo_residuo: str = "ano", rho_area: float = RHO_AREA,
             amostras: dict | None = None):
    """Monte Carlo da safra. `modo_residuo`: ver ModeloWithin.perturbar.
    `rho_area`: correlação entre municípios do erro de área (0 = independente;
    o erro real de projeção de área é em boa parte estadual -- ver
    backtest_area). Se `amostras` for um dict, recebe, por ano, as matrizes
    simuladas {"municipios", "rend", "area"} (n_sim x municípios)."""
    rng = np.random.default_rng(SEED)

    anos_hist = sorted(df["ano"].unique())
    anos_janela = anos_hist[-JANELA_CENARIOS:]
    clima_por_ano = tabela_clima_por_ano(df, anos_janela, features)
    clima_fallback = clima_medio_municipio(df, anos_janela, features)
    anos_sorteaveis = list(clima_por_ano.keys())
    fallback_medio = clima_fallback.mean()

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
                media = modelo.perturbar(media, municipios, rng, modo=modo_residuo)
            rend_sim[s] = np.clip(media, 0, None)
            # choque de área = parte comum ao estado + parte própria do município
            z = (np.sqrt(rho_area) * rng.normal()
                 + np.sqrt(1 - rho_area) * rng.normal(size=len(municipios)))
            area_sim[s] = area_pred * np.exp(area_logsd * z)

        if amostras is not None:
            amostras[ano] = {"municipios": municipios, "rend": rend_sim.copy(),
                             "area": area_sim.copy()}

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
                "prob_quebra_20": float(np.mean(r < (1 - QUEBRA) * np.percentile(r, 50))),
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
            # chance de o rendimento ficar mais de 20 % abaixo do cenário mais
            # provável -- a distribuição é assimétrica (cauda longa de seca),
            # e o P10 sozinho não comunica isso a quem não é estatístico
            "prob_quebra_20": float(np.mean(
                rend_estado < (1 - QUEBRA) * np.percentile(rend_estado, 50))),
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
    Para cada ano de teste T: treina em [ano_inicio_modelo, T-1], prevê T com o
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


def _crps_amostral(amostras: np.ndarray, obs: float) -> float:
    """CRPS a partir de amostras (forma de energia): E|X - y| - 0,5 E|X - X'|.
    Mesma unidade da variável; menor é melhor. Recompensa ao mesmo tempo
    acertar o centro e ter a largura certa (uma faixa larga demais também
    perde)."""
    x = np.sort(np.asarray(amostras, float))
    n = len(x)
    termo1 = np.mean(np.abs(x - obs))
    # E|X - X'| para amostras ordenadas: 2/n² * sum((2i - n - 1) x_i)
    i = np.arange(1, n + 1)
    termo2 = 2.0 * np.sum((2 * i - n - 1) * x) / (n * n)
    return float(termo1 - 0.5 * termo2)


def backtest_probabilistico(df: pd.DataFrame, features, ano_ref: int, primeiro_teste: int,
                            log_y: bool = True, n_sim: int = 500,
                            modo_residuo: str = "ano", rho_area: float = RHO_AREA,
                            fora_amostra: bool = True) -> pd.DataFrame:
    """
    Avalia a DISTRIBUIÇÃO prevista, não só o ponto -- é o que sustenta (ou não)
    a frase "8 de cada 10 safras caem dentro da faixa P10–P90".

    Para cada ano T: treina em [início, T-1], projeta a área de T com dados até
    T-1 e roda o Monte Carlo completo para T com clima SORTEADO do histórico
    (o clima de T é desconhecido, exatamente como numa previsão de verdade).
    Compara com o observado no estado (rendimento ponderado e produção), nos
    municípios presentes nas duas pontas.

    Saída por ano: P10/P50/P90, observado, se caiu na faixa, PIT (posição do
    observado na distribuição prevista: em média ~0,5 e espalhado por 0–1 se
    calibrado) e CRPS.
    """
    linhas = []
    for T in [a for a in sorted(df["ano"].unique()) if a >= primeiro_teste]:
        treino = df[df["ano"] < T]
        teste = df[df["ano"] == T].set_index("codigo_municipio")
        if treino["ano"].nunique() < 4 or teste.empty:
            continue
        modelo = ModeloWithin(features, ano_ref, log_y=log_y).ajustar(treino)
        if fora_amostra:
            modelo.calcular_residuos_fora_amostra(treino)
        area_proj = projetar_area(treino, [T])
        amostras = {}
        projetar(treino, modelo, [T], n_sim=n_sim, features=features, area_proj=area_proj,
                 modo_residuo=modo_residuo, rho_area=rho_area, amostras=amostras)
        a = amostras[T]
        cods = np.asarray(a["municipios"])
        dentro = np.isin(cods, teste.index)
        cods = cods[dentro]
        rend, area = a["rend"][:, dentro], a["area"][:, dentro]
        prod_sim = (rend * area).sum(axis=1) / 1000.0
        rend_sim = prod_sim * 1000.0 / area.sum(axis=1)

        obs_area = teste.loc[cods, "area_colhida_ha"].to_numpy(float)
        obs_rend_m = teste.loc[cods, "rendimento_kg_ha"].to_numpy(float)
        # cobertura da faixa no nível MUNICIPAL (a que o site mostra por município)
        m10, m90 = np.percentile(rend, [10, 90], axis=0)
        cobertura_muni = float(np.mean((obs_rend_m >= m10) & (obs_rend_m <= m90)))
        prod_obs = float(np.sum(obs_area * obs_rend_m) / 1000.0)
        rend_obs = prod_obs * 1000.0 / float(obs_area.sum())

        for var, sim, obs in [("rendimento", rend_sim, rend_obs), ("producao", prod_sim, prod_obs)]:
            p10, p50, p90 = np.percentile(sim, [10, 50, 90])
            linhas.append({
                "ano_teste": T, "variavel": var, "n_municipios": len(cods),
                "p10": p10, "p50": p50, "p90": p90, "obs": obs,
                "dentro_p10_p90": bool(p10 <= obs <= p90),
                "pit": float(np.mean(sim <= obs)),
                "crps": _crps_amostral(sim, obs),
                "crps_rel_%": 100 * _crps_amostral(sim, obs) / obs,
                "largura_rel_%": 100 * (p90 - p10) / p50,
                "cobertura_municipal": cobertura_muni if var == "rendimento" else np.nan,
            })
    return pd.DataFrame(linhas)


def backtest_area(df: pd.DataFrame, primeiro_teste: int, ano_ref: int,
                  precos: pd.Series | None = None) -> pd.DataFrame:
    """
    Walk-forward só da projeção de área: para cada ano T, projeta a área colhida
    com dados até T-1 e compara com a observada. Confronta a tendência
    amortecida, a premissa simples (média dos últimos 3 anos) e -- se `precos`
    for dado -- o modelo Nerlov de resposta de oferta ao preço.
    """
    linhas = []
    for T in [a for a in sorted(df["ano"].unique()) if a >= primeiro_teste]:
        treino = df[df["ano"] < T]
        obs = df[df["ano"] == T].set_index("codigo_municipio")["area_colhida_ha"]
        if treino["ano"].nunique() < 4 or obs.empty:
            continue

        metodos = {
            "tendencia": lambda tr: projetar_area(tr, [T], fixa=False),
            "media_3anos": lambda tr: projetar_area(tr, [T], fixa=True),
        }
        if precos is not None:
            metodos["nerlov"] = lambda tr: projetar_area_nerlov(tr, [T], precos, ano_ref)

        for rotulo, fn in metodos.items():
            try:
                pr = fn(treino).set_index("codigo_municipio")["area_pred"]
            except ValueError:
                continue
            comum = obs.index.intersection(pr.index)
            if comum.empty:
                continue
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
    ax3.set_title(f"Produção estadual (milhões de t)")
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
    global DIR_SAIDA
    parser = argparse.ArgumentParser(description="Projeção futura da safra (rendimento, área e produção) no RS")
    adicionar_argumento_cultura(parser)
    parser.add_argument("--anos", type=int, nargs="+", default=None,
                        help="Anos a projetar (padrão: os 3 anos após o último observado)")
    parser.add_argument("--n-sim", type=int, default=1000, help="Número de simulações Monte Carlo")
    parser.add_argument("--sem-backtest", action="store_true", help="Pula o backtesting")
    parser.add_argument("--painel", default=None,
                        help="Painel a usar (padrão: features intra-safra se existir, senão o anual)")
    parser.add_argument("--area-fixa", action="store_true",
                        help="Usa área = média dos últimos 3 anos, em vez da tendência amortecida")
    parser.add_argument("--area-nerlov", action="store_true",
                        help="Projeta a área pelo modelo Nerlov de resposta ao preço "
                             "(exige a coluna de preço real no painel)")
    parser.add_argument("--residuo-municipio", action="store_true",
                        help="Sorteia o resíduo município a município, dentro da amostra "
                             "(comportamento antigo; faixa estadual estreita demais)")
    parser.add_argument("--nivel", action="store_true",
                        help="Força o rendimento em kg/ha (resposta aditiva). Por padrão o "
                             "alvo (log ou nível) vem de cultura.alvo_log.")
    args = parser.parse_args()

    cultura = get_cultura(args.cultura)
    global K_TENDENCIA_RECENTE
    K_TENDENCIA_RECENTE = cultura.k_tendencia_recente
    log_y = cultura.alvo_log and not args.nivel
    DIR_SAIDA = cultura.dir_projecao
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)

    caminho, rotulo_feat, features = escolher_painel_e_features(cultura, args.painel)
    df = carregar_painel(caminho, features, cultura.ano_inicio_modelo)

    # Último ano com produção oficial, mesmo que tenha saído do modelo por
    # falta de clima: projeta-se a partir do ano seguinte a ele, não de um ano
    # que já tem dado da PAM.
    ano_max = df.attrs.get("ultimo_ano_dado", int(df["ano"].max()))
    ano_ref = int(df["ano"].median())
    anos_futuros = args.anos or [ano_max + 1, ano_max + 2, ano_max + 3]

    # série de preço real (para o modelo de área Nerlov e o teste de preço)
    precos = None
    col_preco = cultura.path_preco_real
    if col_preco in df.columns and df[col_preco].notna().any():
        precos = (df.dropna(subset=[col_preco]).groupby("ano")[col_preco].first().sort_index())

    if args.area_nerlov and precos is None:
        raise SystemExit(f"--area-nerlov exige a coluna de preço '{col_preco}' no painel.")
    area_rotulo = ("Nerlov (resposta ao preço)" if args.area_nerlov
                   else "média dos últimos 3 anos" if args.area_fixa
                   else "tendência log-linear amortecida")

    print("=" * 70)
    print(f"PROJEÇÃO FUTURA DA SAFRA DE {cultura.nome.upper()} -- RS")
    print("=" * 70)
    print(f"Painel:            {caminho}")
    print(f"Preditores clima:  {rotulo_feat}")
    print(f"                   {features}")
    print(f"Cobertura:         {df['ano'].min()}-{ano_max}  |  "
          f"{df['codigo_municipio'].nunique()} municípios  |  {len(df)} obs")
    print(f"Ano de referência: {ano_ref} (centro da tendência)")
    print(f"Anos a projetar:   {anos_futuros}")
    print(f"Simulações:        {args.n_sim}")
    print(f"Área futura:       {area_rotulo}")
    print(f"Tendência:         {'linear única' if not K_TENDENCIA_RECENTE else f'com joelho (últimos {K_TENDENCIA_RECENTE} anos; inclinação negativa congelada na extrapolação)'}")
    print(f"Alvo do modelo:    {'log-rendimento (resposta multiplicativa)' if log_y else 'rendimento kg/ha (resposta aditiva)'}")

    # ---- 1. estima o modelo ----
    modelo = ModeloWithin(features, ano_ref, log_y=log_y).ajustar(df)
    modo_residuo = "municipio" if args.residuo_municipio else "ano"
    if modo_residuo == "ano":
        modelo.calcular_residuos_fora_amostra(df)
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
    if args.area_nerlov:
        area_proj = projetar_area_nerlov(df, anos_futuros, precos, ano_ref)
        mn = ModeloAreaNerlov(ano_ref).ajustar(df, precos)
        print(f"\n  Área Nerlov: elast. curto prazo {mn.elast_curto:+.2f}, "
              f"longo prazo {mn.elast_longo:+.2f}, velocidade de ajuste {mn.velocidade:.2f}")
    else:
        # área não depende do clima: ancora na última área oficial de cada
        # município do modelo, mesmo de um ano que saiu do modelo
        area_hist = carregar_area_oficial(caminho, cultura.ano_inicio_modelo)
        area_hist = area_hist[area_hist["codigo_municipio"].isin(df["codigo_municipio"].unique())]
        area_proj = projetar_area(area_hist, anos_futuros, fixa=args.area_fixa)

    proj_muni, proj_estado, municipios = projetar(
        df, modelo, anos_futuros, n_sim=args.n_sim, features=features,
        area_proj=area_proj, modo_residuo=modo_residuo,
        rho_area=0.0 if args.residuo_municipio else RHO_AREA,
    )
    arquivada = arquivar_projecao_anterior(DIR_SAIDA, min(anos_futuros))
    if arquivada:
        print(f"Projeção anterior arquivada em {arquivada} (para conferir depois)")
    proj_muni.to_csv(DIR_SAIDA / "projecao_municipio.csv", index=False)
    proj_estado.to_csv(DIR_SAIDA / "projecao_estadual.csv", index=False)
    escrever_info_treino(DIR_SAIDA, df)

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
        primeiro_teste = max(cultura.ano_inicio_modelo + 5, ano_max - 7)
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

        # features candidatas ligadas por cultura (ex.: trigo -> preço e ONI)
        candidatas = []
        if cultura.testar_oni:
            candidatas.append(("ONI (oni_son)", "oni_son"))
        if cultura.testar_preco:
            candidatas.append((f"preço real ({cultura.path_preco_real})", cultura.path_preco_real))
        if candidatas:
            print("\n  Features candidatas -- backtest nas MESMAS linhas, com vs sem:")
            for rotulo, col in candidatas:
                if col not in df.columns:
                    print(f"    {rotulo}: coluna ausente no painel -- pulado")
                    continue
                sub = df.dropna(subset=[col])
                if sub["ano"].nunique() < 6:
                    print(f"    {rotulo}: poucos anos com o dado -- pulado")
                    continue
                b, _ = backtest(sub, features, ano_ref, primeiro_teste, log_y=log_y)
                x, _ = backtest(sub, features + [col], ano_ref, primeiro_teste, log_y=log_y)
                bm = b[b["metodo"] == "modelo"][["rmse", "vies"]].mean()
                xm = x[x["metodo"] == "modelo"][["rmse", "vies"]].mean()
                print(f"    {rotulo}: RMSE {bm['rmse']:.0f} -> {xm['rmse']:.0f}   "
                      f"viés {bm['vies']:+.0f} -> {xm['vies']:+.0f}")

        print("\n  Erro percentual na produção estadual, por ano:")
        piv = (bt_estado.pivot_table(index="ano_teste", columns="metodo", values="erro_pct")
               .reindex(columns=["modelo", "so_tend", "persist"]).round(1))
        print(piv.to_string())

        # ---- calibração da FAIXA (não só do ponto) ----
        # Janela mais longa que o backtest pontual: cobertura com 8 anos é
        # ruído puro (cada ano vale 12,5 pontos percentuais).
        bt_prob = backtest_probabilistico(
            df, features, ano_ref, cultura.ano_inicio_modelo + 5, log_y=log_y, n_sim=400,
            modo_residuo=modo_residuo, rho_area=0.0 if args.residuo_municipio else RHO_AREA,
            fora_amostra=not args.residuo_municipio,
        )
        if not bt_prob.empty:
            print("\n" + "-" * 70)
            print("CALIBRAÇÃO DA FAIXA P10–P90 (Monte Carlo com clima sorteado, walk-forward)")
            print("-" * 70)
            resumo_prob = bt_prob.groupby("variavel").agg(
                anos=("ano_teste", "count"), cobertura=("dentro_p10_p90", "mean"),
                pit_medio=("pit", "mean"), crps_rel_pct=("crps_rel_%", "mean"),
                largura_rel_pct=("largura_rel_%", "mean"),
                cobertura_municipal=("cobertura_municipal", "mean"))
            print(resumo_prob.round(3).to_string())
            print("\n  Cobertura nominal = 0,80. PIT médio ~0,5 = sem viés; < 0,5 = o modelo"
                  "\n  tende a SUPERestimar. Menos de 80 % = faixa estreita demais.")
            bt_prob.to_csv(DIR_SAIDA / "backtest_probabilistico.csv", index=False)

        bt_muni.to_csv(DIR_SAIDA / "backtest_municipal.csv", index=False)
        bt_estado.to_csv(DIR_SAIDA / "backtest_estadual.csv", index=False)
        grafico_backtest(bt_estado, DIR_SAIDA)

        precos_bt = precos if cultura.testar_preco else None
        bt_area = backtest_area(df, primeiro_teste, ano_ref, precos=precos_bt)
        if not bt_area.empty:
            print("\n" + "-" * 70)
            print("BACKTESTING DA PROJEÇÃO DE ÁREA COLHIDA")
            print("-" * 70)
            ordem = [m for m in ["tendencia", "media_3anos", "nerlov"]
                     if m in bt_area["metodo"].unique()]
            resumo_area = (bt_area.groupby("metodo")[["mape_%", "erro_estadual_%"]]
                           .mean().round(2).reindex(ordem))
            print(resumo_area.to_string())
            if "nerlov" in ordem:
                mn = ModeloAreaNerlov(ano_ref).ajustar(df, precos)
                print(f"\n  Nerlov: elast. área/preço curto prazo {mn.elast_curto:+.2f}, "
                      f"longo prazo {mn.elast_longo:+.2f} (velocidade {mn.velocidade:.2f}). "
                      "\n  Só vale trocar a projeção de área se 'nerlov' tiver MAPE e |viés| "
                      "menores que 'tendencia'.")
            if cultura.regime_area == "expansao":
                print("\n  'erro_estadual_%' negativo e persistente = a premissa de média-3-anos"
                      "\n  subestima a área, que está em expansão; a tendência amortecida corrige.")
            else:
                print(f"\n  Regime de área desta cultura: '{cultura.regime_area}'. Conferir se a"
                      "\n  tendência amortecida (que aceita inclinação negativa) bate a média-3-anos.")
            bt_area.to_csv(DIR_SAIDA / "backtest_area.csv", index=False)

        print(f"\n  CSVs e gráfico de backtest salvos em: {DIR_SAIDA}/")

    print("\n" + "=" * 70)
    print(f"Projeção concluída. Saídas em: {DIR_SAIDA.resolve()}")
    print("=" * 70)


if __name__ == "__main__":
    main()
