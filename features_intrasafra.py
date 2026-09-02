"""
Features climáticas intra-safra (por janela fenológica da soja)
================================================================

O painel base (painel_soja_clima_rs.csv) agrega o clima para o ANO CIVIL. Isso
perde o que mais importa para a soja: o *momento* da chuva. Na série do RS,
2021 teve a menor chuva anual e o maior rendimento; 2023 teve a maior chuva e um
rendimento fraco -- porque o que pesa é chuva em jan/fev (floração + enchimento
de grão), não o total do ano.

Este script reconstrói o painel usando janelas fenológicas. A safra reportada
pelo SIDRA no ano Y no RS corresponde a:

    semeadura/emergência : out-nov (Y-1)
    vegetativo           : dez (Y-1)
    floração + grão      : jan-fev (Y)      <- janela crítica
    maturação/colheita   : mar-abr (Y)      <- excesso de chuva prejudica

Entradas:
  - inmet_rs/inmet_rs_mensal.csv        (etapa 2: clima por estação/mês)
  - inmet_rs/inmet_rs_diario.csv        (etapa 2, opcional: índices diários)
  - nasa_power_umidade_solo.csv         (opcional: coleta_umidade_solo.py)
  - pareamento_municipio_estacao.csv    (etapa 3: município -> estação)
  - soja_rs_limpo.csv                   (etapa 1: produção por município/ano)
  - índice ONI da NOAA/CPC              (baixado; cacheado em oni_rs.csv)

Saída:
  - painel_soja_clima_features.csv      (mesmo formato do painel base + colunas
                                         de features intra-safra)

Colunas extras testadas e NÃO incorporadas ao modelo padrão (ficam no painel
para experimentação -- ver README):
  - ONI (oni_djf, oni_son): teleconexão ENSO -> chuva de verão no RS fraca
    demais (a seca de 2019/20 foi sob El Niño). Sempre presente.
  - Umidade do solo (umsolo_critico, umsolo_ciclo, umsolo_critico_anom): só se
    nasa_power_umidade_solo.csv existir. Ganho marginal no backtest; a grade
    ~0,5° do MERRA-2 não resolve a seca localizada de 2019/20.
  - Preço real da soja (preco_soja_real): preço implícito estadual
    (valor/quantidade do SIDRA) deflacionado pelo IPCA. Testado num modelo de
    área de resposta de oferta (Nerlov): elasticidade ~0,05, e o modelo com
    preço perde do modelo de tendência amortecida no backtest. Sempre presente
    quando o IPCA baixa.

Limitação: o INMET mensal só traz soma de chuva e média/mín/máx de temperatura
por mês. Os índices de veranico / dias de calor vêm do arquivo diário.

Depende de: pandas, numpy, requests
"""

import io
from pathlib import Path

import numpy as np
import pandas as pd
import requests

PATH_CLIMA_MENSAL = "inmet_rs/inmet_rs_mensal.csv"
PATH_CLIMA_DIARIO = "inmet_rs/inmet_rs_diario.csv"   # opcional (etapa 2 com dado diário)
PATH_UMIDADE_SOLO = "nasa_power_umidade_solo.csv"    # opcional (coleta_umidade_solo.py)
PATH_PAREAMENTO = "pareamento_municipio_estacao.csv"
PATH_SOJA = "soja_rs_limpo.csv"
PATH_SAIDA = "painel_soja_clima_features.csv"

PATH_ONI = "oni_rs.csv"   # cache local do índice ONI
URL_ONI = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"

PATH_IPCA = "ipca_anual.csv"   # cache local do deflator IPCA
URL_IPCA = "https://apisidra.ibge.gov.br/values/t/1737/n1/1/v/2266/p/all"

LIMIAR_DIA_SECO_MM = 1.0      # dia com menos que isto de chuva = "seco" (veranico)
LIMIAR_DIA_CALOR_C = 34.0     # dia com máxima acima disto = estresse térmico
LIMIAR_CHUVA_FORTE_MM = 25.0  # dia com mais que isto na colheita = risco de perda
MIN_DIAS_CRITICO = 45         # cobertura mínima em jan-fev p/ gerar features diárias

# Janelas fenológicas: (nome, [(mes, deslocamento_de_ano), ...])
# deslocamento -1 = mês pertence ao ano anterior ao da safra colhida.
JANELAS = {
    "semeadura": [(10, -1), (11, -1)],
    "vegetativo": [(12, -1)],
    "critico": [(1, 0), (2, 0)],          # floração + enchimento de grão
    "colheita": [(3, 0), (4, 0)],
}
MESES_CICLO = [(10, -1), (11, -1), (12, -1), (1, 0), (2, 0), (3, 0), (4, 0)]

# Mês com menos que isso de chuva conta como "mês seco" (proxy grosseiro de
# déficit hídrico a partir do dado mensal).
LIMIAR_MES_SECO_MM = 60

# Só gera features para uma safra/estação se a janela crítica (jan+fev) estiver
# completa -- sem ela a linha não serve para modelar rendimento.
MESES_CRITICOS_OBRIGATORIOS = {(1, 0), (2, 0)}


def carregar_oni() -> pd.DataFrame | None:
    """
    Índice ONI (Oceanic Niño Index, NOAA/CPC) por safra:
      oni_djf : média DJF (dez Y-1, jan-fev Y) -- ENSO durante o enchimento de grão
      oni_son : média SON (set-nov Y-1)        -- pré-safra, conhecido em setembro

    Baixa de URL_ONI e cacheia em PATH_ONI. Se o download falhar mas o cache
    existir, usa o cache. Se nenhum, devolve None (o painel sai sem essas colunas).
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
    """
    Deflator IPCA anual (média dos 12 meses do número-índice do IBGE, tabela
    1737). Usado para trazer o preço nominal da soja a valores reais.

    Baixa de URL_IPCA e cacheia em PATH_IPCA. Cai no cache se o download falhar;
    devolve None se não houver nem download nem cache.
    """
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


def preco_soja_real(painel: pd.DataFrame, ipca: pd.DataFrame) -> pd.DataFrame:
    """
    Preço real da soja por ano: preço implícito estadual
    (soma do valor da produção / soma da quantidade, do SIDRA) deflacionado
    pelo IPCA para R$ do último ano disponível.
    """
    g = painel.groupby("ano")
    nominal = g["215"].sum() * 1000 / g["214"].sum()   # 215 = valor (mil R$), 214 = qtd (t)
    d = ipca.set_index("ano")["ipca_idx"].reindex(nominal.index).dropna()
    base = d.iloc[-1]   # R$ do último ano com dado de soja (ex.: 2023)
    real = (nominal * (base / d)).dropna()
    return real.rename("preco_soja_real").reset_index()


def carregar_clima_mensal(path: str) -> pd.DataFrame:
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
    return clima[["codigo_estacao", "ano", "mes", "precip", "tmean", "tmin", "tmax"]]


def features_por_estacao_safra(clima: pd.DataFrame) -> pd.DataFrame:
    """
    Para cada (estação, safra Y), soma/promedia o clima nas janelas fenológicas.
    'safra Y' usa meses de out-dez de Y-1 e jan-abr de Y.
    """
    idx = clima.set_index(["codigo_estacao", "ano", "mes"]).sort_index()

    estacoes = clima["codigo_estacao"].unique()
    anos_safra = range(int(clima["ano"].min()) + 1, int(clima["ano"].max()) + 1)

    registros = []
    for est in estacoes:
        for Y in anos_safra:
            # coleta os meses do ciclo desta safra
            meses = {}
            for (m, off) in MESES_CICLO:
                chave = (est, Y + off, m)
                if chave in idx.index:
                    meses[(m, off)] = idx.loc[chave]

            if not MESES_CRITICOS_OBRIGATORIOS.issubset(meses.keys()):
                continue

            def soma_precip(janela):
                vals = [meses[k]["precip"] for k in janela if k in meses]
                return float(np.sum(vals)) if vals else np.nan

            def media_temp(col, janela):
                vals = [meses[k][col] for k in janela if k in meses]
                return float(np.mean(vals)) if vals else np.nan

            ciclo_precip = [meses[k]["precip"] for k in MESES_CICLO if k in meses]
            ciclo_tmin = [meses[k]["tmin"] for k in MESES_CICLO if k in meses]

            reg = {
                "codigo_estacao": est,
                "ano": Y,
                "n_meses_ciclo": len(meses),
                "precip_semeadura_mm": soma_precip(JANELAS["semeadura"]),
                "precip_vegetativo_mm": soma_precip(JANELAS["vegetativo"]),
                "precip_critico_mm": soma_precip(JANELAS["critico"]),
                "precip_colheita_mm": soma_precip(JANELAS["colheita"]),
                "precip_ciclo_mm": float(np.sum(ciclo_precip)) if ciclo_precip else np.nan,
                "temp_media_critico_c": media_temp("tmean", JANELAS["critico"]),
                "temp_max_critico_c": media_temp("tmax", JANELAS["critico"]),
                "temp_media_ciclo_c": media_temp("tmean", MESES_CICLO),
                "meses_secos_ciclo": int(np.sum(np.array(ciclo_precip) < LIMIAR_MES_SECO_MM)),
                "meses_geada_ciclo": int(np.sum(np.array(ciclo_tmin) < 0)) if ciclo_tmin else 0,
            }
            registros.append(reg)

    feat = pd.DataFrame(registros)

    # Anomalia da janela crítica: desvio da chuva jan-fev em relação à média
    # histórica DA ESTAÇÃO (capta "seca relativa" -- 200 mm é pouco no norte e
    # normal no sul do estado).
    media_estacao = feat.groupby("codigo_estacao")["precip_critico_mm"].transform("mean")
    feat["anomalia_precip_critico_mm"] = feat["precip_critico_mm"] - media_estacao

    return feat


def _maior_sequencia(bools) -> int:
    """Maior nº de True consecutivos numa sequência."""
    maior = atual = 0
    for v in bools:
        atual = atual + 1 if v else 0
        maior = max(maior, atual)
    return maior


def features_diarias_por_estacao_safra(diario: pd.DataFrame) -> pd.DataFrame:
    """
    Índices que só o dado diário revela, por (estação, safra Y):
      dias_secos_critico_d   : nº de dias secos (< 1 mm) em jan-fev (Y)
      dias_calor_critico_d   : nº de dias com máxima > 34 °C em jan-fev
      veranico_max_critico_d : maior sequência de dias secos em jan-fev
      dias_secos_decfev_d    : nº de dias secos em dez(Y-1)-fev(Y) (janela ampla)
      dias_calor_decfev_d    : nº de dias com máxima > 34 °C em dez-fev
      precip_ciclo_nd_mm     : chuva acumulada nov(Y-1)-mar(Y)
      precip_ciclo_anom_mm   : desvio dessa chuva vs. a média histórica da estação
                               (negativo = safra mais seca que o normal do local)
      chuva_max_1d_colheita_d: maior chuva em 1 dia em mar-abr (Y)
      dias_chuva_forte_colheita_d : nº de dias com chuva > 25 mm em mar-abr
    """
    diario = diario.copy()
    diario["data"] = pd.to_datetime(diario["data"])
    diario["seco"] = (diario["precip_dia"] < LIMIAR_DIA_SECO_MM) & diario["precip_dia"].notna()
    diario["calor"] = diario["tmax_dia"] > LIMIAR_DIA_CALOR_C

    registros = []
    anos_safra = range(int(diario["data"].dt.year.min()) + 1,
                       int(diario["data"].dt.year.max()) + 1)

    for est, bloco in diario.groupby("codigo_estacao"):
        bloco = bloco.set_index("data").sort_index()
        bloco = bloco[~bloco.index.duplicated()]
        for Y in anos_safra:
            # reindexa para dias corridos: dia faltante quebra o veranico
            cal_crit = bloco.reindex(pd.date_range(f"{Y}-01-01", f"{Y}-02-28"))
            if cal_crit["precip_dia"].notna().sum() < MIN_DIAS_CRITICO:
                continue
            decfev = bloco.reindex(pd.date_range(f"{Y-1}-12-01", f"{Y}-02-28"))
            ciclo_nd = bloco.reindex(pd.date_range(f"{Y-1}-11-01", f"{Y}-03-31"))
            colheita = bloco.reindex(pd.date_range(f"{Y}-03-01", f"{Y}-04-30"))
            cobertura_dj = decfev["precip_dia"].notna().sum()

            registros.append({
                "codigo_estacao": est,
                "ano": Y,
                "dias_secos_critico_d": int(cal_crit["seco"].fillna(False).sum()),
                "dias_calor_critico_d": int(cal_crit["calor"].fillna(False).sum()),
                "veranico_max_critico_d": _maior_sequencia(cal_crit["seco"].fillna(False)),
                "dias_secos_decfev_d": int(decfev["seco"].fillna(False).sum())
                if cobertura_dj >= 60 else np.nan,
                "dias_calor_decfev_d": int(decfev["calor"].fillna(False).sum())
                if cobertura_dj >= 60 else np.nan,
                "precip_ciclo_nd_mm": float(ciclo_nd["precip_dia"].sum())
                if ciclo_nd["precip_dia"].notna().sum() >= 100 else np.nan,
                "chuva_max_1d_colheita_d": float(colheita["precip_dia"].max())
                if colheita["precip_dia"].notna().any() else np.nan,
                "dias_chuva_forte_colheita_d": int(
                    (colheita["precip_dia"] > LIMIAR_CHUVA_FORTE_MM).sum()
                ),
            })

    feat = pd.DataFrame(registros)
    # anomalia da chuva do ciclo vs. a média histórica da própria estação
    media_est = feat.groupby("codigo_estacao")["precip_ciclo_nd_mm"].transform("mean")
    feat["precip_ciclo_anom_mm"] = feat["precip_ciclo_nd_mm"] - media_est
    return feat


def features_umidade_solo(sm: pd.DataFrame) -> pd.DataFrame:
    """
    Umidade da zona radicular (GWETROOT, NASA POWER) por (estação, safra Y):
      umsolo_critico      : média jan-fev (Y)
      umsolo_ciclo        : média nov(Y-1)-mar(Y)
      umsolo_critico_anom : desvio de umsolo_critico vs. a média histórica da estação
    """
    sm = sm[["codigo_estacao", "ano", "mes", "gwetroot"]].copy()
    idx = sm.set_index(["codigo_estacao", "ano", "mes"]).sort_index()

    registros = []
    for est in sm["codigo_estacao"].unique():
        for Y in range(int(sm["ano"].min()) + 1, int(sm["ano"].max()) + 1):
            def media(janela):
                vals = [idx.loc[(est, yy, m), "gwetroot"]
                        for m, yy in janela if (est, yy, m) in idx.index]
                return float(np.mean(vals)) if vals else np.nan

            registros.append({
                "codigo_estacao": est,
                "ano": Y,
                "umsolo_critico": media([(1, Y), (2, Y)]),
                "umsolo_ciclo": media([(11, Y - 1), (12, Y - 1), (1, Y), (2, Y), (3, Y)]),
            })

    feat = pd.DataFrame(registros)
    media_est = feat.groupby("codigo_estacao")["umsolo_critico"].transform("mean")
    feat["umsolo_critico_anom"] = feat["umsolo_critico"] - media_est
    return feat


def montar_painel_features() -> pd.DataFrame:
    for p in (PATH_CLIMA_MENSAL, PATH_PAREAMENTO, PATH_SOJA):
        if not Path(p).exists():
            raise FileNotFoundError(
                f"Arquivo '{p}' não encontrado. Rode as etapas 1-3 do pipeline antes."
            )

    print("Carregando clima mensal do INMET...")
    clima = carregar_clima_mensal(PATH_CLIMA_MENSAL)
    print(f"  -> {clima['codigo_estacao'].nunique()} estações, "
          f"{clima['ano'].min()}-{clima['ano'].max()}")

    print("Calculando features por janela fenológica (estação x safra)...")
    feat = features_por_estacao_safra(clima)
    print(f"  -> {len(feat)} linhas estação/safra com janela crítica completa")

    if Path(PATH_CLIMA_DIARIO).exists():
        print("Calculando índices diários (veranico, dias de calor, chuva forte)...")
        diario = pd.read_csv(PATH_CLIMA_DIARIO)
        feat_d = features_diarias_por_estacao_safra(diario)
        print(f"  -> {len(feat_d)} linhas estação/safra com cobertura diária suficiente")
        feat = feat.merge(feat_d, on=["codigo_estacao", "ano"], how="left")
    else:
        print(f"({PATH_CLIMA_DIARIO} não encontrado -- pulando índices diários. "
              f"Rode a etapa 2 para gerá-lo.)")

    if Path(PATH_UMIDADE_SOLO).exists():
        print("Calculando umidade do solo por safra (NASA POWER)...")
        feat_s = features_umidade_solo(pd.read_csv(PATH_UMIDADE_SOLO))
        feat = feat.merge(feat_s, on=["codigo_estacao", "ano"], how="left")
    else:
        print(f"({PATH_UMIDADE_SOLO} não encontrado -- pulando umidade do solo. "
              f"Opcional: rode coleta_umidade_solo.py.)")

    print("Baixando índice ONI (El Niño / La Niña)...")
    oni = carregar_oni()

    print("Baixando deflator IPCA (IBGE)...")
    ipca = carregar_ipca()

    print("Pareando com municípios e juntando à base de soja...")
    pareamento = pd.read_csv(PATH_PAREAMENTO)
    pareamento = pareamento.rename(columns={"codigo_ibge": "codigo_municipio"})

    soja = pd.read_csv(PATH_SOJA)
    soja["codigo_municipio"] = soja["codigo_municipio"].astype(str).str[:7].astype(int)
    soja["ano"] = pd.to_numeric(soja["ano"], errors="coerce").astype(int)

    painel = soja.merge(
        pareamento[["codigo_municipio", "codigo_estacao", "dist_km"]],
        on="codigo_municipio", how="left",
    )
    painel = painel.merge(feat, on=["codigo_estacao", "ano"], how="left")
    if oni is not None:
        painel = painel.merge(oni, on="ano", how="left")
    if ipca is not None:
        painel = painel.merge(preco_soja_real(painel, ipca), on="ano", how="left")

    painel.to_csv(PATH_SAIDA, index=False)

    n_com_feat = painel["precip_critico_mm"].notna().sum()
    print(f"\nPainel salvo: {PATH_SAIDA} ({len(painel)} linhas, "
          f"{n_com_feat} com features intra-safra)")
    print("\nColunas de features adicionadas:")
    extras = [c for c in feat.columns if c not in ("codigo_estacao", "ano")]
    if oni is not None:
        extras += ["oni_djf", "oni_son"]
    if ipca is not None:
        extras += ["preco_soja_real"]
    for c in extras:
        print(f"  - {c}")
    print("\nPrévia (linhas com features):")
    cols_preview = ["municipio", "ano", "112", "precip_critico_mm",
                    "anomalia_precip_critico_mm", "temp_max_critico_c", "meses_secos_ciclo"]
    cols_preview = [c for c in cols_preview if c in painel.columns]
    print(painel.dropna(subset=["precip_critico_mm"])[cols_preview].head(10).to_string(index=False))

    return painel


if __name__ == "__main__":
    montar_painel_features()
