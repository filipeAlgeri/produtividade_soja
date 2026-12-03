"""
Contrato de dados do site: CSV do pipeline -> JSON estático (Fase 1)
=====================================================================

Lê os CSVs já versionados em `dados/` e `resultados/` (não roda nenhuma etapa
pesada do pipeline) e escreve em `site/public/data/` um JSON por peça de
informação, num formato estável que o frontend consome por `fetch` em
runtime. O schema de cada arquivo está documentado em `CONTRATO.md`, ao lado
deste script.

Reaproveita `pipeline/culturas.py` e `pipeline/caminhos.py` como fonte única
de verdade para a lista de culturas, a convenção de nomes de coluna do SIDRA
e os caminhos de `dados/`/`resultados/` -- evita duplicar essas convenções
aqui e as duas partes não podem divergir silenciosamente.

Uso:
    python build_dados.py

Depende de: pandas (nenhuma outra dependência do pipeline -- o build da
Cloudflare só tem pandas/numpy pré-instalados, sem `requests`). `requests`
só é importado dentro de carregar_malha_municipios(), sob demanda, e só
entra em jogo se o cache do GeoJSON ainda não existir -- como o cache fica
versionado em dados/aux/, um clone normal do repo nunca precisa dele.
"""

import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "pipeline"))

from culturas import CULTURAS, RENOMEAR_SIDRA               # noqa: E402
from caminhos import DIR_AUX, DIR_CLIMA, DIR_SINTESE         # noqa: E402
from cobertura_clima import FRACAO_MIN_DIAS, filtrar_meses_completos  # noqa: E402

DIR_SAIDA = Path(__file__).resolve().parent / "public" / "data"
VERSAO_CONTRATO = "1.5.0"  # 1.1.0: backtest.calibracao; 1.2.0: backtest.conferencia_conab; 1.3.0: nowcast;
                           # 1.4.0: provisorio/<c>.json, meta.ano_fim_modelo, backtest.conferencia,
                           #        previsões só de anos sem dado da PAM;
                           # 1.5.0: meta.ano_fim_modelo_cultura, conferencia.treino = treino real do modelo

# Malha municipal do RS (mapa coroplético) -- IBGE Malhas Territoriais, a
# mesma fonte pública do resto do projeto. "qualidade=minima" já simplifica a
# geometria o bastante para o site (497 municípios, ~230 KB / ~55 KB gzip);
# cacheada em dados/aux/ e só baixada de novo se o cache não existir (mesmo
# padrão do ZIP anual do INMET em pipeline/coleta_inmet_rs.py).
URL_MALHA_RS = (
    "https://servicodados.ibge.gov.br/api/v3/malhas/estados/43"
    "?intrarregiao=municipio&formato=application/vnd.geo+json&qualidade=minima"
)
PATH_MALHA_RS = DIR_AUX / "malha_municipios_rs.geojson"

CULTURAS_ORDEM = ["soja", "milho", "trigo"]

# Campos climáticos intra-safra incluídos na série municipal de cada cultura
# (dependem do perfil -- verão tem déficit hídrico/dias de calor, inverno tem
# geada). Vêm de dados/painel/painel_<cultura>_clima_features.csv; os nomes já
# são os do painel, sem necessidade de renomear.
CAMPOS_CLIMA_VERAO = [
    "precip_critico_mm", "temp_max_critico_c",
    "dias_secos_critico_d", "dias_calor_critico_d", "precip_ciclo_anom_mm",
]
CAMPOS_CLIMA_INVERNO = [
    "precip_critico_mm", "temp_max_critico_c",
    "dias_geada_critico_d", "precip_ciclo_anom_mm",
]


# ----------------------------------------------------------------------------
# Utilidades: tipos nativos p/ JSON, deflator, escrita com relatório de tamanho
# ----------------------------------------------------------------------------

def _nativo(valor):
    """numpy.int64/float64 -> int/float nativos; NaN -> None (JSON não tem NaN)."""
    if isinstance(valor, np.integer):
        return int(valor)
    if isinstance(valor, (np.floating, float)):
        v = float(valor)
        return None if np.isnan(v) else v
    return valor


def registros(df: pd.DataFrame) -> list:
    """DataFrame -> list[dict] pronta para JSON (sem numpy/NaN)."""
    return [{k: _nativo(v) for k, v in linha.items()} for linha in df.to_dict("records")]


def carregar_ipca() -> pd.Series:
    ipca = pd.read_csv(DIR_AUX / "ipca_anual.csv")
    return ipca.set_index("ano")["ipca_idx"]


def deflacionar(nominal: pd.Series, ipca: pd.Series) -> pd.Series:
    """
    Mesma regra de pipeline/features_intrasafra.py:preco_real -- deflaciona
    para R$ do ÚLTIMO ANO DA PRÓPRIA SÉRIE `nominal` (não um ano-base fixo
    nem o ano corrente): para a série estadual, hoje isso é 2023 (o último
    ano com produção fechada pelo SIDRA), então valor_real == valor_nominal
    em 2023. Mantém a mesma convenção usada no restante do pipeline.
    """
    idx = ipca.reindex(nominal.index).dropna()
    base = idx.iloc[-1]
    return (nominal.reindex(idx.index) * (base / idx)).reindex(nominal.index)


def escrever(caminho: Path, dado) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    bruto = json.dumps(dado, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    caminho.write_bytes(bruto)
    kb = len(bruto) / 1024
    kb_gzip = len(gzip.compress(bruto)) / 1024
    print(f"  {caminho.relative_to(DIR_SAIDA.parent.parent)}: {kb:,.0f} KB ({kb_gzip:,.0f} KB gzip)")


# ----------------------------------------------------------------------------
# Peças do contrato
# ----------------------------------------------------------------------------

def montar_meta(anos_por_cultura: dict) -> dict:
    todos_anos = [a for anos in anos_por_cultura.values() for a in anos]
    return {
        "versao_contrato": VERSAO_CONTRATO,
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "culturas": CULTURAS_ORDEM,
        "anos_historico": {"min": int(min(todos_anos)), "max": int(max(todos_anos))},
        "ano_fim_modelo": ano_fim_modelo(),
        "ano_fim_modelo_cultura": {s: ano_fim_modelo(s) for s in CULTURAS_ORDEM},
        "fontes": [
            "IBGE/SIDRA, tabela 1612 (Produção Agrícola Municipal)",
            "INMET, dados históricos por estação",
            "NOAA/CPC (índice ONI)",
            "IBGE/SIDRA, tabela 1737 (IPCA, deflator)",
        ],
    }


def montar_municipios() -> pd.DataFrame:
    pareamento = pd.read_csv(DIR_CLIMA / "pareamento_municipio_estacao.csv")
    municipios = (
        pareamento[["codigo_ibge", "municipio"]]
        .drop_duplicates()
        .rename(columns={"codigo_ibge": "codigo", "municipio": "nome"})
        .sort_values("nome")
    )
    return municipios


def montar_estadual(cultura, ipca: pd.Series) -> pd.DataFrame:
    df = pd.read_csv(cultura.path_sidra_limpo).rename(columns=RENOMEAR_SIDRA)
    df = df[pd.to_numeric(df["ano"], errors="coerce").notna()].copy()
    df["ano"] = df["ano"].astype(int)

    g = df.groupby("ano").agg(
        area_plantada_ha=("area_plantada_ha", "sum"),
        area_colhida_ha=("area_colhida_ha", "sum"),
        producao_t=("quantidade_produzida_t", "sum"),
        valor_producao_nominal_mil_rs=("valor_producao_mil_r", "sum"),
    )
    g["rendimento_kg_ha"] = np.where(
        g["area_colhida_ha"] > 0, g["producao_t"] * 1000 / g["area_colhida_ha"], np.nan
    )
    g["preco_implicito_nominal_rs_t"] = np.where(
        g["producao_t"] > 0, g["valor_producao_nominal_mil_rs"] * 1000 / g["producao_t"], np.nan
    )
    g["valor_producao_real_mil_rs"] = deflacionar(g["valor_producao_nominal_mil_rs"], ipca)
    g["preco_implicito_real_rs_t"] = deflacionar(g["preco_implicito_nominal_rs_t"], ipca)

    g = g.round({
        "area_plantada_ha": 0, "area_colhida_ha": 0, "producao_t": 0,
        "rendimento_kg_ha": 1,
        "valor_producao_nominal_mil_rs": 1, "valor_producao_real_mil_rs": 1,
        "preco_implicito_nominal_rs_t": 2, "preco_implicito_real_rs_t": 2,
    })
    return g.reset_index()


def montar_serie_municipal(cultura, ipca: pd.Series) -> pd.DataFrame:
    """Série anual por município: produção (SIDRA) + clima intra-safra da cultura."""
    df = pd.read_csv(cultura.path_sidra_limpo).rename(columns=RENOMEAR_SIDRA)
    df = df[pd.to_numeric(df["ano"], errors="coerce").notna()].copy()
    df["ano"] = df["ano"].astype(int)
    df = df.rename(columns={"codigo_municipio": "codigo",
                             "quantidade_produzida_t": "producao_t",
                             "valor_producao_mil_r": "valor_producao_nominal_mil_rs"})[[
        "codigo", "ano", "area_plantada_ha", "area_colhida_ha",
        "producao_t", "rendimento_kg_ha", "valor_producao_nominal_mil_rs",
    ]]

    fator_deflator = (deflacionar(pd.Series(1.0, index=ipca.index), ipca)).rename("fator")
    df = df.merge(fator_deflator, left_on="ano", right_index=True, how="left")
    df["valor_producao_real_mil_rs"] = (df["valor_producao_nominal_mil_rs"] * df["fator"]).round(1)
    df = df.drop(columns="fator")

    # Clima intra-safra específico da cultura (perfil verão x inverno).
    campos_clima = CAMPOS_CLIMA_INVERNO if cultura.perfil == "inverno" else CAMPOS_CLIMA_VERAO
    try:
        clima = pd.read_csv(cultura.path_painel_features)[
            ["codigo_municipio", "ano"] + campos_clima
        ].rename(columns={"codigo_municipio": "codigo"})
        df = df.merge(clima, on=["codigo", "ano"], how="left")
    except FileNotFoundError:
        pass  # painel de features ainda não gerado para esta cultura

    return df.round(1)


# Fração mínima de dias com dado válido para uma estação entrar na média
# estadual de um ano. Dia sem dado somaria zero de chuva: em 2025 as falhas de
# ago-out e as estações novas (B8xx, que começaram no meio do ano) derrubavam a
# média de ~1.570 mm para ~900 mm.
FRACAO_MIN_DIAS_CLIMA = FRACAO_MIN_DIAS  # 0,9 -- a mesma regra do pipeline (cobertura_clima.py)


def serie_anual_clima(diario: pd.DataFrame) -> list:
    """Precipitação total e temperatura média do estado, por ano.

    Recebe o diário por estação (colunas data, codigo_estacao, precip_dia,
    tmean_dia; dia com poucas horas válidas já vem NaN da coleta). Para cada
    variável, só entram as estações com dado em >= FRACAO_MIN_DIAS_CLIMA dos
    dias do ano; o estado é a média entre elas. Se a última data do arquivo não
    for 31/12, o último ano é "parcial": os dias de referência vão de 1/1 até
    essa data, e o total de chuva cobre só esse trecho (não é comparável a um
    ano cheio -- o frontend o marca como tal)."""
    df = diario.copy()
    df["data"] = pd.to_datetime(df["data"])
    df["ano"] = df["data"].dt.year
    ultima = df["data"].max()
    ano_parcial = ultima.year if (ultima.month, ultima.day) != (12, 31) else None

    def dias_no_periodo(ano):
        fim = ultima if ano == ano_parcial else pd.Timestamp(ano, 12, 31)
        return (fim - pd.Timestamp(ano, 1, 1)).days + 1

    por_estacao = df.groupby(["ano", "codigo_estacao"]).agg(
        precip=("precip_dia", "sum"), n_precip=("precip_dia", "count"),
        temp=("tmean_dia", "mean"), n_temp=("tmean_dia", "count"),
    ).reset_index()
    minimo = por_estacao["ano"].map(dias_no_periodo) * FRACAO_MIN_DIAS_CLIMA
    ok_precip = por_estacao[por_estacao["n_precip"] >= minimo]
    ok_temp = por_estacao[por_estacao["n_temp"] >= minimo]

    precip = ok_precip.groupby("ano").agg(precip_total_mm=("precip", "mean"),
                                          n_estacoes=("codigo_estacao", "size"))
    temp = ok_temp.groupby("ano")["temp"].mean().rename("temp_media_c")
    anual = precip.join(temp, how="left").reset_index()

    saida = []
    for linha in anual.itertuples(index=False):
        reg = {
            "ano": int(linha.ano),
            "precip_total_mm": round(float(linha.precip_total_mm), 1),
            "temp_media_c": None if pd.isna(linha.temp_media_c) else round(float(linha.temp_media_c), 1),
            "n_estacoes": int(linha.n_estacoes),
            "parcial": bool(linha.ano == ano_parcial),
        }
        if reg["parcial"]:
            reg["ate"] = ultima.strftime("%Y-%m-%d")
        saida.append(reg)
    return saida


def montar_clima_estadual() -> dict:
    ANO_INICIO_CLIMATOLOGIA = 2012

    mensal = pd.read_csv(DIR_CLIMA / "inmet_rs_mensal.csv")
    col_precip_m = next(c for c in mensal.columns if "PRECIPITA" in c.upper())
    col_temp_m = next(c for c in mensal.columns if "mean" in c.lower())
    mensal = mensal.rename(columns={col_precip_m: "precip_mm", col_temp_m: "temp_media_c"})
    mensal["ano"] = mensal["ano_mes"].str[:4].astype(int)
    mensal["mes"] = mensal["ano_mes"].str[5:7].astype(int)
    mensal = mensal[mensal["ano"] >= ANO_INICIO_CLIMATOLOGIA]

    diario = pd.read_csv(DIR_CLIMA / "inmet_rs_diario.csv",
                         usecols=["data", "codigo_estacao", "precip_dia", "tmean_dia"])
    diario = diario[diario["data"].str[:4].astype(int) >= ANO_INICIO_CLIMATOLOGIA]

    # Mês-estação com falhas sai da climatologia: a soma horária do mensal conta
    # hora sem registro como zero (sem o filtro, a climatologia ficava 10-30%
    # abaixo e contradizia a série anual). Mesma regra do pipeline.
    mensal = filtrar_meses_completos(mensal, diario)

    # NÃO usar inmet_rs_anual_estadual.csv aqui: aquele arquivo SOMA a chuva de
    # todas as estações do ano (cresce de ~400mm em 2000, com 1 estação, a
    # ~86.000mm em 2023, com 45 -- é um artefato do número de estações, não
    # clima). A climatologia promedia por estação-mês -> estado; a série anual
    # (serie_anual_clima, a partir do diário) promedia estação-ano -> estado só
    # com estações de ano completo. As duas usam o mesmo corte de ano (painel
    # de estações mais estável a partir daqui).
    por_estacao_mes = mensal.groupby(["codigo_estacao", "mes"])[["precip_mm", "temp_media_c"]].mean()
    climatologia = por_estacao_mes.groupby("mes").agg(
        precip_mm_p10=("precip_mm", lambda s: s.quantile(0.10)),
        precip_mm_mediana=("precip_mm", "median"),
        precip_mm_p90=("precip_mm", lambda s: s.quantile(0.90)),
        temp_media_c=("temp_media_c", "mean"),
    ).round(1).reset_index()

    return {
        "serie_anual": serie_anual_clima(diario),
        "climatologia_mensal": registros(climatologia),
        "ano_inicio_climatologia": ANO_INICIO_CLIMATOLOGIA,
    }


# Anos usados para medir a diferença sistemática de nível SIDRA x CONAB (a CONAB
# divide pela área plantada; o SIDRA, pela colhida, entre outras diferenças).
JANELA_RAZAO_CONAB = 10


# Mês (do ano da safra, padrão SIDRA) em que a colheita começa no RS. Um
# levantamento do LSPA feito ANTES disso é previsão do IBGE, não resultado: o
# de janeiro já estima a safra do ano, inclusive o trigo que nem foi plantado.
MES_INICIO_COLHEITA = {"soja": 2, "milho": 2, "trigo": 10}


def montar_provisorio(lspa: pd.DataFrame, ultimo_ano_pam: int, mes_inicio_colheita: int = 1) -> list[dict]:
    """Safra(s) que a PAM ainda não tem, pela estimativa mais recente do LSPA
    (IBGE): um registro por ano > ultimo_ano_pam, do último levantamento desse
    ano. Some sozinho quando a PAM do ano é publicada. `colheita_iniciada` diz
    se o levantamento é de quando a colheita já tinha começado -- só esses
    entram nos números "da safra" e na conferência das previsões."""
    if lspa.empty:
        return []
    recentes = (lspa[lspa["ano"] > ultimo_ano_pam].sort_values("levantamento")
                .groupby("ano").tail(1).sort_values("ano"))
    return [{
        "fonte": "IBGE/LSPA",
        "levantamento": f"{int(r.levantamento) // 100}-{int(r.levantamento) % 100:02d}",
        "ano": int(r.ano),
        "colheita_iniciada": bool((int(r.levantamento) // 100, int(r.levantamento) % 100)
                                  >= (int(r.ano), mes_inicio_colheita)),
        **{c: round(float(getattr(r, c)), 1) for c in
           ("area_plantada_ha", "area_colhida_ha", "producao_t", "rendimento_kg_ha")},
    } for r in recentes.itertuples()]


def filtrar_previsoes(df: pd.DataFrame, ultimo_ano_pam: int) -> pd.DataFrame:
    """Previsão só para ano sem dado oficial: um ano observado e previsto ao
    mesmo tempo duplicava o ano no gráfico de previsão (e o quebrava)."""
    return df[df["ano"] > ultimo_ano_pam].reset_index(drop=True)


def montar_conferencia(prev_estadual: pd.DataFrame, pam: pd.Series, lspa_prov: list[dict],
                       conab: pd.Series | None, razao_conab: float | None,
                       ultimo_ano_treino: int) -> list[dict]:
    """Previsões feitas sem ver o resultado (ano > ultimo_ano_treino), contra a
    melhor fonte de cada ano: PAM (oficial) > LSPA (IBGE, provisória; mesma
    escala da PAM) > CONAB (levada à escala da PAM pela razão SIDRA/CONAB).
    Recebe as previsões ANTES de filtrar_previsoes -- é ali que estão os anos
    que a PAM já cobre. Com a coluna `treino` (projeções de retreinos
    anteriores, vintages/), cada safra usa a previsão MAIS RECENTE feita sem
    ter visto o resultado (treino < ano)."""
    # estimativa feita antes da colheita é previsão do IBGE, não "colhido"
    prov = {p["ano"]: p["rendimento_kg_ha"] for p in lspa_prov if p.get("colheita_iniciada", True)}
    prev = prev_estadual.copy()
    if "treino" not in prev:
        prev["treino"] = ultimo_ano_treino
    prev = prev[prev["ano"] > prev["treino"]].sort_values(["ano", "treino"]).groupby("ano").tail(1)
    linhas = []
    for _, p in prev.iterrows():
        ano = int(p["ano"])
        if ano <= ultimo_ano_treino:
            continue
        if ano in pam.index and pd.notna(pam.loc[ano]):
            fonte, obs = "PAM", float(pam.loc[ano])
        elif ano in prov:
            fonte, obs = "LSPA", float(prov[ano])
        elif conab is not None and razao_conab and ano in conab.index:
            fonte, obs = "CONAB", float(conab.loc[ano]) * razao_conab
        else:
            continue
        p10, p50, p90 = (float(p[f"rend_ponderado_{q}"]) for q in ("p10", "p50", "p90"))
        linhas.append({
            "ano": ano, "fonte": fonte, "observado_kg_ha": round(obs, 1),
            "treino": int(p["treino_modelo"] if pd.notna(p.get("treino_modelo")) else p["treino"]),
            "p10": round(p10, 1), "p50": round(p50, 1), "p90": round(p90, 1),
            "dentro_p10_p90": bool(p10 <= obs <= p90),
            "erro_p50_pct": round(100 * (p50 - obs) / obs, 1),
        })
    return linhas


def horizonte_projecao(dir_proj: Path) -> int:
    """Ano anterior ao primeiro projetado = último ano com dado oficial quando a
    projeção foi feita. É a chave dos retreinos (vintages/treino_<ano>/) e o
    critério de "previsão feita sem ver o resultado"."""
    return int(pd.read_csv(dir_proj / "projecao_estadual.csv")["ano"].min()) - 1


def _treino_real(dir_proj: Path) -> int:
    """Último ano que o modelo de rendimento viu (treino.json, gravado por
    projecao_clima.py); sem o arquivo, o horizonte da projeção."""
    arq = dir_proj / "treino.json"
    if arq.exists():
        return int(json.loads(arq.read_text())["ultimo_ano_treino"])
    return horizonte_projecao(dir_proj)


def ano_fim_modelo(slug: str | None = None) -> int:
    """Último ano de treino do modelo de rendimento de uma cultura (ou o menor
    entre as culturas). Pode ficar atrás do horizonte da projeção: o trigo 2025
    saiu do treino por falta de clima completo do INMET, mas a projeção parte
    de 2025 (área e ano oficiais) -- projeta 2026 com o modelo treinado até 2024."""
    if slug is not None:
        return _treino_real(CULTURAS[slug].dir_projecao)
    return min(_treino_real(CULTURAS[s].dir_projecao) for s in CULTURAS_ORDEM)


def _conab_e_razao(cultura, estadual: pd.DataFrame) -> tuple[pd.Series | None, float | None]:
    """Série de rendimento da CONAB e a razão média SIDRA/CONAB (últimos
    JANELA_RAZAO_CONAB anos com as duas fontes); (None, None) se não houver."""
    try:
        conab = pd.read_csv(cultura.path_conab).set_index("ano")["rendimento_kg_ha"].dropna()
    except (FileNotFoundError, KeyError):
        return None, None
    sidra = estadual.set_index("ano")["rendimento_kg_ha"].dropna()
    comuns = sorted(sidra.index.intersection(conab.index))[-JANELA_RAZAO_CONAB:]
    if len(comuns) < 5:
        return conab, None
    return conab, float((sidra.loc[comuns] / conab.loc[comuns]).mean())


def montar_conferencia_conab(cultura, estadual: pd.DataFrame, prev_estadual: pd.DataFrame) -> dict | None:
    """Previsões que JÁ dá para conferir: safras que o modelo projetou sem ter
    visto (ano > último ano do SIDRA) e que a CONAB já estimou. O rendimento da
    CONAB é levado à escala do SIDRA pela razão média SIDRA/CONAB dos últimos
    JANELA_RAZAO_CONAB anos com as duas fontes. Não é o dado oficial do SIDRA
    (que sai ~1 ano depois), mas é a melhor conferência disponível antes dele."""
    try:
        conab = pd.read_csv(cultura.path_conab).set_index("ano")["rendimento_kg_ha"].dropna()
    except (FileNotFoundError, KeyError):
        return None
    sidra = estadual.set_index("ano")["rendimento_kg_ha"].dropna()
    comuns = sidra.index.intersection(conab.index)
    if len(comuns) < 5:
        return None
    comuns = sorted(comuns)[-JANELA_RAZAO_CONAB:]
    razao = float((sidra.loc[comuns] / conab.loc[comuns]).mean())
    ultimo_sidra = int(sidra.index.max())
    linhas = []
    for _, p in prev_estadual.iterrows():
        ano = int(p["ano"])
        if ano <= ultimo_sidra or ano not in conab.index:
            continue
        equiv = float(conab.loc[ano]) * razao
        linhas.append({
            "ano": ano,
            "conab_kg_ha": round(float(conab.loc[ano]), 1),
            "equivalente_sidra_kg_ha": round(equiv, 1),
            "p10": round(float(p["rend_ponderado_p10"]), 1),
            "p50": round(float(p["rend_ponderado_p50"]), 1),
            "p90": round(float(p["rend_ponderado_p90"]), 1),
            "dentro_p10_p90": bool(p["rend_ponderado_p10"] <= equiv <= p["rend_ponderado_p90"]),
            "erro_p50_pct": round(100 * (float(p["rend_ponderado_p50"]) - equiv) / equiv, 1),
        })
    if not linhas:
        return None
    return {"razao_sidra_conab": round(razao, 3), "anos_razao": [int(a) for a in comuns], "por_ano": linhas}


def montar_nowcast(cultura) -> dict | None:
    """Previsão durante a safra (pipeline/nowcast.py), se houver: estadual,
    municipal, data de corte e o ganho medido no backtest (nowcast x clima
    sorteado, no mesmo dia do calendário em safras passadas)."""
    dir_proj = cultura.dir_projecao
    p_est, p_mun = dir_proj / "nowcast_estadual.csv", dir_proj / "nowcast_municipio.csv"
    if not p_est.exists():
        return None
    est = pd.read_csv(p_est)
    mun = pd.read_csv(p_mun).rename(columns={"codigo_municipio": "codigo"})
    saida = {
        "corte": str(est["corte"].iloc[0]),
        "fracao_observada": float(est["fracao_observada"].iloc[0]),
        "modo": str(est["modo"].iloc[0]) if "modo" in est else None,
        "estadual": registros(est.drop(columns=["corte", "fracao_observada", "modo"], errors="ignore").round(3)),
        "municipal": registros(mun.drop(columns=["corte"], errors="ignore").round(1)),
    }
    p_bt = dir_proj / "nowcast_backtest.csv"
    bt = pd.read_csv(p_bt) if p_bt.exists() else None
    # O ganho do backtest só vale para o MESMO ponto do calendário: um backtest
    # com corte em 28/02 não descreve uma previsão publicada com corte em 15/01.
    if bt is not None and str(bt.loc[bt["metodo"] == "nowcast", "corte"].iloc[0])[5:] != saida["corte"][5:]:
        print(f"  (nowcast {cultura.slug}: backtest com outro corte -- ganho não publicado; "
              f"rode nowcast.py --backtest de novo)")
        bt = None
    if bt is not None:
        saida["backtest"] = {
            "corte_mes_dia": str(bt.loc[bt["metodo"] == "nowcast", "corte"].iloc[0])[5:],
            "por_metodo": registros(bt.groupby("metodo").agg(
                anos=("ano_teste", "count"),
                erro_abs_p50_pct=("erro_p50_pct", lambda x: x.abs().mean()),
                cobertura=("dentro_p10_p90", "mean"),
                crps_rel_pct=("crps_rel_%", "mean"),
            ).round(3).reset_index()),
        }
    return saida


def montar_previsoes(cultura, estadual_sidra: pd.DataFrame | None = None,
                     provisorio: list[dict] | None = None) -> dict:
    dir_proj = cultura.dir_projecao

    # 1 casa para kg/ha, ha e t; a chance de quebra é uma fração (0-1) e
    # precisa de 3 -- com 1 casa, 0,28 virava 0,3 e o site mostrava 30%
    casas = lambda df: df.round({c: 3 if c == "prob_quebra_20" else 1 for c in df.columns})
    estadual = casas(pd.read_csv(dir_proj / "projecao_estadual.csv"))
    municipal = casas(pd.read_csv(dir_proj / "projecao_municipio.csv")
                      .rename(columns={"codigo_municipio": "codigo"}))

    bt_muni = pd.read_csv(dir_proj / "backtest_municipal.csv")
    rendimento_por_metodo = (
        bt_muni.groupby("metodo")[["rmse", "mae", "vies"]].mean().round(1).reset_index()
    )

    bt_estadual = pd.read_csv(dir_proj / "backtest_estadual.csv")
    producao_estadual_por_ano = bt_estadual[["ano_teste", "metodo", "erro_pct"]].round(2).rename(
        columns={"ano_teste": "ano"}
    )

    bt_area = pd.read_csv(dir_proj / "backtest_area.csv")
    area_por_metodo = (
        bt_area.groupby("metodo")[["mape_%", "erro_estadual_%"]].mean().round(2)
        .rename(columns={"mape_%": "mape_pct", "erro_estadual_%": "erro_estadual_pct"})
        .reset_index()
    )

    backtest = {
        "rendimento_por_metodo": registros(rendimento_por_metodo),
        "producao_estadual_por_ano": registros(producao_estadual_por_ano),
        "area_por_metodo": registros(area_por_metodo),
    }

    # Calibração da faixa P10–P90 (backtest probabilístico) -- opcional: só
    # existe depois de rodar a versão do pipeline que gera o CSV.
    path_prob = dir_proj / "backtest_probabilistico.csv"
    if path_prob.exists():
        prob = pd.read_csv(path_prob)
        backtest["calibracao"] = {
            var: {
                "anos_testados": int(len(g)),
                "anos_dentro_da_faixa": int(g["dentro_p10_p90"].sum()),
                "ano_inicio": int(g["ano_teste"].min()),
                "ano_fim": int(g["ano_teste"].max()),
                # fração média de municípios cujo colhido caiu na faixa municipal
                # (só existe para o rendimento; None nas versões antigas do CSV)
                "cobertura_municipal_media": (
                    round(float(g["cobertura_municipal"].mean()), 3)
                    if "cobertura_municipal" in g and g["cobertura_municipal"].notna().any() else None
                ),
                "por_ano": registros(
                    g[["ano_teste", "p10", "p50", "p90", "obs", "dentro_p10_p90"]]
                    .rename(columns={"ano_teste": "ano"}).round(1)
                ),
            }
            for var, g in prob.groupby("variavel")
        }

    if estadual_sidra is not None:
        conf = montar_conferencia_conab(cultura, estadual_sidra, estadual)
        if conf:
            backtest["conferencia_conab"] = conf
        conab, razao = _conab_e_razao(cultura, estadual_sidra)
        pam = estadual_sidra.set_index("ano")["rendimento_kg_ha"]
        # previsões de retreinos anteriores (vintages/treino_<ano>/) também
        # entram: a safra 2024/25 só foi prevista "às cegas" pelo modelo
        # treinado até 2023/24
        # treino = horizonte (chave e critério de "sem ver o resultado");
        # treino_modelo = último ano que o modelo de rendimento viu (exibido)
        previstas = [estadual.assign(treino=horizonte_projecao(dir_proj), treino_modelo=_treino_real(dir_proj))]
        for arq in sorted((dir_proj / "vintages").glob("treino_*/projecao_estadual.csv")):
            previstas.append(pd.read_csv(arq).round(1).assign(
                treino=int(arq.parent.name.split("_")[1]), treino_modelo=_treino_real(arq.parent)))
        previstas = pd.concat(previstas, ignore_index=True)
        conferencia = montar_conferencia(previstas, pam, provisorio or [], conab, razao,
                                         int(previstas["treino"].min()))
        if conferencia:
            backtest["conferencia"] = conferencia
        # só depois da conferência: ela precisa das previsões dos anos que a PAM já cobre
        ultimo_pam = int(estadual_sidra["ano"].max())
        estadual = filtrar_previsoes(estadual, ultimo_pam)
        municipal = filtrar_previsoes(municipal, ultimo_pam)

    saida = {
        "estadual": registros(estadual),
        "municipal": registros(municipal),
        "backtest": backtest,
    }
    nc = montar_nowcast(cultura)
    if nc and estadual_sidra is not None:
        ultimo_pam = int(estadual_sidra["ano"].max())
        nc["estadual"] = [d for d in nc["estadual"] if d["ano"] > ultimo_pam]
        nc["municipal"] = [d for d in nc["municipal"] if d["ano"] > ultimo_pam]
    if nc and nc["estadual"]:
        saida["nowcast"] = nc
    return saida


def montar_validacao() -> dict:
    """Resumo da validação cruzada SIDRA x {Emater, CONAB} por cultura (ver
    pipeline/validacao_emater.py e validacao_conab.py) -- só resume os CSVs já
    gerados por esses scripts, não recalcula nada. Cultura/fonte sem CSV ainda
    gerado fica de fora (nem toda cultura tem Emater ou CONAB preenchidos)."""
    NOMES_FONTE = {"emater": "Emater-RS/Ascar", "conab": "CONAB"}
    resultado = {}
    for slug in CULTURAS_ORDEM:
        cultura = CULTURAS[slug]
        fontes = {}
        for chave, nome_arquivo in [("emater", "sidra_vs_emater.csv"), ("conab", "sidra_vs_conab.csv")]:
            path = cultura.dir_validacao / nome_arquivo
            if not path.exists():
                continue
            df = pd.read_csv(path)
            if df.empty:
                continue
            fontes[chave] = {
                "nome": NOMES_FONTE[chave],
                "ano_min": int(df["ano"].min()),
                "ano_max": int(df["ano"].max()),
                "n_anos": int(df["ano"].nunique()),
                "divergencia_media_abs_pct": round(float(df["divergencia_%"].abs().mean()), 1),
                "n_alertas": int(df["alerta"].sum()),
            }
        if fontes:
            resultado[slug] = fontes
    return resultado


def carregar_malha_municipios() -> dict:
    """GeoJSON dos municípios do RS (IBGE Malhas Territoriais), para o mapa
    coroplético. Usa o cache em PATH_MALHA_RS se existir; senão baixa e salva
    lá (mesmo padrão de baixar_zip_ano em pipeline/coleta_inmet_rs.py). Import
    de `requests` fica aqui dentro (não no topo do módulo) porque só é
    necessário nesse caminho sem cache -- o build da Cloudflare não tem
    `requests` instalado, só pandas/numpy."""
    if PATH_MALHA_RS.exists():
        return json.loads(PATH_MALHA_RS.read_text())

    import requests
    resp = requests.get(URL_MALHA_RS, timeout=60)
    resp.raise_for_status()
    malha = resp.json()
    PATH_MALHA_RS.parent.mkdir(parents=True, exist_ok=True)
    PATH_MALHA_RS.write_text(json.dumps(malha, ensure_ascii=False, separators=(",", ":")))
    return malha


def montar_sintese(dir_sintese: Path) -> dict:
    return {
        "area_estadual": registros(pd.read_csv(dir_sintese / "area_estadual.csv").round(3)),
        "comparativo_culturas": registros(pd.read_csv(dir_sintese / "comparativo_culturas.csv")),
        "competicao_verao": registros(pd.read_csv(dir_sintese / "competicao_verao.csv").round(2)),
        "drivers_clima": registros(pd.read_csv(dir_sintese / "drivers_clima.csv")),
    }


# ----------------------------------------------------------------------------
# Orquestração
# ----------------------------------------------------------------------------

def main() -> None:
    print(f"Gerando dados do site em {DIR_SAIDA}/ ...\n")
    ipca = carregar_ipca()

    anos_por_cultura = {}
    for slug in CULTURAS_ORDEM:
        cultura = CULTURAS[slug]

        estadual = montar_estadual(cultura, ipca)
        anos_por_cultura[slug] = estadual["ano"].tolist()
        escrever(DIR_SAIDA / "estadual" / f"{slug}.json", registros(estadual))

        serie = montar_serie_municipal(cultura, ipca)
        escrever(DIR_SAIDA / "serie" / f"{slug}.json", registros(serie))

        lspa_path = Path(cultura.path_lspa)
        lspa = pd.read_csv(lspa_path) if lspa_path.exists() else pd.DataFrame(columns=["ano", "levantamento"])
        provisorio = montar_provisorio(lspa, int(estadual["ano"].max()), MES_INICIO_COLHEITA[slug])
        escrever(DIR_SAIDA / "provisorio" / f"{slug}.json", {"anos": provisorio})

        previsoes = montar_previsoes(cultura, estadual, provisorio)
        escrever(DIR_SAIDA / "previsoes" / f"{slug}.json", previsoes)

    escrever(DIR_SAIDA / "meta.json", montar_meta(anos_por_cultura))
    escrever(DIR_SAIDA / "municipios.json", registros(montar_municipios()))
    escrever(DIR_SAIDA / "clima" / "estadual.json", montar_clima_estadual())
    escrever(DIR_SAIDA / "geo" / "municipios_rs.geojson", carregar_malha_municipios())

    if DIR_SINTESE.exists() and any(DIR_SINTESE.glob("*.csv")):
        escrever(DIR_SAIDA / "sintese.json", montar_sintese(DIR_SINTESE))

    validacao = montar_validacao()
    if validacao:
        escrever(DIR_SAIDA / "validacao.json", validacao)

    print("\nOK.")


if __name__ == "__main__":
    main()
