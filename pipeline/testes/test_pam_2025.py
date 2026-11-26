"""A PAM 2025 (safra 2024/25; trigo 2025) está nos CSVs limpos do SIDRA e
bate com os totais estaduais publicados pelo IBGE (API SIDRA, tabela 1612,
consultada em 2026-11-26)."""
import pandas as pd
import pytest

from culturas import get_cultura

# Quantidade produzida (t), RS, 2025 -- total estadual do IBGE.
PRODUCAO_RS_2025 = {"soja": 13_659_443, "milho": 5_288_087, "trigo": 3_429_167}


@pytest.mark.parametrize("cultura", sorted(PRODUCAO_RS_2025))
def test_pam_2025_totais_estaduais(cultura):
    df = pd.read_csv(get_cultura(cultura).path_sidra_limpo)
    assert df["ano"].max() == 2025
    total = df.loc[df["ano"] == 2025, "214"].sum()
    # soma dos municípios: tolerância para municípios com dado suprimido
    assert total == pytest.approx(PRODUCAO_RS_2025[cultura], rel=0.001)
