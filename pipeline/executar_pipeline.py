"""
Orquestrador do Pipeline: Safra x Clima no RS (soja, milho, trigo)
=================================================================

Roda, em sequência, os scripts do projeto para UMA cultura (--cultura) ou para
TODAS (--todas), checando se cada etapa gerou o(s) arquivo(s) esperado(s) antes
de seguir para a próxima.

A etapa 2 (coleta do INMET) é COMPARTILHADA entre as culturas: o clima é o
mesmo. Se `inmet_rs/inmet_rs_mensal.csv` já existir, ela é pulada.

Uso:
  python executar_pipeline.py                          # soja, do início ao fim
  python executar_pipeline.py --cultura milho          # milho
  python executar_pipeline.py --cultura milho --a-partir-de 3   # reusa o INMET já baixado
  python executar_pipeline.py --todas --a-partir-de 3  # as três culturas
  python executar_pipeline.py --ate 3                  # só até o pareamento
  python executar_pipeline.py --continuar-com-erro     # não para se uma etapa falhar

Pré-requisitos:
  pip install requests pandas matplotlib statsmodels linearmodels numpy --break-system-packages
"""

import argparse
import subprocess
import sys
from pathlib import Path

from culturas import CULTURAS, get_cultura
from caminhos import DIR_CLIMA

PATH_INMET_MENSAL = str(DIR_CLIMA / "inmet_rs_mensal.csv")


def definir_etapas(cultura) -> list:
    """Etapas do pipeline para uma cultura, com o(s) arquivo(s) de saída esperado(s)."""
    return [
        {
            "numero": 1,
            "nome": f"Coleta SIDRA/PAM (produção de {cultura.slug})",
            "cmd": ["coleta_sidra_pam.py", "--cultura", cultura.slug],
            "saida_esperada": cultura.path_sidra_limpo,
        },
        {
            "numero": 2,
            "nome": "Coleta INMET (clima) -- compartilhada entre culturas",
            "cmd": ["coleta_inmet_rs.py"],
            "saida_esperada": PATH_INMET_MENSAL,
            "compartilhada": True,   # pula se a saída já existir
        },
        {
            "numero": 3,
            "nome": "Pareamento município x estação + painel anual",
            "cmd": ["parear_estacoes_municipios.py", "--cultura", cultura.slug],
            "saida_esperada": cultura.path_painel_anual,
        },
        {
            "numero": 4,
            "nome": "Análise exploratória (EDA)",
            "cmd": ["eda_clima.py", "--cultura", cultura.slug],
            "saida_esperada": str(cultura.dir_eda / "04_scatter_clima.png"),
        },
        {
            "numero": 5,
            "nome": "Modelagem (OLS + painel com efeitos fixos)",
            "cmd": ["modelagem_clima.py", "--cultura", cultura.slug],
            "saida_esperada": str(cultura.dir_modelo / "painel_efeitos_fixos_summary.txt"),
        },
        {
            "numero": 6,
            "nome": "Features climáticas intra-safra (janelas fenológicas)",
            "cmd": ["features_intrasafra.py", "--cultura", cultura.slug],
            "saida_esperada": cultura.path_painel_features,
        },
        {
            "numero": 7,
            "nome": "Projeção futura da safra (efeitos fixos + Monte Carlo)",
            "cmd": ["projecao_clima.py", "--cultura", cultura.slug],
            "saida_esperada": str(cultura.dir_projecao / "projecao_estadual.csv"),
        },
    ]


def rodar_etapa(etapa: dict) -> bool:
    script = Path(etapa["cmd"][0])
    print("\n" + "=" * 70)
    print(f"ETAPA {etapa['numero']}: {etapa['nome']}")
    print("=" * 70)

    if not script.exists():
        print(f"ERRO: script '{script}' não encontrado nesta pasta.")
        return False

    if etapa.get("compartilhada") and Path(etapa["saida_esperada"]).exists():
        print(f"Saída compartilhada '{etapa['saida_esperada']}' já existe -- pulando.")
        return True

    resultado = subprocess.run([sys.executable, *etapa["cmd"]])
    if resultado.returncode != 0:
        print(f"\nERRO: '{script}' terminou com código de saída {resultado.returncode}.")
        return False

    caminho_saida = Path(etapa["saida_esperada"])
    if not caminho_saida.exists():
        print(
            f"\nAVISO: o script rodou sem erro, mas o arquivo esperado "
            f"'{caminho_saida}' não foi encontrado. Confira se o nome do "
            f"arquivo de saída mudou no script."
        )
        return False

    print(f"\nEtapa {etapa['numero']} concluída. Saída confirmada: {caminho_saida}")
    return True


def rodar_pipeline(cultura, a_partir_de: int, ate: int, continuar_com_erro: bool) -> dict:
    etapas = definir_etapas(cultura)
    a_rodar = [e for e in etapas if a_partir_de <= e["numero"] <= ate]

    print("\n" + "#" * 70)
    print(f"# CULTURA: {cultura.nome}")
    print("#" * 70)
    print(f"Etapas: {', '.join(str(e['numero']) for e in a_rodar)}")

    resultados = {}
    for etapa in a_rodar:
        sucesso = rodar_etapa(etapa)
        resultados[etapa["numero"]] = sucesso
        if not sucesso and not continuar_com_erro:
            print(f"\nPipeline de {cultura.slug} interrompido na etapa {etapa['numero']}.")
            break
    return resultados


def main():
    parser = argparse.ArgumentParser(description="Orquestrador do pipeline safra x clima RS")
    parser.add_argument("--cultura", default="soja", choices=sorted(CULTURAS))
    parser.add_argument("--todas", action="store_true",
                        help="Roda o pipeline para todas as culturas configuradas")
    parser.add_argument("--a-partir-de", type=int, default=1, help="Primeira etapa a rodar (1-7)")
    parser.add_argument("--ate", type=int, default=7, help="Última etapa a rodar (1-7)")
    parser.add_argument("--continuar-com-erro", action="store_true",
                        help="Continua para a próxima etapa mesmo se uma etapa falhar")
    args = parser.parse_args()

    culturas = list(CULTURAS.values()) if args.todas else [get_cultura(args.cultura)]

    resumo_geral = {}
    for cultura in culturas:
        resumo_geral[cultura.slug] = rodar_pipeline(
            cultura, args.a_partir_de, args.ate, args.continuar_com_erro
        )

    print("\n" + "=" * 70)
    print("RESUMO DO PIPELINE")
    print("=" * 70)
    for slug, resultados in resumo_geral.items():
        for numero, sucesso in resultados.items():
            status = "OK" if sucesso else "FALHOU"
            print(f"  [{slug}] Etapa {numero}: {status}")


if __name__ == "__main__":
    main()
