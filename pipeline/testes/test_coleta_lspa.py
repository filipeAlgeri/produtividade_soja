"""Coletor do LSPA (IBGE, SIDRA 6588): parse, validação e mescla -- sem rede.
As fixtures reproduzem o formato da API apisidra com os valores reais do RS
no levantamento de out/2026 (consultados em 2026-11-26)."""
import pandas as pd
import pytest

import coleta_lspa as cl

PRODUTOS = {"soja": "39443", "milho1": "39441", "milho2": "39442", "trigo": "39445"}
# variável -> código: 109 área plantada, 216 área colhida, 35 produção, 36 rendimento
OUT_2026 = {
    "soja":   {"109": "6701717", "216": "6701706", "35": "18321615", "36": "2734"},
    "milho1": {"109": "833004", "216": "832803", "35": "6436211", "36": "7728"},
    "milho2": {"109": "-", "216": "-", "35": "-", "36": "-"},
    "trigo":  {"109": "762362", "216": "758857", "35": "2008949", "36": "2647"},
}


def linhas_api(valores=OUT_2026, periodo="202610"):
    linhas = [{"D2C": "Variável (Código)", "D3C": "Mês (Código)", "D4C": "Produto (Código)", "V": "Valor"}]
    for prod, vars_ in valores.items():
        for var, v in vars_.items():
            linhas.append({"D2C": var, "D3C": periodo, "D4C": PRODUTOS[prod], "V": v})
    return linhas


def test_parse_soja_trigo_milho():
    r = cl.parse_resposta(linhas_api())
    esperado = {"soja": (2734, 6_701_706), "milho": (7728, 832_803), "trigo": (2647, 758_857)}
    for cultura, (rend, area) in esperado.items():
        linha = r[cultura].iloc[0]
        assert linha["levantamento"] == 202610 and linha["ano"] == 2026
        assert linha["rendimento_kg_ha"] == pytest.approx(rend, abs=1)
        assert linha["area_colhida_ha"] == area


def test_parse_valores_nao_numericos():
    ruim = {k: dict(v) for k, v in OUT_2026.items()}
    ruim["soja"]["35"] = "..."
    with pytest.raises(ValueError):
        cl.parse_resposta(linhas_api(ruim))
    # "-" na 2ª safra do milho é o normal no RS: aceito (OUT_2026 já tem)
    assert "milho" in cl.parse_resposta(linhas_api())


def test_parse_milho_soma_safras():
    com_2a = {k: dict(v) for k, v in OUT_2026.items()}
    com_2a["milho2"] = {"109": "10000", "216": "10000", "35": "100000", "36": "10000"}
    m = cl.parse_resposta(linhas_api(com_2a))["milho"].iloc[0]
    assert m["producao_t"] == 6_436_211 + 100_000
    assert m["area_colhida_ha"] == 832_803 + 10_000
    assert m["rendimento_kg_ha"] == pytest.approx((6_536_211 * 1000) / 842_803, abs=1)


def _linha(levantamento, rend, prod, ano=2026, baixado="2026-11-26"):
    return pd.DataFrame([{"levantamento": levantamento, "ano": ano, "area_plantada_ha": 762_362.0,
                          "area_colhida_ha": 758_857.0, "producao_t": prod,
                          "rendimento_kg_ha": rend, "baixado_em": baixado}])


def test_validar_faixa():
    with pytest.raises(ValueError):
        cl.validar(_linha(202610, 9000.0, 2_008_949.0), _linha(202609, 2647.0, 2_008_949.0).iloc[:0], "trigo")


def test_validar_aviso_variacao():
    avisos = cl.validar(_linha(202611, 1900.0, 1_440_000.0), _linha(202610, 2647.0, 2_008_949.0), "trigo")
    assert len(avisos) == 1 and "revisar" in avisos[0] and "trigo 2026" in avisos[0]


def test_mesclar_idempotente():
    hist = _linha(202610, 2647.0, 2_008_949.0, baixado="2026-11-20")
    de_novo = _linha(202610, 2647.0, 2_008_949.0, baixado="2026-11-26")  # outro dia, mesmos números
    m1 = cl.mesclar(hist, de_novo)
    m2 = cl.mesclar(m1, de_novo)
    assert len(m1) == len(m2) == 1
    assert m1.equals(hist) and m2.equals(hist)


def test_mesclar_substitui_revisao():
    hist = _linha(202610, 2647.0, 2_008_949.0, baixado="2026-11-20")
    revisado = _linha(202610, 2650.0, 2_011_000.0, baixado="2026-11-26")
    m = cl.mesclar(hist, revisado)
    assert len(m) == 1 and m.iloc[0]["rendimento_kg_ha"] == 2650.0


# --- pendências menores ---------------------------------------------------

@pytest.mark.parametrize("cultura,marcador", [("soja", "X"), ("soja", "-"), ("trigo", "X"), ("trigo", "-")])
def test_parse_marcadores_em_soja_e_trigo(cultura, marcador):
    ruim = {k: dict(v) for k, v in OUT_2026.items()}
    ruim[cultura]["36"] = marcador
    with pytest.raises(ValueError):
        cl.parse_resposta(linhas_api(ruim))


def test_parse_milho_2a_safra_parcial_gera_aviso():
    parcial = {k: dict(v) for k, v in OUT_2026.items()}
    parcial["milho2"] = {"109": "5000", "216": "-", "35": "-", "36": "-"}
    avisos = []
    m = cl.parse_resposta(linhas_api(parcial), avisos=avisos)["milho"].iloc[0]
    assert m["producao_t"] == 6_436_211          # parcial: não soma
    assert len(avisos) == 1 and "2ª safra" in avisos[0] and "revisar" in avisos[0]


def test_levantamentos_pendentes():
    periodos = [202608, 202609, 202610, 202611, 202612]
    assert cl.levantamentos_pendentes(periodos, None) == [202612]          # sem histórico: só o último
    assert cl.levantamentos_pendentes(periodos, 202610) == [202611, 202612]  # dois no mesmo mês: os dois
    assert cl.levantamentos_pendentes(periodos, 202612) == []


def _fonte(respostas):
    """Fonte falsa: levantamento -> valores (OUT_2026 por padrão), sem rede."""
    def buscar(url):
        if "periodos" in url:
            return [{"id": str(p)} for p in sorted(respostas)]
        lev = int(url.split("/p/")[1].split("/")[0])
        return linhas_api(respostas[lev], periodo=str(lev))
    return buscar


def test_coletar_duas_vezes_nao_muda_o_arquivo(tmp_path):
    fonte = _fonte({202610: OUT_2026})
    texto1, mudou1 = cl.coletar(fonte, dir_saida=tmp_path)
    antes = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    texto2, mudou2 = cl.coletar(fonte, dir_saida=tmp_path)
    assert mudou1 and not mudou2
    assert "sem mudança" in texto2
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == antes
    assert set(antes) == {"soja_rs_lspa.csv", "milho_rs_lspa.csv", "trigo_rs_lspa.csv"}


def test_coletar_busca_todos_os_levantamentos_que_faltam(tmp_path):
    cl.coletar(_fonte({202610: OUT_2026}), dir_saida=tmp_path)
    nov = {k: dict(v) for k, v in OUT_2026.items()}
    nov["trigo"]["36"] = "2700"
    texto, mudou = cl.coletar(_fonte({202610: OUT_2026, 202611: nov, 202612: nov}), dir_saida=tmp_path)
    trigo = pd.read_csv(tmp_path / "trigo_rs_lspa.csv")
    assert mudou and trigo["levantamento"].tolist() == [202610, 202611, 202612]


def test_coletar_falha_de_validacao_nao_grava_nada(tmp_path):
    ruim = {k: dict(v) for k, v in OUT_2026.items()}
    ruim["trigo"]["36"] = "9000"   # fora da faixa
    with pytest.raises(ValueError):
        cl.coletar(_fonte({202610: ruim}), dir_saida=tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_coletar_completa_cultura_atrasada(tmp_path):
    # soja e milho já têm 202610; o trigo não (edição à mão, falha parcial...)
    fonte = _fonte({202609: OUT_2026, 202610: OUT_2026})
    cl.coletar(fonte, levantamentos=[202609, 202610], dir_saida=tmp_path)
    trigo = pd.read_csv(tmp_path / "trigo_rs_lspa.csv")
    trigo[trigo["levantamento"] != 202610].to_csv(tmp_path / "trigo_rs_lspa.csv", index=False)
    texto, mudou = cl.coletar(fonte, dir_saida=tmp_path)
    assert mudou
    assert pd.read_csv(tmp_path / "trigo_rs_lspa.csv")["levantamento"].tolist() == [202609, 202610]
