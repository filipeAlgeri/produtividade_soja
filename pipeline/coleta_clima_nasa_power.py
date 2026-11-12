"""
Clima diário da NASA POWER nos pontos das estações do INMET do RS
=================================================================
Baixa chuva e temperatura DIÁRIAS da API NASA POWER (pública, sem
autenticação; chuva corrigida PRECTOTCORR -- MERRA-2 + IMERG -- e temperatura
a 2 m do MERRA-2, grade de ~0,5°) em cada ponto de estação do INMET já
coletado, no MESMO formato de inmet_rs_diario.csv.

Para que serve: a NASA POWER é atualizada com poucos dias de atraso e é
acessível por API, ao contrário dos ZIPs anuais do INMET (consolidados só no
ano seguinte). Isso permite a previsão DURANTE a safra (projecao_clima.py
--nowcast): o clima já observado da safra em curso entra no lugar do
sorteado. Como é outra fonte (grade, não estação), o modelo usado no nowcast é
treinado com esta mesma fonte -- nunca se mistura INMET no treino com NASA na
previsão. Ver validacao_nasa_power.py.

Saída: dados/clima/nasa_power_diario.csv
       (data, precip_dia, tmax_dia, tmin_dia, tmean_dia, codigo_estacao, latitude, longitude)

Uso:
  python coleta_clima_nasa_power.py                      # 2007-01-01 até hoje
  python coleta_clima_nasa_power.py --inicio 2025-01-01  # só um trecho (mescla no CSV existente)

Depende de: requests, pandas
"""

import argparse
import time
from datetime import date

import pandas as pd
import requests

from caminhos import DIR_CLIMA

PATH_ESTACOES = DIR_CLIMA / "inmet_rs_mensal.csv"
PATH_SAIDA = DIR_CLIMA / "nasa_power_diario.csv"

URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
PARAMETROS = "PRECTOTCORR,T2M_MAX,T2M_MIN,T2M"
INICIO_PADRAO = "2007-01-01"   # o modelo começa em 2008; safra 2008 de verão começa em 2007
TENTATIVAS = 3
PAUSA_ENTRE_PONTOS = 1.0       # segundos -- API pública, sem pressa
VALOR_AUSENTE = -999


def estacoes_rs() -> pd.DataFrame:
    c = pd.read_csv(PATH_ESTACOES)
    return (c[["codigo_estacao", "latitude", "longitude"]]
            .drop_duplicates("codigo_estacao").dropna().reset_index(drop=True))


def baixar_ponto(lat: float, lon: float, inicio: str, fim: str) -> pd.DataFrame:
    params = {
        "parameters": PARAMETROS, "community": "AG",
        "longitude": f"{lon:.3f}", "latitude": f"{lat:.3f}",
        "start": inicio.replace("-", ""), "end": fim.replace("-", ""),
        "format": "JSON",
    }
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            resp = requests.get(URL, params=params, timeout=120)
            resp.raise_for_status()
            p = resp.json()["properties"]["parameter"]
            break
        except Exception as e:
            if tentativa == TENTATIVAS:
                raise
            print(f"    tentativa {tentativa} falhou ({e}); repetindo...")
            time.sleep(5 * tentativa)
    df = pd.DataFrame({
        "data": pd.to_datetime(list(p["PRECTOTCORR"].keys()), format="%Y%m%d"),
        "precip_dia": list(p["PRECTOTCORR"].values()),
        "tmax_dia": list(p["T2M_MAX"].values()),
        "tmin_dia": list(p["T2M_MIN"].values()),
        "tmean_dia": list(p["T2M"].values()),
    })
    return df.replace(VALOR_AUSENTE, pd.NA)


def main():
    ap = argparse.ArgumentParser(description="Clima diário NASA POWER nos pontos das estações do RS")
    ap.add_argument("--inicio", default=INICIO_PADRAO)
    ap.add_argument("--fim", default=date.today().isoformat())
    args = ap.parse_args()

    est = estacoes_rs()
    print(f"{len(est)} pontos (estações do INMET), {args.inicio} a {args.fim}")
    partes = []
    for i, e in est.iterrows():
        print(f"  [{i + 1}/{len(est)}] {e.codigo_estacao} ({e.latitude:.2f}, {e.longitude:.2f})")
        d = baixar_ponto(e.latitude, e.longitude, args.inicio, args.fim)
        d["codigo_estacao"], d["latitude"], d["longitude"] = e.codigo_estacao, e.latitude, e.longitude
        partes.append(d)
        time.sleep(PAUSA_ENTRE_PONTOS)
    novo = pd.concat(partes, ignore_index=True).dropna(subset=["precip_dia"])
    novo["data"] = novo["data"].dt.strftime("%Y-%m-%d")

    if PATH_SAIDA.exists() and args.inicio != INICIO_PADRAO:
        antigo = pd.read_csv(PATH_SAIDA)
        antigo = antigo[(antigo["data"] < args.inicio) | (antigo["data"] > args.fim)]
        novo = pd.concat([antigo, novo], ignore_index=True)
    novo = novo.sort_values(["codigo_estacao", "data"]).reset_index(drop=True)
    novo.to_csv(PATH_SAIDA, index=False)
    print(f"\nSalvo: {PATH_SAIDA} ({len(novo)} linhas; último dia com dado: {novo['data'].max()})")


if __name__ == "__main__":
    main()
