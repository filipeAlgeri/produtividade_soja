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
    # retreino com o clima do INMET 2025: soja e milho treinam até 2025; o trigo
    # 2025 saiu do treino (sem clima completo), mas as três projetam a partir de 2026
    assert {c: bd.ano_fim_modelo(c) for c in bd.CULTURAS_ORDEM} == {"soja": 2025, "milho": 2025, "trigo": 2024}
    assert bd.ano_fim_modelo() == 2024
    assert {bd.horizonte_projecao(bd.CULTURAS[c].dir_projecao) for c in bd.CULTURAS_ORDEM} == {2025}


def test_conferencia_mostra_treino_real_do_modelo():
    # trigo: projeção com horizonte 2025 (chave) e modelo treinado até 2024 (exibido)
    prev = pd.concat([_proj([2025, 2026], [2748, 2742]).assign(treino=2024, treino_modelo=2024),
                      _proj([2026, 2027], [2813, 2842]).assign(treino=2025, treino_modelo=2024)])
    prov = [{"ano": 2026, "rendimento_kg_ha": 2900.0, "colheita_iniciada": True}]
    conf = bd.montar_conferencia(prev, pd.Series({2025: 2012.0}), prov, None, None, ultimo_ano_treino=2024)
    # 2026: vence a projeção mais recente (horizonte 2025), exibida com treino 2024
    assert [(c["ano"], c["p50"], c["treino"]) for c in conf] == [(2025, 2748.0, 2024), (2026, 2813.0, 2024)]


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


# --- clima: série anual só com estações-ano completas; ano corrente parcial ---

def _diario(estacao, inicio, fim, chuva=1.0, temp=20.0, sem_dado=()):
    datas = pd.date_range(inicio, fim, freq="D")
    df = pd.DataFrame({"data": datas, "codigo_estacao": estacao, "precip_dia": chuva, "tmean_dia": temp})
    falta = df["data"].isin(pd.to_datetime(list(sem_dado)))
    df.loc[falta, ["precip_dia", "tmean_dia"]] = float("nan")
    return df


def test_serie_anual_clima_descarta_estacao_com_falhas():
    buracos = pd.date_range("2025-08-01", "2025-10-31")  # ~25% do ano sem dado
    diario = pd.concat([
        _diario("A", "2025-01-01", "2025-12-31", chuva=4.0),
        _diario("B", "2025-01-01", "2025-12-31", chuva=4.0, sem_dado=buracos),
        _diario("C", "2025-06-01", "2025-12-31", chuva=4.0),  # estação nova, começou no meio do ano
    ])
    serie = bd.serie_anual_clima(diario)
    assert len(serie) == 1
    linha = serie[0]
    assert linha["ano"] == 2025 and linha["n_estacoes"] == 1 and linha["parcial"] is False
    assert linha["precip_total_mm"] == 365 * 4.0


def test_serie_anual_clima_aceita_poucas_falhas():
    poucas = pd.date_range("2024-03-01", "2024-03-20")  # 20 dias, < 10%
    diario = _diario("A", "2024-01-01", "2024-12-31", chuva=1.0, sem_dado=poucas)
    serie = bd.serie_anual_clima(diario)
    assert serie[0]["n_estacoes"] == 1


def test_serie_anual_clima_marca_ultimo_ano_incompleto_como_parcial():
    diario = pd.concat([
        _diario("A", "2025-01-01", "2026-10-31", chuva=1.0),
        _diario("B", "2025-01-01", "2026-10-31", chuva=3.0),
    ])
    serie = bd.serie_anual_clima(diario)
    por_ano = {s["ano"]: s for s in serie}
    assert por_ano[2025]["parcial"] is False and "ate" not in por_ano[2025]
    p = por_ano[2026]
    # estações completas ATÉ a última data com dado não são descartadas
    assert p["parcial"] is True and p["n_estacoes"] == 2 and p["ate"] == "2026-10-31"
    assert p["precip_total_mm"] == (304 * 1.0 + 304 * 3.0) / 2


def test_serie_anual_clima_ano_sem_estacao_completa_some():
    diario = _diario("A", "2025-01-01", "2025-12-31", sem_dado=pd.date_range("2025-01-01", "2025-06-30"))
    assert bd.serie_anual_clima(diario) == []
