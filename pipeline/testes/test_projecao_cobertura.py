"""Ano em que o clima completo cobre pouco da produção sai do modelo, mas a
projeção continua partindo do último ano com dado oficial (e da última área)."""
import numpy as np
import pandas as pd

import projecao_clima as pc


def _painel(tmp_path):
    linhas = []
    for ano in (2023, 2024, 2025):
        for mun in range(10):
            sem_clima = ano == 2025 and mun > 0   # 2025: só 1 de 10 municípios com clima
            linhas.append({"codigo_municipio": mun, "ano": ano, "216": 100.0 + ano - 2023 + mun,
                           "112": 3000.0, "214": 300.0, "precip_critico_mm": np.nan if sem_clima else 200.0})
    caminho = tmp_path / "painel.csv"
    pd.DataFrame(linhas).to_csv(caminho, index=False)
    return caminho


def test_ano_com_pouca_cobertura_sai_do_modelo(tmp_path):
    df = pc.carregar_painel(str(_painel(tmp_path)), ["precip_critico_mm"], 2000)
    assert sorted(df["ano"].unique()) == [2023, 2024]
    assert df.attrs["ultimo_ano_dado"] == 2025
    assert df.attrs["anos_descartados"] == {2025: 0.1}


def test_area_oficial_inclui_ano_sem_clima(tmp_path):
    area = pc.carregar_area_oficial(str(_painel(tmp_path)), 2000)
    assert (area["ano"] == 2025).sum() == 10
    proj = pc.projetar_area(area, [2026])
    # ancorada em 2025 (horizonte de 1 ano), não em 2024
    assert proj["area_logsd"].max() < 0.05 * np.sqrt(2)
