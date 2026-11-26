"""Antes de um retreino sobrescrever a projeção, a anterior é arquivada --
é ela que permite conferir depois o que o modelo previu sem ver o resultado."""
import pandas as pd

import projecao_clima as pc


def test_arquiva_projecao_anterior(tmp_path):
    pd.DataFrame({"ano": [2025, 2026], "rend_ponderado_p50": [2748.0, 2742.0]}).to_csv(
        tmp_path / "projecao_estadual.csv", index=False)
    destino = pc.arquivar_projecao_anterior(tmp_path, primeiro_ano_novo=2026)
    assert destino == tmp_path / "vintages" / "treino_2024"
    assert (destino / "projecao_estadual.csv").exists()


def test_nao_arquiva_se_e_o_mesmo_treino(tmp_path):
    pd.DataFrame({"ano": [2026], "rend_ponderado_p50": [2597.0]}).to_csv(
        tmp_path / "projecao_estadual.csv", index=False)
    assert pc.arquivar_projecao_anterior(tmp_path, primeiro_ano_novo=2026) is None
    assert not (tmp_path / "vintages").exists()
