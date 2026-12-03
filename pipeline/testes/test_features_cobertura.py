"""Dia sem registro no INMET não pode virar "chuva zero" nas features: mês com
falhas sai do cálculo e janela com mês faltando fica NaN (as falhas de
ago-out/2025 faziam o trigo 2025 parecer uma seca na floração)."""
import numpy as np
import pandas as pd

import features_intrasafra as fi
from culturas import CULTURAS


def _diario(estacao, inicio, fim, sem_dado=()):
    datas = pd.date_range(inicio, fim, freq="D")
    df = pd.DataFrame({"codigo_estacao": estacao, "data": datas.strftime("%Y-%m-%d"), "precip_dia": 2.0,
                       "tmax_dia": 25.0, "tmin_dia": 10.0, "tmean_dia": 17.0})
    df.loc[datas.isin(pd.to_datetime(list(sem_dado))), ["precip_dia", "tmax_dia", "tmin_dia", "tmean_dia"]] = np.nan
    return df


def test_filtrar_meses_completos_descarta_mes_com_falhas():
    diario = _diario("A", "2025-08-01", "2025-10-31", sem_dado=pd.date_range("2025-09-01", "2025-09-15"))
    clima = pd.DataFrame({"codigo_estacao": "A", "ano": 2025, "mes": [8, 9, 10, 11], "precip": 50.0})
    ok = fi.filtrar_meses_completos(clima, diario)
    assert ok["mes"].tolist() == [8, 10]   # set com 50% dos dias sai; nov sem diário nenhum também


def test_filtrar_meses_completos_tolera_poucas_falhas():
    diario = _diario("A", "2025-09-01", "2025-09-30", sem_dado=["2025-09-10", "2025-09-11"])
    clima = pd.DataFrame({"codigo_estacao": ["A"], "ano": [2025], "mes": [9], "precip": [50.0]})
    assert len(fi.filtrar_meses_completos(clima, diario)) == 1


def _clima_mensal(meses):
    return pd.DataFrame([{"codigo_estacao": "A", "ano": a, "mes": m, "precip": 100.0,
                          "tmean": 15.0, "tmin": 2.0, "tmax": 25.0} for a, m in meses])


def test_janela_com_mes_faltando_vira_nan():
    trigo = CULTURAS["trigo"]
    todos = [(2025, m) for m in range(6, 13)]
    sem_nov = [am for am in todos if am != (2025, 11)]   # colheita = nov-dez
    feat = fi.features_por_estacao_safra(_clima_mensal(sem_nov), trigo).set_index("ano").loc[2025]
    assert feat["precip_critico_mm"] == 200.0
    assert np.isnan(feat["precip_colheita_mm"])          # antes: 100 mm (só dez), parecia seca
    assert np.isnan(feat["precip_ciclo_mm"]) and np.isnan(feat["meses_secos_ciclo"])
    completo = fi.features_por_estacao_safra(_clima_mensal(todos), trigo).set_index("ano").loc[2025]
    assert completo["precip_colheita_mm"] == 200.0 and completo["precip_ciclo_mm"] == 700.0


def test_indices_diarios_exigem_janela_quase_completa():
    trigo = CULTURAS["trigo"]   # crítica = set-out (61 dias)
    buracos = pd.date_range("2025-09-01", "2025-09-20")   # 20 de 61 dias: passava no mínimo antigo (45)
    diario = _diario("A", "2025-06-01", "2025-12-31", sem_dado=buracos)
    assert fi.features_diarias_por_estacao_safra(diario, trigo).query("ano == 2025").empty
    diario_ok = _diario("A", "2025-06-01", "2025-12-31", sem_dado=pd.date_range("2025-09-01", "2025-09-04"))
    assert len(fi.features_diarias_por_estacao_safra(diario_ok, trigo).query("ano == 2025")) == 1
