"""
Coleta de produção agrícola municipal (RS) via API do SIDRA/IBGE
=================================================================

Fonte: Tabela 1612 (Produção Agrícola Municipal - Lavouras Temporárias)
API: https://apisidra.ibge.gov.br/

Retorna, por município e ano:
  - Área plantada (ha)          - variável 109
  - Área colhida (ha)           - variável 216
  - Quantidade produzida (t)    - variável 214
  - Rendimento médio (kg/ha)    - variável 112
  - Valor da produção (mil R$)  - variável 215

Classificação C81 = "Produto das lavouras temporárias". A categoria (o produto)
vem de culturas.py:  soja = 2713 · milho ≈ 2711 · trigo ≈ 2716
(confira os códigos na aba "Variáveis" de https://sidra.ibge.gov.br/tabela/1612
se a API recusar a chamada -- o corpo da resposta indica o parâmetro incorreto).

Nível geográfico: n6 = município; filtro n3=43 restringe ao Rio Grande do Sul.

Uso:
  python coleta_sidra_pam.py                 # soja (padrão)
  python coleta_sidra_pam.py --cultura milho
  python coleta_sidra_pam.py --ano-inicio 2000 --ano-fim 2023
"""

import argparse
import time

import pandas as pd
import requests

from culturas import VARIAVEIS_SIDRA, adicionar_argumento_cultura, get_cultura

TABELA = 1612
UF_RS = 43  # código do IBGE para o Rio Grande do Sul
BASE_URL = "https://apisidra.ibge.gov.br/values"

ANO_INICIO = 2000
ANO_FIM = 2025


def montar_url(ano: int, categoria: int) -> str:
    """Monta a URL da API do SIDRA para um ano, nível município, RS."""
    return (
        f"{BASE_URL}/t/{TABELA}"
        f"/n6/in%20n3%20{UF_RS}"        # todos os municípios que estão em RS (n3=43)
        f"/v/{VARIAVEIS_SIDRA}"
        f"/p/{ano}"
        f"/c81/{categoria}"
    )


def baixar_ano(ano: int, categoria: int) -> pd.DataFrame:
    url = montar_url(ano, categoria)
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    dados = resp.json()
    # A primeira linha do retorno da API SIDRA é o cabeçalho (nomes descritivos)
    return pd.DataFrame(dados[1:])


def baixar_serie_completa(ano_inicio: int, ano_fim: int, categoria: int) -> pd.DataFrame:
    partes = []
    for ano in range(ano_inicio, ano_fim + 1):
        print(f"Baixando ano {ano}...")
        try:
            partes.append(baixar_ano(ano, categoria))
        except requests.HTTPError as e:
            print(f"  -> Erro ao baixar {ano}: {e}")
        time.sleep(1)  # pausa curta para não sobrecarregar a API pública

    if not partes:
        raise RuntimeError(
            "Nenhum ano foi baixado com sucesso. Confira sua conexão com a "
            "internet e se https://apisidra.ibge.gov.br está acessível "
            "(teste abrir a URL de um dos anos no navegador)."
        )
    return pd.concat(partes, ignore_index=True)


def limpar_dados(df_bruto: pd.DataFrame) -> pd.DataFrame:
    """
    Renomeia colunas e pivota o formato 'longo' (uma linha por variável) para o
    formato 'largo' (uma coluna por variável), mais útil para regressão.

    Dimensões retornadas pela API do SIDRA para a tabela 1612:
      D1C/D1N -> município (código IBGE / nome)
      D2C/D2N -> variável  (109 "Área plantada", 216, 214, 112, 215)
      D3C/D3N -> ano
      D4C/D4N -> produto da classificação C81
    (confira df_bruto.columns / df_bruto.head() se a API mudar o layout)
    """
    df = df_bruto.rename(columns={
        "D1N": "municipio",
        "D1C": "codigo_municipio",
        "D3C": "ano",
        "D2C": "variavel",
        "V": "valor",
    })

    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    df["ano"] = pd.to_numeric(df["ano"], errors="coerce").astype("Int64")

    df_largo = df.pivot_table(
        index=["codigo_municipio", "municipio", "ano"],
        columns="variavel",
        values="valor",
        aggfunc="first",
    ).reset_index()

    # As colunas de variável saem como os códigos do SIDRA ("109", "216", ...);
    # as etapas seguintes fazem o rename para nomes legíveis (RENOMEAR_SIDRA).
    df_largo.columns = [str(c) for c in df_largo.columns]
    return df_largo


def main():
    parser = argparse.ArgumentParser(description="Coleta SIDRA/PAM (produção agrícola municipal do RS)")
    adicionar_argumento_cultura(parser)
    parser.add_argument("--ano-inicio", type=int, default=ANO_INICIO)
    parser.add_argument("--ano-fim", type=int, default=ANO_FIM)
    args = parser.parse_args()

    cultura = get_cultura(args.cultura)
    print(f"Cultura: {cultura.nome}  (categoria C81 = {cultura.sidra_categoria})")

    bruto = baixar_serie_completa(args.ano_inicio, args.ano_fim, cultura.sidra_categoria)
    bruto.to_csv(cultura.path_sidra_bruto, index=False)
    print(f"\nDados brutos salvos: {cultura.path_sidra_bruto} ({len(bruto)} linhas)")

    limpo = limpar_dados(bruto)
    limpo.to_csv(cultura.path_sidra_limpo, index=False)
    print(f"Dados limpos salvos: {cultura.path_sidra_limpo} ({len(limpo)} linhas)")
    print("\nPrévia dos dados limpos:")
    print(limpo.head())


if __name__ == "__main__":
    main()
