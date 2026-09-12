"""
Coleta de umidade do solo (NASA POWER) para as estações do RS
=============================================================

Baixa a umidade do solo mensal da API NASA POWER (MERRA-2 / GLDAS, pública, sem
autenticação) em cada ponto de estação do INMET já coletado, para servir de
proxy da condição hídrica ANTECEDENTE -- algo que as janelas de chuva da etapa 6
não medem (uma safra pode entrar em jan/fev já com o solo seco de um out-dez
ruim).

Parâmetros baixados:
  GWETROOT : umidade da zona radicular (fração 0-1)
  GWETPROF : umidade do perfil de solo (fração 0-1)

Entrada:  inmet_rs/inmet_rs_mensal.csv  (para lat/lon das estações)
Saída:    nasa_power_umidade_solo.csv   (codigo_estacao, ano, mes, gwetroot, gwetprof)

É um script OPCIONAL, fora do orquestrador. Se o arquivo de saída existir, a
etapa 6 (features_intrasafra.py) adiciona colunas umsolo_* ao painel. O teste de
backtest mostrou ganho apenas marginal (ver README) -- por isso não entra no
fluxo padrão.

Depende de: requests, pandas
"""

import sys
import time
from pathlib import Path

import pandas as pd
import requests

from caminhos import DIR_CLIMA

PATH_ESTACOES = str(DIR_CLIMA / "inmet_rs_mensal.csv")
PATH_SAIDA = str(DIR_CLIMA / "nasa_power_umidade_solo.csv")

ANO_INICIO = 2000
ANO_FIM = 2024
PARAMETROS = "GWETROOT,GWETPROF"
URL = "https://power.larc.nasa.gov/api/temporal/monthly/point"

TENTATIVAS = 3
PAUSA_ENTRE_TENTATIVAS = 5  # segundos


def estacoes_rs() -> pd.DataFrame:
    c = pd.read_csv(PATH_ESTACOES)
    est = (
        c[["codigo_estacao", "latitude", "longitude"]]
        .drop_duplicates("codigo_estacao")
        .dropna()
        .reset_index(drop=True)
    )
    return est


def baixar_ponto(lat: float, lon: float) -> dict:
    params = {
        "parameters": PARAMETROS,
        "community": "AG",
        "longitude": f"{lon:.3f}",
        "latitude": f"{lat:.3f}",
        "start": ANO_INICIO,
        "end": ANO_FIM,
        "format": "JSON",
    }
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            resp = requests.get(URL, params=params, timeout=90)
            resp.raise_for_status()
            return resp.json()["properties"]["parameter"]
        except Exception as e:
            if tentativa == TENTATIVAS:
                raise
            print(f"    tentativa {tentativa} falhou ({e}); repetindo...")
            time.sleep(PAUSA_ENTRE_TENTATIVAS)


def main():
    if not Path(PATH_ESTACOES).exists():
        print(f"ERRO: '{PATH_ESTACOES}' não encontrado. Rode a etapa 2 antes.")
        sys.exit(1)

    est = estacoes_rs()
    print(f"{len(est)} estações do RS.")

    ja_feitas = set()
    if Path(PATH_SAIDA).exists():
        prev = pd.read_csv(PATH_SAIDA)
        # Uma estação só está "pronta" se o cache já cobre até ANO_FIM -- senão
        # ela é rebaixada por inteiro (o range é sempre ANO_INICIO..ANO_FIM).
        ultimo_ano = prev.groupby("codigo_estacao")["ano"].max()
        ja_feitas = set(ultimo_ano[ultimo_ano >= ANO_FIM].index)
        print(f"{len(ja_feitas)} já no cache {PATH_SAIDA} até {ANO_FIM}; só baixo as que faltam.")

    linhas = []
    for i, r in est.iterrows():
        if r["codigo_estacao"] in ja_feitas:
            continue
        print(f"[{i + 1}/{len(est)}] {r['codigo_estacao']} "
              f"({r['latitude']:.2f}, {r['longitude']:.2f})")
        try:
            dados = baixar_ponto(r["latitude"], r["longitude"])
        except Exception as e:
            print(f"    FALHOU definitivamente: {e}")
            continue
        for par in ("GWETROOT", "GWETPROF"):
            for ym, valor in dados.get(par, {}).items():
                mes = int(ym[4:6])
                if mes > 12:            # 13 = valor anual, ignoramos
                    continue
                linhas.append({
                    "codigo_estacao": r["codigo_estacao"],
                    "ano": int(ym[:4]),
                    "mes": mes,
                    par.lower(): valor,
                })

    if not linhas:
        print("Nada novo para baixar.")
        return

    novo = (
        pd.DataFrame(linhas)
        .groupby(["codigo_estacao", "ano", "mes"], as_index=False)
        .first()
    )

    if Path(PATH_SAIDA).exists() and not novo.empty:
        novo = pd.concat([pd.read_csv(PATH_SAIDA), novo], ignore_index=True)
        novo = novo.drop_duplicates(["codigo_estacao", "ano", "mes"])
    elif novo.empty and Path(PATH_SAIDA).exists():
        print("Nada novo para baixar.")
        return

    novo.to_csv(PATH_SAIDA, index=False)
    print(f"\nSalvo: {PATH_SAIDA} ({len(novo)} linhas, "
          f"{novo['codigo_estacao'].nunique()} estações, "
          f"{novo['ano'].min()}-{novo['ano'].max()})")


if __name__ == "__main__":
    main()
