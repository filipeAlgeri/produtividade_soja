"""
Features climáticas intra-safra (por janela fenológica da cultura)
=================================================================

O painel base (painel_<cultura>_clima_rs.csv) agrega o clima para o ANO CIVIL.
Isso perde o que mais importa: o *momento* da chuva. Na série do RS, 2021 teve a
menor chuva anual e o maior rendimento de soja; 2023 teve a maior chuva e um
rendimento fraco -- porque o que pesa é chuva na janela crítica, não o total do
ano.

Este script reconstrói o painel usando janelas fenológicas. Cada cultura define
as suas em culturas.py, como listas de (mes, deslocamento_de_ano):
  deslocamento -1 = o mês pertence ao ano civil anterior ao da safra colhida
  deslocamento  0 = o mês pertence ao próprio ano da safra

Soja (safra Y no RS):
    semeadura/emergência : out-nov (Y-1)
    vegetativo           : dez (Y-1)
    floração + grão      : jan-fev (Y)      <- janela crítica
    maturação/colheita   : mar-abr (Y)      <- excesso de chuva prejudica

Entradas:
  - inmet_rs/inmet_rs_mensal.csv        (etapa 2: clima por estação/mês)
  - inmet_rs/inmet_rs_diario.csv        (etapa 2, opcional: índices diários)
  - nasa_power_umidade_solo.csv         (opcional: coleta_umidade_solo.py)
  - pareamento_municipio_estacao.csv    (etapa 3: município -> estação)
  - <cultura>_rs_limpo.csv              (etapa 1: produção por município/ano)
  - índice ONI da NOAA/CPC              (baixado; cacheado em oni_rs.csv)
  - deflator IPCA do IBGE               (baixado; cacheado em ipca_anual.csv)

Saída:
  - painel_<cultura>_clima_features.csv

Colunas extras testadas e NÃO incorporadas ao modelo padrão da soja (ficam no
painel para experimentação -- ver README e RELATORIO.md):
  - ONI (oni_djf, oni_son)
  - Umidade do solo (umsolo_critico, umsolo_ciclo, umsolo_critico_anom)
  - Preço real (preco_<cultura>_real)

Depende de: pandas, numpy, requests
"""

import argparse
import calendar
import io
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from culturas import adicionar_argumento_cultura, get_cultura
from caminhos import DIR_CLIMA, DIR_AUX

PATH_CLIMA_MENSAL = str(DIR_CLIMA / "inmet_rs_mensal.csv")
PATH_CLIMA_DIARIO = str(DIR_CLIMA / "inmet_rs_diario.csv")   # opcional (etapa 2 com dado diário)
PATH_NASA_DIARIO = str(DIR_CLIMA / "nasa_power_diario.csv")   # --fonte nasa_power (coleta_clima_nasa_power.py)
PATH_UMIDADE_SOLO = str(DIR_CLIMA / "nasa_power_umidade_solo.csv")    # opcional (coleta_umidade_solo.py)
PATH_PAREAMENTO = str(DIR_CLIMA / "pareamento_municipio_estacao.csv")

PATH_ONI = str(DIR_AUX / "oni_rs.csv")   # cache local do índice ONI
URL_ONI = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"

PATH_IPCA = str(DIR_AUX / "ipca_anual.csv")   # cache local do deflator IPCA
URL_IPCA = "https://apisidra.ibge.gov.br/values/t/1737/n1/1/v/2266/p/all"

# Fração mínima de dias com dado válido (chuva) para um mês do INMET entrar nas
# features mensais e para cada índice diário ser calculado. Dia sem registro
# somaria zero de chuva: as falhas do INMET em ago-out/2025 (até ~50% dos dias
# em 26 das 45 estações) faziam a janela crítica do trigo 2025 parecer uma seca
# (mediana de 79 mm nas estações com falha x 345 mm nas completas).
FRACAO_MIN_DIAS = 0.9


# ---------------------------------------------------------------------------
# Helpers de janela: (mes, deslocamento) -> anos/meses/intervalos concretos
# ---------------------------------------------------------------------------

def _ultimo_dia(ano: int, mes: int) -> int:
    """Último dia do mês. Fevereiro é fixado em 28 (a série do INMET raramente
    tem 29/02 e o pipeline original sempre ignorou esse dia)."""
    return 28 if mes == 2 else calendar.monthrange(ano, mes)[1]


def intervalo_diario(janela, Y: int) -> pd.DatetimeIndex:
    """Intervalo de dias corridos cobrindo os meses de `janela` para a safra Y."""
    meses = sorted((Y + off, m) for (m, off) in janela)
    ini_ano, ini_mes = meses[0]
    fim_ano, fim_mes = meses[-1]
    return pd.date_range(
        pd.Timestamp(ini_ano, ini_mes, 1),
        pd.Timestamp(fim_ano, fim_mes, _ultimo_dia(fim_ano, fim_mes)),
    )


def anos_safra_possiveis(ano_min: int, ano_max: int, meses_ciclo) -> range:
    """Safras Y cujos meses de ciclo cabem no intervalo [ano_min, ano_max]."""
    desloc_min = min(off for _, off in meses_ciclo)   # -1 para culturas de verão, 0 p/ inverno
    return range(ano_min - desloc_min, ano_max + 1)


# ---------------------------------------------------------------------------
# Fontes externas (ONI, IPCA) -- não dependem da cultura
# ---------------------------------------------------------------------------

def carregar_oni() -> pd.DataFrame | None:
    """
    Índice ONI (Oceanic Niño Index, NOAA/CPC) por safra:
      oni_djf : média DJF (dez Y-1, jan-fev Y)
      oni_son : média SON (set-nov Y-1) -- pré-safra, conhecido em setembro

    Baixa de URL_ONI e cacheia em PATH_ONI; cai no cache se o download falhar.
    """
    texto = None
    try:
        resp = requests.get(URL_ONI, timeout=30)
        resp.raise_for_status()
        texto = resp.text
    except Exception as e:
        if Path(PATH_ONI).exists():
            print(f"  (download do ONI falhou: {e} -- usando cache {PATH_ONI})")
            return pd.read_csv(PATH_ONI)
        print(f"  (download do ONI falhou e não há cache: {e} -- painel sai sem ONI)")
        return None

    bruto = pd.read_csv(io.StringIO(texto), sep=r"\s+")
    bruto.columns = ["seas", "ano", "total", "anom"]

    djf = bruto[bruto["seas"] == "DJF"][["ano", "anom"]].rename(columns={"anom": "oni_djf"})
    son = bruto[bruto["seas"] == "SON"][["ano", "anom"]].rename(columns={"anom": "oni_son"})
    son["ano"] = son["ano"] + 1   # SON do ano Y-1 pertence à safra Y

    oni = djf.merge(son, on="ano", how="left")
    oni.to_csv(PATH_ONI, index=False)
    return oni


def carregar_ipca() -> pd.DataFrame | None:
    """Deflator IPCA anual (média dos 12 meses do número-índice do IBGE, tabela
    1737). Baixa de URL_IPCA e cacheia em PATH_IPCA; cai no cache se falhar."""
    try:
        resp = requests.get(URL_IPCA, timeout=30)
        resp.raise_for_status()
        registros = resp.json()[1:]  # a 1a linha é cabeçalho
        linhas = [{"ano": int(r["D3C"][:4]), "idx": float(r["V"])}
                  for r in registros if r.get("V") not in (None, "...", "-")]
        ipca = (pd.DataFrame(linhas).groupby("ano", as_index=False)["idx"].mean()
                .rename(columns={"idx": "ipca_idx"}))
        ipca.to_csv(PATH_IPCA, index=False)
        return ipca
    except Exception as e:
        if Path(PATH_IPCA).exists():
            print(f"  (download do IPCA falhou: {e} -- usando cache {PATH_IPCA})")
            return pd.read_csv(PATH_IPCA)
        print(f"  (download do IPCA falhou e não há cache: {e} -- painel sai sem preço real)")
        return None


def preco_real(painel: pd.DataFrame, ipca: pd.DataFrame, nome_coluna: str) -> pd.DataFrame:
    """
    Preço real da cultura por ano: preço implícito estadual (soma do valor da
    produção / soma da quantidade, do SIDRA) deflacionado pelo IPCA para R$ do
    último ano disponível.
    """
    g = painel.groupby("ano")
    nominal = g["215"].sum() * 1000 / g["214"].sum()   # 215 = valor (mil R$), 214 = qtd (t)
    d = ipca.set_index("ano")["ipca_idx"].reindex(nominal.index).dropna()
    base = d.iloc[-1]
    real = (nominal * (base / d)).dropna()
    return real.rename(nome_coluna).reset_index()


# ---------------------------------------------------------------------------
# Clima mensal -> features por janela fenológica
# ---------------------------------------------------------------------------

def cobertura_mensal(diario: pd.DataFrame) -> pd.DataFrame:
    """Fração de dias do mês com chuva válida, por (estação, ano, mês). O dia
    com poucas horas válidas já vem NaN da coleta. Fevereiro conta 28 dias
    (mesma convenção de _ultimo_dia)."""
    d = diario[["codigo_estacao", "data", "precip_dia"]].copy()
    d["data"] = pd.to_datetime(d["data"])
    d = d.drop_duplicates(["codigo_estacao", "data"])
    d["ano"], d["mes"] = d["data"].dt.year, d["data"].dt.month
    cob = d.groupby(["codigo_estacao", "ano", "mes"])["precip_dia"].count().rename("dias").reset_index()
    total = [_ultimo_dia(a, m) for a, m in zip(cob["ano"], cob["mes"])]
    cob["fracao_dias"] = (cob["dias"] / total).clip(upper=1.0)
    return cob.drop(columns="dias")


def filtrar_meses_completos(clima: pd.DataFrame, diario: pd.DataFrame,
                            fracao_min: float = FRACAO_MIN_DIAS) -> pd.DataFrame:
    """Remove do clima mensal (colunas codigo_estacao, ano, mes) os meses com
    menos de `fracao_min` dos dias com chuva válida no diário -- a soma horária
    do mensal trata hora sem registro como zero."""
    cob = cobertura_mensal(diario)
    m = clima.merge(cob, on=["codigo_estacao", "ano", "mes"], how="left")
    return m[m["fracao_dias"].fillna(0.0) >= fracao_min].drop(columns="fracao_dias")


def carregar_clima_mensal(path: str, path_diario: str | None = PATH_CLIMA_DIARIO) -> pd.DataFrame:
    """Clima mensal do INMET por estação. Se o diário existir, descarta os meses
    incompletos (ver filtrar_meses_completos)."""
    clima = pd.read_csv(path)
    col_precip = next(c for c in clima.columns if "PRECIPITA" in c.upper())
    col_tmean = next(c for c in clima.columns if "mean" in c.lower())
    col_tmin = next(c for c in clima.columns if "_min" in c.lower())
    col_tmax = next(c for c in clima.columns if "_max" in c.lower())

    clima = clima.rename(columns={
        col_precip: "precip", col_tmean: "tmean",
        col_tmin: "tmin", col_tmax: "tmax",
    })
    clima["ano"] = clima["ano_mes"].astype(str).str[:4].astype(int)
    clima["mes"] = clima["ano_mes"].astype(str).str[5:7].astype(int)
    clima = clima[["codigo_estacao", "ano", "mes", "precip", "tmean", "tmin", "tmax"]]
    if path_diario is not None and Path(path_diario).exists():
        antes = len(clima)
        clima = filtrar_meses_completos(clima, pd.read_csv(path_diario, usecols=["codigo_estacao", "data", "precip_dia"]))
        print(f"  -> {antes - len(clima)} de {antes} meses estação descartados "
              f"(< {FRACAO_MIN_DIAS:.0%} dos dias com chuva válida)")
    return clima


def features_por_estacao_safra(clima: pd.DataFrame, cultura) -> pd.DataFrame:
    """Para cada (estação, safra Y), soma/promedia o clima nas janelas fenológicas."""
    janelas = cultura.janelas
    meses_ciclo = cultura.meses_ciclo
    obrigatorios = cultura.meses_criticos_obrigatorios

    idx = clima.set_index(["codigo_estacao", "ano", "mes"]).sort_index()
    estacoes = clima["codigo_estacao"].unique()
    anos_safra = anos_safra_possiveis(int(clima["ano"].min()), int(clima["ano"].max()), meses_ciclo)

    registros = []
    for est in estacoes:
        for Y in anos_safra:
            meses = {}
            for (m, off) in meses_ciclo:
                chave = (est, Y + off, m)
                if chave in idx.index:
                    meses[(m, off)] = idx.loc[chave]

            if not obrigatorios.issubset(meses.keys()):
                continue

            # Janela com mês faltando vira NaN: a soma parcial pareceria seca
            # (e a média de temperatura, viesada pela sazonalidade).
            def soma_precip(janela):
                if not all(k in meses for k in janela):
                    return np.nan
                return float(np.sum([meses[k]["precip"] for k in janela]))

            def media_temp(col, janela):
                if not all(k in meses for k in janela):
                    return np.nan
                return float(np.mean([meses[k][col] for k in janela]))

            ciclo_completo = all(k in meses for k in meses_ciclo)
            ciclo_precip = [meses[k]["precip"] for k in meses_ciclo] if ciclo_completo else []
            ciclo_tmin = [meses[k]["tmin"] for k in meses_ciclo] if ciclo_completo else []

            registros.append({
                "codigo_estacao": est,
                "ano": Y,
                "n_meses_ciclo": len(meses),
                "precip_semeadura_mm": soma_precip(janelas["semeadura"]),
                "precip_vegetativo_mm": soma_precip(janelas["vegetativo"]),
                "precip_critico_mm": soma_precip(janelas["critico"]),
                "precip_colheita_mm": soma_precip(janelas["colheita"]),
                "precip_ciclo_mm": float(np.sum(ciclo_precip)) if ciclo_precip else np.nan,
                "temp_media_critico_c": media_temp("tmean", janelas["critico"]),
                "temp_max_critico_c": media_temp("tmax", janelas["critico"]),
                "temp_media_ciclo_c": media_temp("tmean", meses_ciclo),
                "meses_secos_ciclo": int(np.sum(np.array(ciclo_precip) < cultura.limiar_mes_seco_mm))
                if ciclo_completo else np.nan,
                "meses_geada_ciclo": int(np.sum(np.array(ciclo_tmin) < 0)) if ciclo_completo else np.nan,
            })

    feat = pd.DataFrame(registros)

    # Anomalia da janela crítica vs. a média histórica DA ESTAÇÃO (capta "seca
    # relativa" -- 200 mm é pouco no norte e normal no sul do estado).
    media_estacao = feat.groupby("codigo_estacao")["precip_critico_mm"].transform("mean")
    feat["anomalia_precip_critico_mm"] = feat["precip_critico_mm"] - media_estacao
    return feat


# ---------------------------------------------------------------------------
# Clima diário -> índices que só o dado diário revela
# ---------------------------------------------------------------------------

def _maior_sequencia(bools) -> int:
    """Maior nº de True consecutivos numa sequência."""
    maior = atual = 0
    for v in bools:
        atual = atual + 1 if v else 0
        maior = max(maior, atual)
    return maior


def _completa(serie: pd.Series) -> bool:
    """Janela diária (já reindexada no calendário) com dado em >= FRACAO_MIN_DIAS dos dias."""
    return len(serie) > 0 and serie.notna().sum() >= FRACAO_MIN_DIAS * len(serie)


def features_diarias_por_estacao_safra(diario: pd.DataFrame, cultura) -> pd.DataFrame:
    """
    Índices por (estação, safra Y), nas janelas de cultura.janelas_diarias:
      dias_secos_critico_d   : dias secos (< limiar) na janela crítica
      dias_calor_critico_d   : dias com máxima > limiar na janela crítica
      veranico_max_critico_d : maior sequência de dias secos na janela crítica
      dias_secos_decfev_d    : dias secos na janela ampla (vegetativo + crítico)
      dias_calor_decfev_d    : dias com máxima > limiar na janela ampla
      precip_ciclo_nd_mm     : chuva acumulada no ciclo úmido
      precip_ciclo_anom_mm   : desvio dessa chuva vs. a média histórica da estação
      chuva_max_1d_colheita_d: maior chuva em 1 dia na colheita
      dias_chuva_forte_colheita_d : dias com chuva > limiar_chuva_forte na colheita

    Só para cultura de inverno (cultura.perfil == "inverno"), adiciona:
      dias_geada_critico_d    : dias com mínima <= limiar_geada_c na janela crítica
      dias_chuva_forte_critico_d : dias com chuva > limiar_chuva_forte na janela crítica
    """
    jd = cultura.janelas_diarias
    lim_seco = cultura.limiar_dia_seco_mm
    lim_calor = cultura.limiar_dia_calor_c
    lim_forte = cultura.limiar_chuva_forte_mm
    inverno = cultura.perfil == "inverno"

    diario = diario.copy()
    diario["data"] = pd.to_datetime(diario["data"])
    diario["seco"] = (diario["precip_dia"] < lim_seco) & diario["precip_dia"].notna()
    diario["calor"] = diario["tmax_dia"] > lim_calor
    diario["geada"] = diario["tmin_dia"] <= cultura.limiar_geada_c

    meses_ref = jd["critico"] + jd["decfev"] + jd["ciclo"] + jd["colheita"]
    anos_safra = anos_safra_possiveis(
        int(diario["data"].dt.year.min()), int(diario["data"].dt.year.max()), meses_ref
    )

    registros = []
    for est, bloco in diario.groupby("codigo_estacao"):
        bloco = bloco.set_index("data").sort_index()
        bloco = bloco[~bloco.index.duplicated()]
        for Y in anos_safra:
            cal_crit = bloco.reindex(intervalo_diario(jd["critico"], Y))
            if not _completa(cal_crit["precip_dia"]):
                continue
            decfev = bloco.reindex(intervalo_diario(jd["decfev"], Y))
            ciclo_nd = bloco.reindex(intervalo_diario(jd["ciclo"], Y))
            colheita = bloco.reindex(intervalo_diario(jd["colheita"], Y))
            decfev_ok = _completa(decfev["precip_dia"])
            colheita_ok = _completa(colheita["precip_dia"])

            reg = {
                "codigo_estacao": est,
                "ano": Y,
                "dias_secos_critico_d": int(cal_crit["seco"].fillna(False).sum()),
                "dias_calor_critico_d": int(cal_crit["calor"].fillna(False).sum()),
                "veranico_max_critico_d": _maior_sequencia(cal_crit["seco"].fillna(False)),
                "dias_secos_decfev_d": int(decfev["seco"].fillna(False).sum())
                if decfev_ok else np.nan,
                "dias_calor_decfev_d": int(decfev["calor"].fillna(False).sum())
                if decfev_ok else np.nan,
                "precip_ciclo_nd_mm": float(ciclo_nd["precip_dia"].sum())
                if _completa(ciclo_nd["precip_dia"]) else np.nan,
                "chuva_max_1d_colheita_d": float(colheita["precip_dia"].max())
                if colheita_ok else np.nan,
                "dias_chuva_forte_colheita_d": int((colheita["precip_dia"] > lim_forte).sum())
                if colheita_ok else np.nan,
            }
            if inverno:
                tmin_ok = _completa(cal_crit["tmin_dia"])
                reg["dias_geada_critico_d"] = (
                    int(cal_crit["geada"].fillna(False).sum()) if tmin_ok else np.nan
                )
                reg["dias_chuva_forte_critico_d"] = int(
                    (cal_crit["precip_dia"] > lim_forte).sum()
                )
            registros.append(reg)

    feat = pd.DataFrame(registros)
    if feat.empty:
        return pd.DataFrame(columns=["codigo_estacao", "ano", "precip_ciclo_nd_mm", "precip_ciclo_anom_mm"])
    media_est = feat.groupby("codigo_estacao")["precip_ciclo_nd_mm"].transform("mean")
    feat["precip_ciclo_anom_mm"] = feat["precip_ciclo_nd_mm"] - media_est
    return feat


def features_umidade_solo(sm: pd.DataFrame, cultura) -> pd.DataFrame:
    """
    Umidade da zona radicular (GWETROOT, NASA POWER) por (estação, safra Y):
      umsolo_critico      : média na janela crítica
      umsolo_ciclo        : média no ciclo úmido
      umsolo_critico_anom : desvio de umsolo_critico vs. a média histórica da estação
    """
    jd = cultura.janelas_diarias
    sm = sm[["codigo_estacao", "ano", "mes", "gwetroot"]].copy()
    idx = sm.set_index(["codigo_estacao", "ano", "mes"]).sort_index()

    def meses_abs(janela, Y):
        return [(m, Y + off) for (m, off) in janela]

    registros = []
    for est in sm["codigo_estacao"].unique():
        for Y in anos_safra_possiveis(int(sm["ano"].min()), int(sm["ano"].max()),
                                      jd["critico"] + jd["ciclo"]):
            def media(janela):
                vals = [idx.loc[(est, yy, m), "gwetroot"]
                        for m, yy in janela if (est, yy, m) in idx.index]
                return float(np.mean(vals)) if vals else np.nan

            registros.append({
                "codigo_estacao": est,
                "ano": Y,
                "umsolo_critico": media(meses_abs(jd["critico"], Y)),
                "umsolo_ciclo": media(meses_abs(jd["ciclo"], Y)),
            })

    feat = pd.DataFrame(registros)
    media_est = feat.groupby("codigo_estacao")["umsolo_critico"].transform("mean")
    feat["umsolo_critico_anom"] = feat["umsolo_critico"] - media_est
    return feat


# ---------------------------------------------------------------------------
# Montagem do painel
# ---------------------------------------------------------------------------

def mensal_de_diario(diario: pd.DataFrame) -> pd.DataFrame:
    """Agrega um clima diário (formato inmet_rs_diario.csv) para o formato que
    features_por_estacao_safra espera -- usado com a fonte NASA POWER, que só
    tem o diário."""
    d = diario.copy()
    d["data"] = pd.to_datetime(d["data"])
    d["ano"], d["mes"] = d["data"].dt.year, d["data"].dt.month
    g = d.groupby(["codigo_estacao", "ano", "mes"])
    m = g.agg(precip=("precip_dia", "sum"), tmean=("tmean_dia", "mean"),
              tmin=("tmin_dia", "min"), tmax=("tmax_dia", "max"),
              n=("precip_dia", "count")).reset_index()
    return m[m["n"] >= 25].drop(columns="n")   # mês com dado quase completo


def montar_painel_features(cultura, fonte: str = "inmet") -> pd.DataFrame:
    """fonte="inmet" (padrão): estações do INMET. fonte="nasa_power": o mesmo
    painel com o clima diário da NASA POWER nos pontos das estações, salvo em
    cultura.path_painel_features_nasa_power (não sobrescreve o do INMET)."""
    if fonte == "nasa_power":
        return _montar_painel(cultura, fonte, path_saida=cultura.path_painel_features_nasa_power)
    return _montar_painel(cultura, fonte, path_saida=cultura.path_painel_features)


def _montar_painel(cultura, fonte: str, path_saida: str) -> pd.DataFrame:
    for p in (PATH_CLIMA_MENSAL, PATH_PAREAMENTO, cultura.path_sidra_limpo):
        if not Path(p).exists():
            raise FileNotFoundError(
                f"Arquivo '{p}' não encontrado. Rode as etapas 1-3 do pipeline antes."
            )

    print(f"Cultura: {cultura.nome}  |  fonte do clima: {fonte}")
    diario_nasa = None
    if fonte == "nasa_power":
        print("Carregando clima diário da NASA POWER (mensal agregado do diário)...")
        diario_nasa = pd.read_csv(PATH_NASA_DIARIO)
        clima = mensal_de_diario(diario_nasa)
    else:
        print("Carregando clima mensal do INMET...")
        clima = carregar_clima_mensal(PATH_CLIMA_MENSAL)
    print(f"  -> {clima['codigo_estacao'].nunique()} estações, "
          f"{clima['ano'].min()}-{clima['ano'].max()}")

    print("Calculando features por janela fenológica (estação x safra)...")
    feat = features_por_estacao_safra(clima, cultura)
    print(f"  -> {len(feat)} linhas estação/safra com janela crítica completa")

    if diario_nasa is not None or Path(PATH_CLIMA_DIARIO).exists():
        print("Calculando índices diários (veranico, dias de calor, chuva forte)...")
        diario = diario_nasa if diario_nasa is not None else pd.read_csv(PATH_CLIMA_DIARIO)
        feat_d = features_diarias_por_estacao_safra(diario, cultura)
        print(f"  -> {len(feat_d)} linhas estação/safra com cobertura diária suficiente")
        feat = feat.merge(feat_d, on=["codigo_estacao", "ano"], how="left")
    else:
        print(f"({PATH_CLIMA_DIARIO} não encontrado -- pulando índices diários. "
              f"Rode a etapa 2 para gerá-lo.)")

    if Path(PATH_UMIDADE_SOLO).exists():
        print("Calculando umidade do solo por safra (NASA POWER)...")
        feat_s = features_umidade_solo(pd.read_csv(PATH_UMIDADE_SOLO), cultura)
        feat = feat.merge(feat_s, on=["codigo_estacao", "ano"], how="left")
    else:
        print(f"({PATH_UMIDADE_SOLO} não encontrado -- pulando umidade do solo. "
              f"Opcional: rode coleta_umidade_solo.py.)")

    print("Baixando índice ONI (El Niño / La Niña)...")
    oni = carregar_oni()

    print("Baixando deflator IPCA (IBGE)...")
    ipca = carregar_ipca()

    print("Pareando com municípios e juntando à base da safra...")
    pareamento = pd.read_csv(PATH_PAREAMENTO)
    pareamento = pareamento.rename(columns={"codigo_ibge": "codigo_municipio"})

    safra = pd.read_csv(cultura.path_sidra_limpo)
    safra["codigo_municipio"] = safra["codigo_municipio"].astype(str).str[:7].astype(int)
    safra["ano"] = pd.to_numeric(safra["ano"], errors="coerce").astype(int)

    painel = safra.merge(
        pareamento[["codigo_municipio", "codigo_estacao", "dist_km"]],
        on="codigo_municipio", how="left",
    )
    painel = painel.merge(feat, on=["codigo_estacao", "ano"], how="left")
    if oni is not None:
        painel = painel.merge(oni, on="ano", how="left")
    if ipca is not None:
        painel = painel.merge(
            preco_real(painel, ipca, cultura.path_preco_real), on="ano", how="left"
        )

    painel.to_csv(path_saida, index=False)

    n_com_feat = painel["precip_critico_mm"].notna().sum()
    print(f"\nPainel salvo: {path_saida} ({len(painel)} linhas, "
          f"{n_com_feat} com features intra-safra)")
    print("\nColunas de features adicionadas:")
    extras = [c for c in feat.columns if c not in ("codigo_estacao", "ano")]
    if oni is not None:
        extras += ["oni_djf", "oni_son"]
    if ipca is not None:
        extras += [cultura.path_preco_real]
    for c in extras:
        print(f"  - {c}")
    print("\nPrévia (linhas com features):")
    cols_preview = ["municipio", "ano", "112", "precip_critico_mm",
                    "anomalia_precip_critico_mm", "temp_max_critico_c", "meses_secos_ciclo"]
    cols_preview = [c for c in cols_preview if c in painel.columns]
    print(painel.dropna(subset=["precip_critico_mm"])[cols_preview].head(10).to_string(index=False))

    return painel


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Features climáticas intra-safra por janela fenológica")
    adicionar_argumento_cultura(parser)
    parser.add_argument("--fonte", choices=["inmet", "nasa_power"], default="inmet",
                        help="Fonte do clima: estações do INMET (padrão) ou NASA POWER "
                             "nos mesmos pontos (para o nowcast; ver coleta_clima_nasa_power.py)")
    args = parser.parse_args()
    montar_painel_features(get_cultura(args.cultura), fonte=args.fonte)
