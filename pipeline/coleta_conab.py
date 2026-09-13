"""
Coleta de área/produção/rendimento da CONAB (RS) a partir das planilhas locais
=================================================================================

Fonte: "Séries Históricas de Grãos por UF" da CONAB
(https://www.conab.gov.br/info-agro/safras/serie-historica-das-safras) --
diferente do SIDRA, não há API REST: no site, filtre o produto desejado
("Soja", "Milho total" ou "Trigo" -- para o milho use o total, não 1ª/2ª safra
separadas) e baixe as 3 planilhas que o site gera (nomeadas
`areaPlantadaUF.xls`, `producaoUF.xls`, `produtividadeUF.xls` -- o navegador
pode acrescentar sufixo, ex. `areaPlantadaUF_soja.xls`, para não sobrescrever
o download anterior; tanto faz, o script casa por substring). Salve as 3 em
`dados/conab/{cultura}/` (`culturas.py:dir_conab_bruto`) -- repita para cada
cultura, trocando o filtro de produto antes de baixar de novo.

Cada planilha é simples: uma linha por safra (`"2007/08"`, ...) e uma coluna
`RS/<Métrica> (...)` com o valor do Rio Grande do Sul (as demais colunas são
o total Brasil, ignorado aqui). Não há área colhida nessa série -- só área
plantada -- diferente do SIDRA/PAM; `area_colhida_ha` fica em branco no CSV de
saída e a validação (`validacao_conab.py`) simplesmente pula essa variável.

Passos:
  1. ler as 3 planilhas de `dir_conab_bruto`, extrair a coluna "RS/...";
  2. converter a safra ("2007/08") para o ano civil de colheita (2008), mesma
     convenção usada em `culturas.py` para o SIDRA (soma 1 ao primeiro ano);
  3. converter unidades (mil ha -> ha, mil t -> t; produtividade já é kg/ha);
  4. salvar `dados/conab/{cultura}_rs_conab.csv` no mesmo schema do CSV da
     Emater, para ser lido por `validacao_conab.py` sem adaptação.

Uso:
  python coleta_conab.py                        # soja (padrão)
  python coleta_conab.py --cultura milho
"""

import argparse

import pandas as pd

from culturas import adicionar_argumento_cultura, get_cultura

ARQUIVOS_POR_METRICA = {
    "area_plantada_ha": "areaPlantadaUF",
    "quantidade_produzida_t": "producaoUF",
    "rendimento_kg_ha": "produtividadeUF",
}

# Só área plantada e produção vêm em "mil" unidades; produtividade já é kg/ha.
FATOR_UNIDADE = {
    "area_plantada_ha": 1000,
    "quantidade_produzida_t": 1000,
    "rendimento_kg_ha": 1,
}


def safra_para_ano(codigo) -> int:
    """"2007/08" -> 2008 (ano civil da colheita, mesma convenção do SIDRA).
    Também aceita um ano civil já isolado ("2008"), caso uma cultura de
    inverno venha rotulada assim em vez de "AAAA/AA"."""
    codigo = str(codigo).strip()
    if "/" in codigo:
        return int(codigo.split("/")[0]) + 1
    return int(codigo)


def encontrar_arquivo(dir_bruto, padrao: str):
    """Acha o arquivo cujo nome contém `padrao` (ex. "areaPlantadaUF"),
    tolerando sufixos que o navegador acrescenta para não sobrescrever
    downloads anteriores (ex. "areaPlantadaUF_soja.xls", "areaPlantadaUF (1).xls")."""
    candidatos = [p for p in dir_bruto.glob("*.xls*") if padrao.lower() in p.name.lower()]
    if len(candidatos) != 1:
        raise ValueError(
            f"Esperava exatamente 1 arquivo contendo '{padrao}' em '{dir_bruto}', "
            f"achei {[p.name for p in candidatos]}."
        )
    return candidatos[0]


def ler_metrica(dir_bruto, nome_metrica: str, padrao_arquivo: str) -> pd.Series:
    path = encontrar_arquivo(dir_bruto, padrao_arquivo)
    df = pd.read_excel(path, sheet_name=0)

    col_safra = df.columns[0]
    colunas_rs = [c for c in df.columns if str(c).startswith("RS/")]
    if len(colunas_rs) != 1:
        raise ValueError(
            f"Esperava exatamente 1 coluna 'RS/...' em '{path}', achei "
            f"{colunas_rs}. Confira se o arquivo é mesmo a série por UF da "
            f"CONAB (colunas: {list(df.columns)})."
        )

    serie = df[[col_safra, colunas_rs[0]]].copy()
    serie.columns = ["safra", nome_metrica]
    serie["ano"] = serie["safra"].map(safra_para_ano)
    return serie.set_index("ano")[nome_metrica]


def montar_serie_cultura(dir_bruto) -> pd.DataFrame:
    colunas = {
        metrica: ler_metrica(dir_bruto, metrica, arquivo)
        for metrica, arquivo in ARQUIVOS_POR_METRICA.items()
    }
    serie = pd.DataFrame(colunas)
    for metrica, fator in FATOR_UNIDADE.items():
        if fator != 1:
            serie[metrica] = serie[metrica] * fator
    serie["area_colhida_ha"] = pd.NA  # não disponível nesta série da CONAB
    return serie.reset_index().sort_values("ano")


def main():
    parser = argparse.ArgumentParser(
        description="Extrai a série estadual (RS) da CONAB a partir das planilhas locais"
    )
    adicionar_argumento_cultura(parser)
    args = parser.parse_args()

    cultura = get_cultura(args.cultura)
    dir_bruto = cultura.dir_conab_bruto

    faltando = [
        padrao for padrao in ARQUIVOS_POR_METRICA.values()
        if not list(dir_bruto.glob(f"*{padrao}*"))
    ]
    if faltando:
        print(f"Faltam arquivo(s) em '{dir_bruto}' (nenhum nome contém {faltando}). "
              f"Baixe as 3 planilhas da série por UF da CONAB com o produto filtrado "
              f"em '{cultura.nome}' (ver docstring deste script) e salve nessa pasta.")
        return

    serie = montar_serie_cultura(dir_bruto)
    serie["fonte"] = "CONAB - Séries Históricas de Grãos por UF"
    serie["data_publicacao"] = pd.NA
    serie["observacao"] = "Área colhida não disponível nesta série da CONAB (só área plantada)."

    serie.to_csv(cultura.path_conab, index=False)
    print(f"Salvo: {cultura.path_conab} ({len(serie)} linhas)")
    print(serie.to_string(index=False))


if __name__ == "__main__":
    main()
