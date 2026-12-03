"""
Pareamento município <-> estação meteorológica mais próxima (RS)
===================================================================

Este script fecha o pipeline de dados, unindo:
  1. coleta_soja_sidra.py   -> soja_rs_limpo.csv          (produção por município/ano)
  2. coleta_inmet_rs.py     -> inmet_rs_mensal.csv         (clima por estação/mês)
  3. este script            -> tabela de pareamento + painel final

Passos:
  A. Baixa a lista de municípios do RS com lat/lon (fonte: kelvins/municipios-brasileiros,
     testado e funcionando via raw.githubusercontent.com)
  B. Extrai a lista de estações do RS com lat/lon a partir dos metadados já coletados
     em inmet_rs_mensal.csv
  C. Para cada município, encontra a estação mais próxima via distância haversine
     (testado com dados fictícios -- lógica validada)
  D. Agrega o clima mensal da estação pareada para ANUAL (soma de chuva, médias de
     temperatura, etc.) e junta com a base de soja por (município, ano)

Resultado final: painel_soja_clima_rs.csv, pronto para regressão/painel.
"""

import argparse
import io
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from culturas import adicionar_argumento_cultura, get_cultura
from caminhos import DIR_CLIMA
from features_intrasafra import filtrar_meses_completos

# ----------------------------------------------------------------------------
# Configuração
# ----------------------------------------------------------------------------

URL_MUNICIPIOS = "https://raw.githubusercontent.com/kelvins/municipios-brasileiros/main/csv/municipios.csv"
CODIGO_UF_RS = 43

PATH_CLIMA_MENSAL = str(DIR_CLIMA / "inmet_rs_mensal.csv")  # saída do coleta_inmet_rs.py (compartilhado)
PATH_PAREAMENTO = str(DIR_CLIMA / "pareamento_municipio_estacao.csv")  # tabela geográfica, compartilhada
PATH_CLIMA_DIARIO = str(DIR_CLIMA / "inmet_rs_diario.csv")  # cobertura de dias de cada mês

DIST_MAX_KM = 150  # aviso (não filtro) se a estação mais próxima estiver muito longe

# Só estações com dados até este ano entram no pareamento. O modelo compara
# cada município consigo mesmo ao longo dos anos, então a estação dele tem de
# ser a mesma na série inteira: em 2025 o INMET ampliou a rede do RS (de ~45
# para ~98 estações) e, sem este corte, 250 municípios trocavam para estações
# novas sem nenhum histórico e saíam do treino. Usar a rede nova (mais densa,
# talvez melhor para secas localizadas) é decisão para quando ela tiver alguns
# anos de dado -- muda este corte de propósito, não por acaso.
ANO_CORTE_ESTACOES = 2024


# ----------------------------------------------------------------------------
# A. Municípios do RS com coordenadas
# ----------------------------------------------------------------------------

def carregar_municipios_rs() -> pd.DataFrame:
    """Baixa e filtra os municípios do RS com lat/lon. Testado e funcionando."""
    resp = requests.get(URL_MUNICIPIOS, timeout=30)
    resp.raise_for_status()
    mun = pd.read_csv(io.StringIO(resp.text))
    mun_rs = mun[mun["codigo_uf"] == CODIGO_UF_RS].copy()
    return mun_rs[["codigo_ibge", "nome", "latitude", "longitude"]].rename(
        columns={"nome": "municipio", "latitude": "lat_municipio", "longitude": "lon_municipio"}
    )


# ----------------------------------------------------------------------------
# B. Estações do RS com coordenadas (a partir do output do script INMET)
# ----------------------------------------------------------------------------

def carregar_estacoes(path_clima_mensal: str) -> pd.DataFrame:
    """
    Extrai a lista única de estações (código, nome, lat, lon) a partir do
    arquivo mensal já coletado pelo coleta_inmet_rs.py -- só as que têm dado
    até ANO_CORTE_ESTACOES (ver o comentário da constante).
    """
    clima = pd.read_csv(path_clima_mensal)
    inicio = clima["ano_mes"].astype(str).str[:4].astype(int).groupby(clima["codigo_estacao"]).min()
    elegiveis = inicio[inicio <= ANO_CORTE_ESTACOES].index
    clima = clima[clima["codigo_estacao"].isin(elegiveis)]
    estacoes = clima[["codigo_estacao", "nome_estacao", "latitude", "longitude"]].drop_duplicates(
        subset="codigo_estacao"
    )
    estacoes = estacoes.dropna(subset=["latitude", "longitude"])
    estacoes["latitude"] = estacoes["latitude"].astype(float)
    estacoes["longitude"] = estacoes["longitude"].astype(float)
    return estacoes.reset_index(drop=True)


# ----------------------------------------------------------------------------
# C. Pareamento por distância haversine (testado com dados fictícios)
# ----------------------------------------------------------------------------

def haversine(lat1, lon1, lat2, lon2):
    """Distância em km entre pontos (aceita arrays numpy). Fórmula haversine."""
    R = 6371.0
    lat1, lon1, lat2, lon2 = map(np.radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    return 2 * R * np.arcsin(np.sqrt(a))


def parear_municipios_estacoes(mun_rs: pd.DataFrame, estacoes: pd.DataFrame) -> pd.DataFrame:
    """Para cada município, encontra a estação mais próxima e a distância em km."""
    resultados = []
    lat_est = estacoes["latitude"].values
    lon_est = estacoes["longitude"].values

    for _, row in mun_rs.iterrows():
        dists = haversine(row["lat_municipio"], row["lon_municipio"], lat_est, lon_est)
        idx_min = np.argmin(dists)
        resultados.append({
            "codigo_ibge": row["codigo_ibge"],
            "municipio": row["municipio"],
            "codigo_estacao": estacoes.iloc[idx_min]["codigo_estacao"],
            "nome_estacao": estacoes.iloc[idx_min]["nome_estacao"],
            "dist_km": round(dists[idx_min], 1),
        })

    df = pd.DataFrame(resultados)

    n_longe = (df["dist_km"] > DIST_MAX_KM).sum()
    if n_longe > 0:
        print(
            f"Aviso: {n_longe} município(s) têm a estação mais próxima a mais de "
            f"{DIST_MAX_KM} km. O clima pareado pode não representar bem esses casos."
        )

    return df


# ----------------------------------------------------------------------------
# D. Agregação anual do clima + junção final com a base de soja
# ----------------------------------------------------------------------------

def agregar_clima_anual(path_clima_mensal: str, path_diario: str | None = PATH_CLIMA_DIARIO) -> pd.DataFrame:
    """Agrega o clima mensal por estação para totais/médias ANUAIS por estação.

    Se o diário existir, os meses com menos de FRACAO_MIN_DIAS dos dias com
    chuva válida saem, e o total de chuva do ano só é calculado com os 12 meses
    (senão fica NaN: hora/dia sem registro somaria zero)."""
    clima = pd.read_csv(path_clima_mensal)
    clima["ano"] = clima["ano_mes"].astype(str).str[:4].astype(int)
    clima["mes"] = clima["ano_mes"].astype(str).str[5:7].astype(int)
    if path_diario is not None and Path(path_diario).exists():
        diario = pd.read_csv(path_diario, usecols=["codigo_estacao", "data", "precip_dia"])
        clima = filtrar_meses_completos(clima, diario)
    n_meses = clima.groupby(["codigo_estacao", "ano"])["mes"].nunique()

    col_precip = [c for c in clima.columns if "PRECIPITA" in c.upper()]
    col_temp_mean = [c for c in clima.columns if "mean" in c.lower()]
    col_temp_min = [c for c in clima.columns if "min" in c.lower()]

    agregados = {}
    if col_precip:
        agregados[col_precip[0]] = "sum"
    if col_temp_mean:
        agregados[col_temp_mean[0]] = "mean"
    if col_temp_min:
        # dias/meses com mínima abaixo de zero são um proxy simples de geada
        agregados[col_temp_min[0]] = lambda x: (x < 0).sum()

    anual = clima.groupby(["codigo_estacao", "ano"]).agg(agregados).reset_index()
    anual.columns = ["codigo_estacao", "ano", "precip_total_mm", "temp_media_c", "meses_com_geada"]
    incompleto = anual.set_index(["codigo_estacao", "ano"]).index.map(n_meses) < 12
    anual.loc[incompleto, ["precip_total_mm", "meses_com_geada"]] = np.nan
    return anual


def montar_painel_final(cultura):
    print(f"Cultura: {cultura.nome}")
    print("Carregando municípios do RS...")
    mun_rs = carregar_municipios_rs()
    print(f"  -> {len(mun_rs)} municípios carregados")

    print("Carregando estações do RS a partir do clima já coletado...")
    estacoes = carregar_estacoes(PATH_CLIMA_MENSAL)
    print(f"  -> {len(estacoes)} estações encontradas")

    print("Pareando municípios com a estação mais próxima...")
    pareamento = parear_municipios_estacoes(mun_rs, estacoes)
    pareamento.to_csv(PATH_PAREAMENTO, index=False)
    print(f"  -> distância média: {pareamento['dist_km'].mean():.1f} km")
    print(f"  -> tabela de pareamento salva em {PATH_PAREAMENTO}")

    print("Agregando clima mensal para anual por estação...")
    clima_anual = agregar_clima_anual(PATH_CLIMA_MENSAL)

    print(f"Carregando base de produção ({cultura.nome}, SIDRA)...")
    safra = pd.read_csv(cultura.path_sidra_limpo)
    # Ajuste o nome da coluna de código do município se necessário --
    # confira safra.columns caso dê erro aqui.
    safra["codigo_municipio"] = safra["codigo_municipio"].astype(str).str[:7].astype(int)
    # 'ano' precisa ser inteiro nos dois lados do merge com clima_anual
    safra["ano"] = pd.to_numeric(safra["ano"], errors="coerce").astype(int)

    print("Montando painel final: safra + clima por município/ano...")
    painel = safra.merge(
        pareamento[["codigo_ibge", "municipio", "codigo_estacao", "dist_km"]],
        left_on="codigo_municipio", right_on="codigo_ibge", how="left"
    )
    painel = painel.merge(
        clima_anual, left_on=["codigo_estacao", "ano"], right_on=["codigo_estacao", "ano"], how="left"
    )

    # Limpeza: remove colunas redundantes que sobram do merge
    painel = painel.drop(columns=["codigo_ibge", "municipio_y"]).rename(columns={"municipio_x": "municipio"})

    painel.to_csv(cultura.path_painel_anual, index=False)
    print(f"\nPainel final salvo: {cultura.path_painel_anual} ({len(painel)} linhas)")
    print("\nPrévia:")
    print(painel.head())

    return painel


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pareamento município x estação + painel anual safra/clima")
    adicionar_argumento_cultura(parser)
    montar_painel_final(get_cultura(parser.parse_args().cultura))
