"""Contrato 1.4.0 do site (site/build_dados.py): safra provisória (LSPA),
previsões só de anos sem dado oficial, conferência pela melhor fonte e o
último ano de treino do modelo."""
import pandas as pd
import pytest

import build_dados as bd


def _lspa(linhas):
    return pd.DataFrame([{"levantamento": lev, "ano": ano, "area_plantada_ha": 10.0, "area_colhida_ha": 10.0,
                          "producao_t": 20.0, "rendimento_kg_ha": rend, "baixado_em": "2026-11-26"}
                         for lev, ano, rend in linhas])


LSPA = _lspa([(202610, 2026, 2734.0), (202701, 2026, 2750.0), (202701, 2027, 3100.0)])


def test_provisorio_um_por_ano_mais_recente():
    prov = bd.montar_provisorio(LSPA, ultimo_ano_pam=2025)
    assert [p["ano"] for p in prov] == [2026, 2027]
    assert prov[0]["levantamento"] == "2027-01" and prov[0]["rendimento_kg_ha"] == 2750.0
    assert prov[0]["fonte"] == "IBGE/LSPA"


def test_provisorio_some_quando_pam_chega():
    prov = bd.montar_provisorio(LSPA, ultimo_ano_pam=2026)
    assert [p["ano"] for p in prov] == [2027]


def test_provisorio_vazio():
    assert bd.montar_provisorio(LSPA.iloc[:0], ultimo_ano_pam=2025) == []


def test_filtrar_previsoes():
    df = pd.DataFrame({"ano": [2025, 2026, 2027], "x": [1, 2, 3]})
    assert bd.filtrar_previsoes(df, ultimo_ano_pam=2025)["ano"].tolist() == [2026, 2027]


def test_conferencia_prioridade():
    prev = pd.DataFrame({"ano": [2025, 2026], "rend_ponderado_p10": [1773.2, 1791.2],
                         "rend_ponderado_p50": [2747.8, 2741.7], "rend_ponderado_p90": [3134.6, 3136.8]})
    pam = pd.Series({2024: 2800.0, 2025: 2012.0})
    prov = bd.montar_provisorio(_lspa([(202610, 2026, 2734.0)]), ultimo_ano_pam=2025)
    conab = pd.Series({2025: 2342.0, 2026: 2769.0})
    conf = bd.montar_conferencia(prev, pam, prov, conab, razao_conab=0.955, ultimo_ano_treino=2024)
    assert [(c["ano"], c["fonte"], c["observado_kg_ha"]) for c in conf] == [(2025, "PAM", 2012.0), (2026, "LSPA", 2734.0)]
    assert conf[0]["erro_p50_pct"] == round(100 * (2747.8 - 2012.0) / 2012.0, 1)
    assert conf[0]["dentro_p10_p90"] is True


def test_conferencia_cai_para_conab():
    prev = pd.DataFrame({"ano": [2026], "rend_ponderado_p10": [1791.2],
                         "rend_ponderado_p50": [2741.7], "rend_ponderado_p90": [3136.8]})
    conf = bd.montar_conferencia(prev, pd.Series({2025: 2012.0}), [], pd.Series({2026: 2769.0}),
                                 razao_conab=0.955, ultimo_ano_treino=2024)
    assert conf[0]["fonte"] == "CONAB" and conf[0]["observado_kg_ha"] == pytest.approx(2769.0 * 0.955, abs=0.1)


def test_ano_fim_modelo():
    # projeções retreinadas com o clima do INMET 2025 (safra 2024/25): projetam a partir de 2026
    assert bd.ano_fim_modelo() == 2025


# --- revisão final: estimativa de janeiro (antes da colheita) não é "resultado"

def test_provisorio_marca_colheita_iniciada():
    lspa = _lspa([(202612, 2026, 2734.0), (202701, 2027, 3100.0)])
    prov = bd.montar_provisorio(lspa, ultimo_ano_pam=2025, mes_inicio_colheita=2)
    assert [(p["ano"], p["colheita_iniciada"]) for p in prov] == [(2026, True), (2027, False)]


def test_conferencia_ignora_lspa_antes_da_colheita():
    prev = pd.DataFrame({"ano": [2026, 2027], "rend_ponderado_p10": [1791.2, 1790.3],
                         "rend_ponderado_p50": [2741.7, 2755.3], "rend_ponderado_p90": [3136.8, 3161.6]})
    prov = bd.montar_provisorio(_lspa([(202612, 2026, 2734.0), (202701, 2027, 3100.0)]),
                                ultimo_ano_pam=2025, mes_inicio_colheita=2)
    conf = bd.montar_conferencia(prev, pd.Series({2025: 2012.0}), prov, None, None, ultimo_ano_treino=2024)
    assert [(c["ano"], c["fonte"]) for c in conf] == [(2026, "LSPA")]


# --- retreino: o histórico de previsões não pode sumir ---------------------

def _proj(anos, p50):
    return pd.DataFrame({"ano": anos, "rend_ponderado_p10": [p * 0.7 for p in p50],
                         "rend_ponderado_p50": p50, "rend_ponderado_p90": [p * 1.1 for p in p50]})


def test_conferencia_usa_a_previsao_mais_recente_fora_da_amostra():
    # safra 2025: só a previsão treinada até 2024 é fora da amostra;
    # safra 2026: a treinada até 2025 (mais recente) vence a de 2024
    prev = pd.concat([_proj([2025, 2026, 2027], [2748, 2742, 2755]).assign(treino=2024),
                      _proj([2026, 2027, 2028], [2597, 2644, 2623]).assign(treino=2025)])
    pam = pd.Series({2025: 2012.0})
    prov = [{"ano": 2026, "rendimento_kg_ha": 2734.0, "colheita_iniciada": True}]
    conf = bd.montar_conferencia(prev, pam, prov, None, None, ultimo_ano_treino=2024)
    assert [(c["ano"], c["p50"], c["treino"]) for c in conf] == [(2025, 2748.0, 2024), (2026, 2597.0, 2025)]


def test_prob_quebra_nao_perde_precisao():
    # a tabela de projeções era arredondada a 1 casa: 0,28 virava 0,3 (30%)
    from culturas import get_cultura
    c = get_cultura("soja")
    csv = pd.read_csv(c.dir_projecao / "projecao_estadual.csv").set_index("ano")["prob_quebra_20"]
    estadual = bd.montar_estadual(c, bd.carregar_ipca())
    saida = bd.montar_previsoes(c, estadual, [])
    for linha in saida["estadual"]:
        assert linha["prob_quebra_20"] == pytest.approx(csv.loc[linha["ano"]], abs=0.001)
