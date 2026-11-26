"""
Coleta de dados climáticos históricos do INMET - estações do Rio Grande do Sul
================================================================================

Fonte: Portal de Dados Históricos do INMET
URL padrão: https://portal.inmet.gov.br/uploads/dadoshistoricos/{ano}.zip

Cada ZIP anual contém um CSV por estação automática do Brasil inteiro.
Este script baixa o ZIP do ano, filtra apenas as estações do RS (pelo nome
do arquivo, que segue o padrão "INMET_S_RS_<CODIGO>_<NOME>_<DATAS>.CSV"),
separa metadados (lat/lon/altitude) dos dados horários, e agrega em dois
níveis:
  - MENSAL por estação  -> inmet_rs/inmet_rs_mensal.csv  (usado pelas etapas
    3-5; nível certo para cruzar com a safra anual do SIDRA)
  - DIÁRIO por estação   -> inmet_rs/inmet_rs_diario.csv   (usado pela etapa 6
    para índices intra-safra que só o dado diário revela: veranico / dias
    secos consecutivos, dias com máxima > 34 °C, chuva concentrada)

Os ZIPs baixados são guardados em inmet_rs/zips/ para reaproveitamento -- rodar
de novo não rebaixa o que já está lá. Pode apagar essa pasta depois (~1,6 GB
para a série 2008-2023).

IMPORTANTE (não testado ao vivo - sandbox sem acesso ao domínio do INMET):
  - A série histórica começa em 2000.
  - Alguns usuários relatam erro 403 se a requisição não tiver um
    User-Agent de navegador comum; por isso incluímos um header default.
  - Se o 403 persistir, pode ser necessário baixar manualmente pelo
    navegador em https://portal.inmet.gov.br/dadoshistoricos e apontar
    DIR_ZIPS para a pasta onde os .zip foram salvos (veja função
    processar_zip_local).

LIMITAÇÃO IMPORTANTE: os dados do INMET são por ESTAÇÃO METEOROLÓGICA,
não por MUNICÍPIO. Para cruzar com a base de safra por município você
tem duas opções (deixo as duas preparadas):
  (a) simples: usar uma média estadual (RS) por ano -- funciona bem se
      seu modelo for de série temporal agregada, mas perde a variação
      espacial entre municípios;
  (b) mais correta: associar cada município à estação mais próxima
      (por distância geográfica) -- deixei uma função esqueleto para
      isso no final, que requer lat/lon dos municípios (ex: via pacote
      'geobr' ou malha do IBGE).
"""

import argparse
from pathlib import Path
import requests
import zipfile
import io
import re
import csv
import sys
import unicodedata
import numpy as np
import pandas as pd
from pathlib import Path

from caminhos import DIR_CLIMA, DIR_INMET_ZIPS

# ----------------------------------------------------------------------------
# Configuração
# ----------------------------------------------------------------------------

ANO_INICIO = 2000
ANO_FIM = 2025

DIR_SAIDA = DIR_CLIMA
DIR_ZIPS = DIR_INMET_ZIPS        # cache local dos ZIPs anuais do INMET (fora de dados/)

# Dia com pelo menos isto de registros horários válidos entra nas estatísticas
# diárias; abaixo disso o dia vira NaN (evita dia parcial contaminar contagem
# de dias secos / de calor).
MIN_HORAS_DIA = 20

LIMIAR_DIA_SECO_MM = 1.0     # dia com menos que isto de chuva conta como "seco"
LIMIAR_DIA_CALOR_C = 34.0    # dia com máxima acima disto conta como "dia de calor"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )
}

# Padrão de nome de arquivo das estações do RS dentro do ZIP anual
PADRAO_RS = re.compile(r"_S_RS_|_RS_", re.IGNORECASE)


def _normalizar_chave(texto: str) -> str:
    """Remove acentos, ':' e espaços das bordas e põe em maiúsculas, para
    casar chaves de metadados do INMET de forma robusta
    (ex: 'ESTAÇÃO:' -> 'ESTACAO')."""
    texto = texto.replace(":", "").strip()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return texto.upper()


def _num(valor):
    """Converte string com vírgula decimal do INMET ('-30,05') em float.
    Retorna None se não for conversível."""
    if valor is None:
        return None
    try:
        return float(str(valor).replace(",", "."))
    except ValueError:
        return None


# ----------------------------------------------------------------------------
# Download e extração
# ----------------------------------------------------------------------------

def baixar_zip_ano(ano: int) -> zipfile.ZipFile:
    """
    Retorna o ZIP anual do INMET como objeto ZipFile. Usa o cache em
    DIR_ZIPS/{ano}.zip se existir; senão baixa e salva lá.
    """
    caminho_local = DIR_ZIPS / f"{ano}.zip"
    if caminho_local.exists() and caminho_local.stat().st_size > 0:
        print(f"  (usando ZIP em cache: {caminho_local})")
        return zipfile.ZipFile(caminho_local)

    url = f"https://portal.inmet.gov.br/uploads/dadoshistoricos/{ano}.zip"
    resp = requests.get(url, headers=HEADERS, timeout=120)
    resp.raise_for_status()
    caminho_local.write_bytes(resp.content)
    return zipfile.ZipFile(io.BytesIO(resp.content))


def listar_arquivos_rs(zf: zipfile.ZipFile) -> list:
    """Filtra, dentro do ZIP, apenas os arquivos de estações do RS."""
    return [n for n in zf.namelist() if PADRAO_RS.search(n) and n.upper().endswith(".CSV")]


def ler_estacao_csv(zf: zipfile.ZipFile, nome_arquivo: str):
    """
    Lê um CSV de estação do INMET, separando metadados (8 primeiras linhas)
    dos dados horários. Retorna (metadados: dict, dados: DataFrame).
    """
    with zf.open(nome_arquivo) as f:
        conteudo = f.read().decode("latin-1").splitlines()

    # As primeiras ~8 linhas trazem metadados no formato "CHAVE:;VALOR;".
    # A linha de cabeçalho dos dados começa com "DATA" E contém "HORA".
    # Cuidado: existe uma linha de metadado "DATA DE FUNDAÇÃO (YYYY-MM-DD):;..."
    # que também começa com "DATA", mas NÃO é o cabeçalho dos dados.
    meta = {}
    linha_cabecalho_dados = 0
    for i, linha in enumerate(conteudo[:12]):
        if linha.upper().startswith("DATA") and "HORA" in linha.upper():
            linha_cabecalho_dados = i
            break
        if ":" in linha:
            partes = linha.split(";")
            chave = _normalizar_chave(partes[0])
            valor = partes[1].strip() if len(partes) > 1 else ""
            meta[chave] = valor

    dados_str = "\n".join(conteudo[linha_cabecalho_dados:])
    df = pd.read_csv(
        io.StringIO(dados_str),
        sep=";",
        decimal=",",
        na_values=["-9999", "-9999,0", ""],
    )

    # Remove eventual coluna "Unnamed" vazia no final (comum nesses arquivos)
    df = df.loc[:, ~df.columns.str.contains("^Unnamed")]

    meta["arquivo"] = nome_arquivo
    return meta, df


# ----------------------------------------------------------------------------
# Agregação mensal / anual
# ----------------------------------------------------------------------------

def agregar_estacao(df: pd.DataFrame, meta: dict) -> pd.DataFrame:
    """
    Agrega dados horários de uma estação para totais/médias mensais.
    Ajuste os nomes de coluna abaixo se a nomenclatura do INMET mudar
    (confira df.columns na primeira execução).
    """
    df = df.copy()

    col_data = [c for c in df.columns if c.upper().startswith("DATA")]
    if not col_data:
        raise KeyError(f"coluna de data não encontrada; colunas lidas: {list(df.columns)}")
    df["data"] = pd.to_datetime(df[col_data[0]], errors="coerce")
    df["ano_mes"] = df["data"].dt.to_period("M")

    col_precip = [c for c in df.columns if "PRECIPITA" in c.upper()]
    # A temperatura do ar no INMET vem como
    # "TEMPERATURA DO AR - BULBO SECO, HORARIA (°C)"; excluímos as de orvalho.
    col_temp = [
        c for c in df.columns
        if "TEMPERATURA DO AR" in c.upper() and "ORVALHO" not in c.upper()
    ]

    agregados = {}
    if col_precip:
        agregados[col_precip[0]] = "sum"
    if col_temp:
        agregados[col_temp[0]] = ["mean", "min", "max"]

    mensal = df.groupby("ano_mes").agg(agregados)
    mensal.columns = ["_".join(c).strip("_") for c in mensal.columns]
    mensal = mensal.reset_index()

    mensal["codigo_estacao"] = meta.get("CODIGO (WMO)", meta.get("CODIGO WMO", ""))
    mensal["nome_estacao"] = meta.get("ESTACAO", meta.get("NOME", ""))
    mensal["latitude"] = _num(meta.get("LATITUDE"))
    mensal["longitude"] = _num(meta.get("LONGITUDE"))

    return mensal


# ----------------------------------------------------------------------------
# Agregação diária (para os índices intra-safra da etapa 6)
# ----------------------------------------------------------------------------

def agregar_estacao_diario(df: pd.DataFrame, meta: dict) -> pd.DataFrame:
    """
    Agrega dados horários de uma estação para valores DIÁRIOS:
      precip_dia  = soma da chuva horária no dia
      tmax_dia    = maior temperatura do ar (bulbo seco) no dia
      tmin_dia    = menor temperatura do ar no dia
      tmean_dia   = média das temperaturas horárias no dia
    Dias com menos de MIN_HORAS_DIA registros válidos viram NaN.
    """
    df = df.copy()

    col_data = [c for c in df.columns if c.upper().startswith("DATA")]
    if not col_data:
        raise KeyError(f"coluna de data não encontrada; colunas lidas: {list(df.columns)}")
    df["data"] = pd.to_datetime(df[col_data[0]], errors="coerce").dt.date

    col_precip = next((c for c in df.columns if "PRECIPITA" in c.upper()), None)
    col_temp = next(
        (c for c in df.columns
         if "TEMPERATURA DO AR" in c.upper() and "ORVALHO" not in c.upper()),
        None,
    )
    if col_precip is None or col_temp is None:
        raise KeyError(f"colunas de precip/temp não encontradas: {list(df.columns)}")

    g = df.groupby("data")
    diario = g.agg(
        precip_dia=(col_precip, "sum"),
        n_precip=(col_precip, "count"),
        tmax_dia=(col_temp, "max"),
        tmin_dia=(col_temp, "min"),
        tmean_dia=(col_temp, "mean"),
        n_temp=(col_temp, "count"),
    ).reset_index()

    poucos = diario["n_temp"] < MIN_HORAS_DIA
    diario.loc[poucos, ["tmax_dia", "tmin_dia", "tmean_dia"]] = np.nan
    diario.loc[diario["n_precip"] < MIN_HORAS_DIA, "precip_dia"] = np.nan
    diario = diario.drop(columns=["n_precip", "n_temp"])

    diario["codigo_estacao"] = meta.get("CODIGO (WMO)", meta.get("CODIGO WMO", ""))
    diario["latitude"] = _num(meta.get("LATITUDE"))
    diario["longitude"] = _num(meta.get("LONGITUDE"))
    return diario


# ----------------------------------------------------------------------------
# Pipeline principal
# ----------------------------------------------------------------------------

def processar_ano(ano: int):
    """Retorna (mensal, diario) -- DataFrames de todas as estações do RS no ano."""
    print(f"Ano {ano}:")
    zf = baixar_zip_ano(ano)
    arquivos_rs = listar_arquivos_rs(zf)
    print(f"  -> {len(arquivos_rs)} estações do RS encontradas")

    partes_m, partes_d = [], []
    for nome in arquivos_rs:
        try:
            meta, df = ler_estacao_csv(zf, nome)
            partes_m.append(agregar_estacao(df, meta))
            partes_d.append(agregar_estacao_diario(df, meta))
        except Exception as e:
            print(f"  -> Erro ao processar {nome}: {e}")

    mensal = pd.concat(partes_m, ignore_index=True) if partes_m else pd.DataFrame()
    diario = pd.concat(partes_d, ignore_index=True) if partes_d else pd.DataFrame()
    return mensal, diario


def rodar_coleta_completa(ano_inicio: int, ano_fim: int):
    partes_m, partes_d = [], []
    for ano in range(ano_inicio, ano_fim + 1):
        try:
            m, d = processar_ano(ano)
            if not m.empty:
                partes_m.append(m)
            if not d.empty:
                partes_d.append(d)
        except requests.HTTPError as e:
            print(f"Erro ao baixar {ano}: {e}")
    mensal = pd.concat(partes_m, ignore_index=True) if partes_m else pd.DataFrame()
    diario = pd.concat(partes_d, ignore_index=True) if partes_d else pd.DataFrame()
    return mensal, diario


# ----------------------------------------------------------------------------
# Opção (a): média estadual simples por ano
# ----------------------------------------------------------------------------

def mesclar_anos(novo: pd.DataFrame, caminho: Path, col_data: str,
                 ano_inicio: int, ano_fim: int) -> pd.DataFrame:
    """Modo --incremental: lê o CSV existente, descarta as linhas dos anos
    recém-coletados (col_data começa com 'AAAA') e junta as novas. Os anos
    fora de [ano_inicio, ano_fim] ficam intactos."""
    if not caminho.exists():
        return novo
    antigo = pd.read_csv(caminho)
    ano_antigo = antigo[col_data].astype(str).str[:4].astype(int)
    antigo = antigo[(ano_antigo < ano_inicio) | (ano_antigo > ano_fim)]
    novo = novo[antigo.columns.intersection(novo.columns)].sort_values(["codigo_estacao", col_data])
    junto = pd.concat([antigo, novo], ignore_index=True)
    print(f"  --incremental: {len(antigo)} linhas mantidas de {caminho.name}, "
          f"{len(novo)} novas ({ano_inicio}-{ano_fim})")
    # mesma ordem da coleta completa (ano, estação, data): a série antiga não
    # muda de lugar e o diff no git mostra só os anos novos. Ordenação estável
    # só pelo ano -- dentro de cada ano, a ordem já vem certa.
    ano = junto[col_data].astype(str).str[:4]
    return junto.iloc[ano.argsort(kind="stable")].reset_index(drop=True)


def resumo_estadual_anual(df_mensal: pd.DataFrame) -> pd.DataFrame:
    """Agrega todas as estações do RS numa série anual única (média simples)."""
    if df_mensal.empty or "ano_mes" not in df_mensal.columns:
        return pd.DataFrame(columns=["ano"])

    df = df_mensal.copy()
    df["ano"] = df["ano_mes"].astype(str).str[:4].astype(int)

    col_precip = [c for c in df.columns if "PRECIPITA" in c.upper()]
    col_temp_mean = [c for c in df.columns if "mean" in c.lower()]

    agregados = {}
    if col_precip:
        agregados[col_precip[0]] = "sum"
    if col_temp_mean:
        agregados[col_temp_mean[0]] = "mean"

    return df.groupby("ano").agg(agregados).reset_index()


# ----------------------------------------------------------------------------
# Opção (b) - esqueleto: associar cada município à estação mais próxima
# ----------------------------------------------------------------------------

def estacao_mais_proxima(lat_mun, lon_mun, estacoes: pd.DataFrame):
    """
    Retorna o código da estação mais próxima de um município, por distância
    euclidiana simples em graus (aproximação -- para maior precisão, use
    a fórmula de haversine ou a biblioteca geopy.distance).
    Espera um DataFrame 'estacoes' com colunas latitude/longitude/codigo_estacao.
    """
    estacoes = estacoes.dropna(subset=["latitude", "longitude"]).copy()
    estacoes["latitude"] = estacoes["latitude"].astype(float)
    estacoes["longitude"] = estacoes["longitude"].astype(float)

    estacoes["dist"] = (
        (estacoes["latitude"] - lat_mun) ** 2 + (estacoes["longitude"] - lon_mun) ** 2
    ) ** 0.5

    return estacoes.sort_values("dist").iloc[0]["codigo_estacao"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Coleta de clima do INMET - estações do RS")
    parser.add_argument("--ano-inicio", type=int, default=ANO_INICIO)
    parser.add_argument("--ano-fim", type=int, default=ANO_FIM)
    parser.add_argument("--incremental", action="store_true",
                        help="Mescla os anos coletados nos CSVs já existentes (substitui só "
                             "esses anos) em vez de sobrescrever tudo -- para atualizar a "
                             "série com um ano novo sem baixar de novo os ~2,5 GB anteriores")
    args = parser.parse_args()

    mensal, diario = rodar_coleta_completa(args.ano_inicio, args.ano_fim)

    if mensal.empty:
        print(
            "\nERRO: nenhuma estação do RS foi processada com sucesso.\n"
            "Veja as mensagens de erro acima. Causas comuns:\n"
            "  - o download do ZIP do INMET falhou (rede / 403 / serviço fora do ar);\n"
            "  - o formato do CSV do INMET mudou (confira os nomes de coluna\n"
            "    listados na mensagem 'coluna de data não encontrada').\n"
        )
        sys.exit(1)

    if args.incremental:
        mensal = mesclar_anos(mensal, DIR_SAIDA / "inmet_rs_mensal.csv", "ano_mes",
                              args.ano_inicio, args.ano_fim)
        if not diario.empty:
            diario = mesclar_anos(diario, DIR_SAIDA / "inmet_rs_diario.csv", "data",
                                  args.ano_inicio, args.ano_fim)

    mensal.to_csv(DIR_SAIDA / "inmet_rs_mensal.csv", index=False)
    print(f"\nDados mensais por estação salvos: {DIR_SAIDA / 'inmet_rs_mensal.csv'}")

    if not diario.empty:
        diario.to_csv(DIR_SAIDA / "inmet_rs_diario.csv", index=False)
        print(f"Dados diários por estação salvos: {DIR_SAIDA / 'inmet_rs_diario.csv'} "
              f"({len(diario)} linhas)")

    anual_estadual = resumo_estadual_anual(mensal)
    anual_estadual.to_csv(DIR_SAIDA / "inmet_rs_anual_estadual.csv", index=False)
    print(f"Resumo estadual anual salvo: {DIR_SAIDA / 'inmet_rs_anual_estadual.csv'}")
    print("\nPrévia do resumo estadual:")
    print(anual_estadual.head())
