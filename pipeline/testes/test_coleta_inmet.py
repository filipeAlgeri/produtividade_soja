"""Modo --incremental do coletor do INMET: mescla anos novos sem reordenar a
série antiga (a ordem é a da coleta completa: ano, estação, data) -- senão o
diff no git mostra o arquivo inteiro como alterado."""
import pandas as pd

import coleta_inmet_rs as ci


def test_mesclar_anos_mantem_ordem_da_coleta_completa(tmp_path):
    antigo = pd.DataFrame({"data": ["2024-01-01", "2024-01-02", "2024-01-01", "2024-01-02"],
                           "codigo_estacao": ["A801", "A801", "B807", "B807"], "precip_dia": [1.0, 2.0, 3.0, 4.0]})
    caminho = tmp_path / "diario.csv"
    antigo.to_csv(caminho, index=False)
    novo = pd.DataFrame({"data": ["2025-01-01", "2025-01-01"], "codigo_estacao": ["B807", "A801"],
                         "precip_dia": [5.0, 6.0]})
    m = ci.mesclar_anos(novo, caminho, "data", 2025, 2025)
    assert m.iloc[:4].reset_index(drop=True).equals(antigo)          # série antiga intacta e na mesma ordem
    assert m.iloc[4:]["codigo_estacao"].tolist() == ["A801", "B807"]  # ano novo no fim, por estação
