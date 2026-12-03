"""
Cobertura de dias do clima do INMET -- regra única para "mês completo"
=====================================================================

A chuva mensal do INMET (inmet_rs_mensal.csv) é a soma das horas com registro:
hora ou dia sem dado conta como ZERO. As falhas do INMET em ago-out/2025 (até
~50% dos dias em 26 das 45 estações) faziam a janela crítica do trigo 2025
parecer uma seca (mediana de 79 mm nas estações com falha x 345 mm nas
completas), e a climatologia mensal ficava 10-30% abaixo do real.

Regra: um mês de uma estação só é usado se tiver chuva válida em
>= FRACAO_MIN_DIAS dos dias (contados no diário, inmet_rs_diario.csv).

Só depende de pandas: é importado tanto pelo pipeline (features_intrasafra,
parear_estacoes_municipios, eda_clima) quanto pelo build do site
(site/build_dados.py), que roda num ambiente só com pandas/numpy.
"""

import calendar

import pandas as pd

FRACAO_MIN_DIAS = 0.9


def ultimo_dia(ano: int, mes: int) -> int:
    """Último dia do mês. Fevereiro é fixado em 28 (a série do INMET raramente
    tem 29/02 e o pipeline original sempre ignorou esse dia)."""
    return 28 if mes == 2 else calendar.monthrange(ano, mes)[1]


def cobertura_mensal(diario: pd.DataFrame) -> pd.DataFrame:
    """Fração de dias do mês com chuva válida, por (estação, ano, mês). O dia
    com poucas horas válidas já vem NaN da coleta. Fevereiro conta 28 dias
    (mesma convenção de ultimo_dia)."""
    d = diario[["codigo_estacao", "data", "precip_dia"]].copy()
    d["data"] = pd.to_datetime(d["data"])
    d = d.drop_duplicates(["codigo_estacao", "data"])
    d["ano"], d["mes"] = d["data"].dt.year, d["data"].dt.month
    cob = d.groupby(["codigo_estacao", "ano", "mes"])["precip_dia"].count().rename("dias").reset_index()
    total = [ultimo_dia(a, m) for a, m in zip(cob["ano"], cob["mes"])]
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
