"""
Coleta de dados de produção de soja nos municípios do RS via API do SIDRA/IBGE
=================================================================================

Fonte: Tabela 1612 (Produção Agrícola Municipal - Lavouras Temporárias)
API: https://apisidra.ibge.gov.br/

Retorna, por município e ano:
  - Área plantada (ha)          - variável 109
  - Área colhida (ha)           - variável 216
  - Quantidade produzida (t)    - variável 214
  - Rendimento médio (kg/ha)    - variável 112
  - Valor da produção (mil R$)  - variável 215

Classificação C81 = "Produto das lavouras temporárias"
  Categoria 2713 = Soja (em grão)

Nível geográfico: n6 = município; filtro n3=43 restringe ao Rio Grande do Sul.

IMPORTANTE: não consegui testar esta chamada ao vivo (sandbox sem acesso à
rede do IBGE). Se a API retornar erro, o corpo da resposta costuma indicar
exatamente qual parâmetro está incorreto (ex: variável ou categoria inválida).
Nesse caso, confira os códigos em https://sidra.ibge.gov.br/tabela/1612
(aba "Períodos e Variáveis") e ajuste as constantes abaixo.
"""

import requests
import pandas as pd
import time

# ----------------------------------------------------------------------------
# Configuração
# ----------------------------------------------------------------------------

TABELA = 1612
UF_RS = 43  # código do IBGE para o Rio Grande do Sul
VARIAVEIS = "109,216,214,112,215"  # área plantada, colhida, quantidade, rendimento, valor
CATEGORIA_SOJA = 2713  # soja (em grão) na classificação C81

BASE_URL = "https://apisidra.ibge.gov.br/values"

# A API do SIDRA tem limite de linhas por requisição. Para não estourar,
# vamos baixar ano a ano (ajuste o intervalo conforme sua necessidade).
ANO_INICIO = 2000
ANO_FIM = 2023


def montar_url(ano: int) -> str:
    """Monta a URL da API do SIDRA para um ano específico, nível município, RS."""
    return (
        f"{BASE_URL}/t/{TABELA}"
        f"/n6/in%20n3%20{UF_RS}"        # todos os municípios que estão em RS (n3=43)
        f"/v/{VARIAVEIS}"
        f"/p/{ano}"
        f"/c81/{CATEGORIA_SOJA}"
    )


def baixar_ano(ano: int) -> pd.DataFrame:
    """Baixa os dados de um ano específico e retorna um DataFrame."""
    url = montar_url(ano)
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    dados = resp.json()

    # A primeira linha do retorno da API SIDRA é o cabeçalho (nomes descritivos)
    df = pd.DataFrame(dados[1:])
    return df


def baixar_serie_completa(ano_inicio: int, ano_fim: int) -> pd.DataFrame:
    """Baixa e concatena os dados de vários anos, com pausa entre chamadas."""
    partes = []
    for ano in range(ano_inicio, ano_fim + 1):
        print(f"Baixando ano {ano}...")
        try:
            df_ano = baixar_ano(ano)
            partes.append(df_ano)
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
    Renomeia colunas e pivota o formato 'longo' (uma linha por variável)
    para o formato 'largo' (uma coluna por variável), que é o mais útil
    para regressão.
    """
    # Dimensões retornadas pela API do SIDRA para a tabela 1612:
    #   D1C/D1N -> município (código IBGE / nome)
    #   D2C/D2N -> variável  (109 "Área plantada", 216, 214, 112, 215)
    #   D3C/D3N -> ano
    #   D4C/D4N -> produto da classificação C81 (2713 "Soja (em grão)")
    # (confira df_bruto.columns / df_bruto.head() se a API mudar o layout)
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
    # as etapas 4 e 5 fazem o rename para nomes legíveis (area_plantada_ha etc.).
    df_largo.columns = [str(c) for c in df_largo.columns]

    return df_largo


if __name__ == "__main__":
    bruto = baixar_serie_completa(ANO_INICIO, ANO_FIM)
    bruto.to_csv("soja_rs_bruto.csv", index=False)
    print(f"\nDados brutos salvos: soja_rs_bruto.csv ({len(bruto)} linhas)")

    limpo = limpar_dados(bruto)
    limpo.to_csv("soja_rs_limpo.csv", index=False)
    print(f"Dados limpos salvos: soja_rs_limpo.csv ({len(limpo)} linhas)")
    print("\nPrévia dos dados limpos:")
    print(limpo.head())
