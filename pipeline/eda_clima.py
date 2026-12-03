"""
Análise Exploratória (EDA) - Painel Soja + Clima RS
======================================================

Lê o painel final gerado por parear_estacoes_municipios.py
(painel_soja_clima_rs.csv) e produz:

  1. Estatísticas descritivas gerais
  2. Evolução temporal da produtividade (média anual + dispersão)
  3. Dispersão entre municípios: ranking por rendimento médio (kg/ha) e
     ranking por produção acumulada (t)
  4. Correlações entre clima e produtividade
  5. Scatter plots: rendimento x precipitação, rendimento x temperatura
  6. Scatter precipitação x temperatura (estrutura conjunta das explicativas)
  7. Climatologia mensal (precipitação e temperatura médias por mês) a partir
     dos dados mensais brutos do INMET
  8. Checagem preliminar de multicolinearidade entre as variáveis climáticas
     (relevante para a próxima etapa: regressão múltipla)

Todos os gráficos são salvos como PNG na pasta ./eda_output/, prontos para
incluir num relatório.
"""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from culturas import RENOMEAR_SIDRA, adicionar_argumento_cultura, get_cultura
from caminhos import DIR_CLIMA, DIR_EDA
from cobertura_clima import FRACAO_MIN_DIAS, filtrar_meses_completos

PATH_CLIMA_MENSAL = str(DIR_CLIMA / "inmet_rs_mensal.csv")  # saída do coleta_inmet_rs.py (compartilhado)
PATH_CLIMA_DIARIO = str(DIR_CLIMA / "inmet_rs_diario.csv")  # cobertura de dias de cada mês

# Período com painel de estações relativamente estável. Antes disso a série do
# INMET tem pouquíssimas estações ativas (ver contagem por ano), o que enviesa
# qualquer média mensal calculada sobre o arquivo inteiro.
ANO_INICIO_CLIMATOLOGIA = 2012

DIR_SAIDA = DIR_EDA   # sobrescrito em __main__ com a subpasta da cultura
NOME_CULTURA = "soja"            # idem


def carregar_painel(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df = df.rename(columns=RENOMEAR_SIDRA)
    return df


def estatisticas_descritivas(df: pd.DataFrame):
    print("=" * 70)
    print("1. ESTATÍSTICAS DESCRITIVAS")
    print("=" * 70)

    colunas_interesse = [
        "rendimento_kg_ha", "area_plantada_ha", "quantidade_produzida_t",
        "precip_total_mm", "temp_media_c", "meses_com_geada", "dist_km",
    ]
    colunas_presentes = [c for c in colunas_interesse if c in df.columns]

    desc = df[colunas_presentes].describe().T
    desc["cv_%"] = (desc["std"] / desc["mean"] * 100).round(1)  # coeficiente de variação
    print(desc.round(2))

    print(f"\nMunicípios distintos: {df['municipio'].nunique()}")
    print(f"Anos cobertos: {df['ano'].min()} - {df['ano'].max()}")

    n_longe = (df["dist_km"] > 100).sum() if "dist_km" in df.columns else 0
    if n_longe > 0:
        pct = 100 * n_longe / len(df)
        print(
            f"\nAviso: {n_longe} observações ({pct:.1f}%) têm a estação de "
            f"clima pareada a mais de 100 km do município. Considere isso "
            f"na interpretação dos resultados."
        )

    return desc


def evolucao_temporal(df: pd.DataFrame):
    print("\n" + "=" * 70)
    print("2. EVOLUÇÃO TEMPORAL DA PRODUTIVIDADE")
    print("=" * 70)

    por_ano = df.groupby("ano")["rendimento_kg_ha"].agg(["mean", "std", "count"])
    print(por_ano.round(1))

    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(por_ano.index, por_ano["mean"], marker="o", color="#2c7a3f")
    ax.fill_between(
        por_ano.index,
        por_ano["mean"] - por_ano["std"],
        por_ano["mean"] + por_ano["std"],
        alpha=0.2, color="#2c7a3f",
    )
    ax.set_xlabel("Ano")
    ax.set_ylabel("Rendimento médio (kg/ha)")
    ax.set_title(f"Evolução do rendimento médio de {NOME_CULTURA} no RS (± 1 desvio-padrão)")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "01_evolucao_temporal.png", dpi=150)
    plt.close(fig)
    print(f"Gráfico salvo: {DIR_SAIDA / '01_evolucao_temporal.png'}")


def dispersao_entre_municipios(df: pd.DataFrame, top_n: int = 15):
    print("\n" + "=" * 70)
    print("3. DISPERSÃO ENTRE MUNICÍPIOS")
    print("=" * 70)

    por_municipio = (
        df.groupby("municipio")["rendimento_kg_ha"]
        .mean()
        .sort_values(ascending=False)
    )
    print(f"\nTop {top_n} municípios por rendimento médio:")
    print(por_municipio.head(top_n).round(1))

    fig, ax = plt.subplots(figsize=(9, 6))
    por_municipio.head(top_n).sort_values().plot(kind="barh", ax=ax, color="#4a7c59")
    ax.set_xlabel("Rendimento médio (kg/ha)")
    ax.set_title(f"Top {top_n} municípios por rendimento médio de {NOME_CULTURA}")
    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "02_ranking_municipios.png", dpi=150)
    plt.close(fig)
    print(f"Gráfico salvo: {DIR_SAIDA / '02_ranking_municipios.png'}")


def ranking_producao_total(df: pd.DataFrame, top_n: int = 15):
    """
    Ranking de municípios por PRODUÇÃO acumulada (t) no período coberto, análogo
    ao ranking por rendimento -- mas responde a outra pergunta: 'quem produz mais
    soja em volume' (função de área x rendimento), não 'quem é mais produtivo por
    hectare'.
    """
    print("\n" + "=" * 70)
    print("3b. RANKING DE MUNICÍPIOS POR PRODUÇÃO TOTAL")
    print("=" * 70)

    if "quantidade_produzida_t" not in df.columns:
        print("Coluna 'quantidade_produzida_t' ausente -- pulei o ranking de produção.")
        return

    anos = f"{int(df['ano'].min())}-{int(df['ano'].max())}"
    por_municipio = (
        df.groupby("municipio")["quantidade_produzida_t"]
        .sum()
        .sort_values(ascending=False)
    )
    print(f"\nTop {top_n} municípios por produção acumulada ({anos}), em t:")
    print(por_municipio.head(top_n).round(0))

    fig, ax = plt.subplots(figsize=(9, 6))
    (por_municipio.head(top_n) / 1e6).sort_values().plot(
        kind="barh", ax=ax, color="#8a6d3b"
    )
    ax.set_xlabel("Produção acumulada (milhões de t)")
    ax.set_title(f"Top {top_n} municípios por produção total de {NOME_CULTURA} ({anos})")
    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "02b_ranking_producao.png", dpi=150)
    plt.close(fig)
    print(f"Gráfico salvo: {DIR_SAIDA / '02b_ranking_producao.png'}")


def correlacoes(df: pd.DataFrame):
    print("\n" + "=" * 70)
    print("4. CORRELAÇÕES (clima x produtividade)")
    print("=" * 70)

    colunas = [
        "rendimento_kg_ha", "precip_total_mm", "temp_media_c",
        "meses_com_geada", "area_plantada_ha",
    ]
    colunas_presentes = [c for c in colunas if c in df.columns]
    corr = df[colunas_presentes].corr()
    print(corr.round(2))

    fig, ax = plt.subplots(figsize=(7, 6))
    im = ax.imshow(corr, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(corr.columns)))
    ax.set_yticks(range(len(corr.columns)))
    ax.set_xticklabels(corr.columns, rotation=45, ha="right")
    ax.set_yticklabels(corr.columns)
    for i in range(len(corr.columns)):
        for j in range(len(corr.columns)):
            ax.text(j, i, f"{corr.iloc[i, j]:.2f}", ha="center", va="center", fontsize=8)
    fig.colorbar(im, ax=ax, label="Correlação")
    ax.set_title("Matriz de correlação")
    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "03_matriz_correlacao.png", dpi=150)
    plt.close(fig)
    print(f"Gráfico salvo: {DIR_SAIDA / '03_matriz_correlacao.png'}")

    return corr


def scatter_clima_produtividade(df: pd.DataFrame):
    print("\n" + "=" * 70)
    print("5. RELAÇÃO RENDIMENTO x VARIÁVEIS CLIMÁTICAS")
    print("=" * 70)

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    axes[0].scatter(df["precip_total_mm"], df["rendimento_kg_ha"], alpha=0.5, color="#2c7a3f")
    axes[0].set_xlabel("Precipitação total anual (mm)")
    axes[0].set_ylabel("Rendimento (kg/ha)")
    axes[0].set_title("Rendimento x Precipitação")
    axes[0].grid(alpha=0.3)

    axes[1].scatter(df["temp_media_c"], df["rendimento_kg_ha"], alpha=0.5, color="#b5651d")
    axes[1].set_xlabel("Temperatura média anual (°C)")
    axes[1].set_ylabel("Rendimento (kg/ha)")
    axes[1].set_title("Rendimento x Temperatura")
    axes[1].grid(alpha=0.3)

    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "04_scatter_clima.png", dpi=150)
    plt.close(fig)
    print(f"Gráfico salvo: {DIR_SAIDA / '04_scatter_clima.png'}")


def scatter_precip_temp(df: pd.DataFrame):
    """
    Relação entre as duas principais explicativas climáticas (precipitação total
    anual x temperatura média anual). Serve para enxergar se elas carregam
    informação parecida -- se estiverem muito alinhadas, entram na regressão
    disputando o mesmo efeito (multicolinearidade).
    """
    print("\n" + "=" * 70)
    print("6. PRECIPITAÇÃO x TEMPERATURA (estrutura conjunta das explicativas)")
    print("=" * 70)

    sub = df.dropna(subset=["precip_total_mm", "temp_media_c"]).copy()
    r = sub["precip_total_mm"].corr(sub["temp_media_c"])
    print(f"n = {len(sub)}   correlação de Pearson = {r:.3f}")

    fig, ax = plt.subplots(figsize=(7, 6))
    sc = ax.scatter(
        sub["temp_media_c"], sub["precip_total_mm"],
        c=sub["ano"], cmap="viridis", alpha=0.6, s=18,
    )
    ax.set_xlabel("Temperatura média anual (°C)")
    ax.set_ylabel("Precipitação total anual (mm)")
    ax.set_title(f"Precipitação x Temperatura (r = {r:.2f}, n = {len(sub)})")
    ax.grid(alpha=0.3)
    fig.colorbar(sc, ax=ax, label="Ano")
    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "05_precip_temp.png", dpi=150)
    plt.close(fig)
    print(f"Gráfico salvo: {DIR_SAIDA / '05_precip_temp.png'}")


def _detectar_colunas_clima_mensal(clima: pd.DataFrame):
    col_precip = [c for c in clima.columns if "PRECIPITA" in c.upper()]
    col_temp = [c for c in clima.columns if "mean" in c.lower()]
    if not col_precip or not col_temp:
        raise ValueError(
            "Não encontrei as colunas de precipitação/temperatura no arquivo "
            f"mensal. Colunas disponíveis: {list(clima.columns)}"
        )
    return col_precip[0], col_temp[0]


def climatologia_mensal(path_clima_mensal: str, path_clima_diario: str = PATH_CLIMA_DIARIO):
    """
    Perfil sazonal médio do clima do RS: precipitação e temperatura médias por
    mês do ano, a partir dos dados mensais brutos do INMET (estação/mês).

    Cuidado metodológico: a cobertura de estações cresce muito ao longo da série
    (poucas estações ativas nos primeiros anos). Uma média mensal ingênua sobre
    o arquivo inteiro misturaria composições diferentes de estações por mês.
    Para evitar isso:
      1. restringe a partir de ANO_INICIO_CLIMATOLOGIA (painel mais estável);
      2. calcula a climatologia por estação-mês e só então promedia entre
         estações (assim estações que reportam mais não dominam a média);
      3. mostra a faixa entre estações (percentis 10-90) além da média;
      4. descarta os meses-estação com < FRACAO_MIN_DIAS dos dias com chuva
         válida no diário (cobertura_clima.py).
    """
    print("\n" + "=" * 70)
    print("7. CLIMATOLOGIA MENSAL (perfil sazonal do clima do RS)")
    print("=" * 70)

    caminho = Path(path_clima_mensal)
    if not caminho.exists():
        print(
            f"Arquivo {caminho} não encontrado -- pulei a climatologia mensal. "
            f"Rode a etapa 2 (coleta_inmet_rs.py) para gerá-lo."
        )
        return

    clima = pd.read_csv(caminho)
    col_precip, col_temp = _detectar_colunas_clima_mensal(clima)

    clima["ano"] = clima["ano_mes"].astype(str).str[:4].astype(int)
    clima["mes"] = clima["ano_mes"].astype(str).str[5:7].astype(int)
    clima = clima[clima["ano"] >= ANO_INICIO_CLIMATOLOGIA]
    # mês com falhas sai (dia sem registro somaria zero de chuva; sem o filtro
    # a climatologia ficava 10-30% abaixo) -- ver cobertura_clima.py
    if Path(path_clima_diario).exists():
        antes = len(clima)
        diario = pd.read_csv(path_clima_diario, usecols=["codigo_estacao", "data", "precip_dia"])
        clima = filtrar_meses_completos(clima, diario)
        print(f"  -> {antes - len(clima)} de {antes} meses-estação descartados "
              f"(< {FRACAO_MIN_DIAS:.0%} dos dias com chuva válida)")

    if clima.empty:
        print("Sem dados mensais no período escolhido -- pulei a climatologia.")
        return

    # 1 valor por estação/mês (média entre os anos), depois estatísticas entre estações
    por_estacao_mes = (
        clima.groupby(["codigo_estacao", "mes"])
        .agg(precip=(col_precip, "mean"), temp=(col_temp, "mean"))
        .reset_index()
    )
    resumo = (
        por_estacao_mes.groupby("mes")
        .agg(
            precip_media=("precip", "mean"),
            precip_p10=("precip", lambda x: x.quantile(0.10)),
            precip_p90=("precip", lambda x: x.quantile(0.90)),
            temp_media=("temp", "mean"),
            temp_p10=("temp", lambda x: x.quantile(0.10)),
            temp_p90=("temp", lambda x: x.quantile(0.90)),
            n_estacoes=("precip", "count"),
        )
        .reindex(range(1, 13))
    )

    print(
        f"Período: {ANO_INICIO_CLIMATOLOGIA}-{clima['ano'].max()}   "
        f"estações: {clima['codigo_estacao'].nunique()}"
    )
    print(resumo.round(1))

    meses = resumo.index.to_numpy()
    nomes_mes = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun",
                 "Jul", "Ago", "Set", "Out", "Nov", "Dez"]

    fig, (ax_p, ax_t) = plt.subplots(2, 1, figsize=(9, 8), sharex=True)

    ax_p.bar(meses, resumo["precip_media"], color="#2c7a3f", alpha=0.85)
    ax_p.vlines(meses, resumo["precip_p10"], resumo["precip_p90"],
                color="#1d4d28", linewidth=1.5)
    ax_p.set_ylabel("Precipitação (mm/mês)")
    ax_p.set_title(
        f"Climatologia mensal do RS ({ANO_INICIO_CLIMATOLOGIA}-{clima['ano'].max()}) "
        f"— média entre estações, barra vertical = P10–P90"
    )
    ax_p.grid(alpha=0.3, axis="y")

    ax_t.plot(meses, resumo["temp_media"], marker="o", color="#b5651d")
    ax_t.fill_between(meses, resumo["temp_p10"], resumo["temp_p90"],
                      alpha=0.2, color="#b5651d")
    ax_t.set_ylabel("Temperatura (°C)")
    ax_t.set_xlabel("Mês")
    ax_t.set_xticks(meses)
    ax_t.set_xticklabels(nomes_mes)
    ax_t.grid(alpha=0.3)

    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "06_clima_sazonal.png", dpi=150)
    plt.close(fig)
    print(f"Gráfico salvo: {DIR_SAIDA / '06_clima_sazonal.png'}")


def checagem_multicolinearidade(df: pd.DataFrame):
    """
    Checagem preliminar (correlação par a par) entre as variáveis explicativas
    que provavelmente entrarão na regressão. Um VIF formal (variance inflation
    factor) fica para o script de regressão -- aqui é só um alerta antecipado.
    """
    print("\n" + "=" * 70)
    print("8. ALERTA PRELIMINAR DE MULTICOLINEARIDADE")
    print("=" * 70)

    explicativas = ["precip_total_mm", "temp_media_c", "meses_com_geada", "ano"]
    explicativas_presentes = [c for c in explicativas if c in df.columns]
    corr = df[explicativas_presentes].corr().abs()

    alta_corr = []
    nao_calculados = []
    for i in range(len(corr.columns)):
        for j in range(i + 1, len(corr.columns)):
            v = corr.iloc[i, j]
            if pd.isna(v):
                # coluna constante (variância zero) ou sem sobreposição de dados
                # não-nulos: o par não pode ser avaliado -- avisar em vez de
                # tratar como "sem correlação alta".
                nao_calculados.append((corr.columns[i], corr.columns[j]))
            elif v >= 0.7:
                alta_corr.append((corr.columns[i], corr.columns[j], round(v, 2)))

    if nao_calculados:
        print(
            "Aviso: correlação não pôde ser calculada (coluna constante ou sem "
            "sobreposição de dados não-nulos) para os pares:"
        )
        for a, b in nao_calculados:
            print(f"  {a} <-> {b}")

    if alta_corr:
        print("Pares de variáveis explicativas com correlação >= 0.7 (atenção na regressão):")
        for a, b, v in alta_corr:
            print(f"  {a} <-> {b}: {v}")
    elif not nao_calculados:
        print("Nenhum par de variáveis explicativas com correlação >= 0.7. Bom sinal.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Análise exploratória do painel safra x clima")
    adicionar_argumento_cultura(parser)
    cultura = get_cultura(parser.parse_args().cultura)

    DIR_SAIDA = cultura.dir_eda
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    NOME_CULTURA = cultura.nome
    print(f"Cultura: {cultura.nome}")

    df = carregar_painel(cultura.path_painel_anual)
    estatisticas_descritivas(df)
    evolucao_temporal(df)
    dispersao_entre_municipios(df)
    ranking_producao_total(df)
    correlacoes(df)
    scatter_clima_produtividade(df)
    scatter_precip_temp(df)
    climatologia_mensal(PATH_CLIMA_MENSAL)
    checagem_multicolinearidade(df)

    print("\n" + "=" * 70)
    print(f"EDA concluída. Gráficos salvos em: {DIR_SAIDA.resolve()}")
    print("=" * 70)
