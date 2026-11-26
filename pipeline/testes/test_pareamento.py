"""Pareamento município -> estação estável no tempo: uma estação nova (rede
do INMET ampliada em 2025) não pode "roubar" municípios de uma estação com
histórico -- o modelo compara o município consigo mesmo ao longo dos anos, e
a troca de estação deixaria o histórico de clima dele vazio."""
import pandas as pd

import parear_estacoes_municipios as pe


def _mensal(tmp_path):
    linhas = []
    for ano in range(2010, 2027):
        linhas.append(("A001", "ANTIGA", -29.0, -53.0, f"{ano}-01"))
    for ano in (2025, 2026):
        linhas.append(("B999", "NOVA", -29.01, -53.01, f"{ano}-01"))
    df = pd.DataFrame(linhas, columns=["codigo_estacao", "nome_estacao", "latitude", "longitude", "ano_mes"])
    df["PRECIPITAÇÃO TOTAL, HORÁRIO (mm)_sum"] = 100.0
    caminho = tmp_path / "mensal.csv"
    df.to_csv(caminho, index=False)
    return caminho


def test_estacao_nova_nao_e_elegivel(tmp_path):
    estacoes = pe.carregar_estacoes(str(_mensal(tmp_path)))
    assert estacoes["codigo_estacao"].tolist() == ["A001"]


def test_municipio_fica_com_a_estacao_de_historico(tmp_path):
    estacoes = pe.carregar_estacoes(str(_mensal(tmp_path)))
    mun = pd.DataFrame({"codigo_ibge": [4300001], "municipio": ["X"],
                        "lat_municipio": [-29.01], "lon_municipio": [-53.01]})
    par = pe.parear_municipios_estacoes(mun, estacoes)
    assert par["codigo_estacao"].tolist() == ["A001"]
