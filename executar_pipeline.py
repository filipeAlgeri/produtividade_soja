"""
Orquestrador do Pipeline: Soja x Clima no RS
================================================

Roda, em sequência, os 7 scripts do projeto, checando se cada etapa
gerou o(s) arquivo(s) esperado(s) antes de seguir para a próxima.

Uso:
  python executar_pipeline.py                  # roda tudo, do início ao fim
  python executar_pipeline.py --a-partir-de 3   # começa da etapa 3 (pareamento)
  python executar_pipeline.py --ate 3           # roda só até a etapa 3
  python executar_pipeline.py --continuar-com-erro  # não para se uma etapa falhar

Pré-requisitos (instale antes de rodar):
  pip install requests pandas matplotlib statsmodels linearmodels --break-system-packages

Todos os 7 scripts precisam estar na MESMA PASTA que este orquestrador,
pois cada etapa lê o arquivo de saída da etapa anterior por nome relativo
(ex: soja_rs_limpo.csv, inmet_rs/inmet_rs_mensal.csv, etc.)
"""

import subprocess
import sys
import argparse
from pathlib import Path

# ----------------------------------------------------------------------------
# Definição das etapas: script, descrição e arquivo(s) de saída esperado(s)
# ----------------------------------------------------------------------------

ETAPAS = [
    {
        "numero": 1,
        "nome": "Coleta SIDRA (produção de soja)",
        "script": "coleta_soja_sidra.py",
        "saida_esperada": "soja_rs_limpo.csv",
    },
    {
        "numero": 2,
        "nome": "Coleta INMET (clima)",
        "script": "coleta_inmet_rs.py",
        "saida_esperada": "inmet_rs/inmet_rs_mensal.csv",
    },
    {
        "numero": 3,
        "nome": "Pareamento município x estação",
        "script": "parear_estacoes_municipios.py",
        "saida_esperada": "painel_soja_clima_rs.csv",
    },
    {
        "numero": 4,
        "nome": "Análise exploratória (EDA)",
        "script": "eda_soja_clima.py",
        "saida_esperada": "eda_output/04_scatter_clima.png",
    },
    {
        "numero": 5,
        "nome": "Modelagem (OLS + painel com efeitos fixos)",
        "script": "modelagem_soja_clima.py",
        "saida_esperada": "modelo_output/painel_efeitos_fixos_summary.txt",
    },
    {
        "numero": 6,
        "nome": "Features climáticas intra-safra (janelas fenológicas)",
        "script": "features_intrasafra.py",
        "saida_esperada": "painel_soja_clima_features.csv",
    },
    {
        "numero": 7,
        "nome": "Projeção futura da safra (efeitos fixos + Monte Carlo)",
        "script": "projecao_soja_clima.py",
        "saida_esperada": "projecao_output/projecao_estadual.csv",
    },
]


def rodar_etapa(etapa: dict) -> bool:
    """Roda um script via subprocess, mostra a saída em tempo real, e confere o resultado."""
    script = Path(etapa["script"])
    print("\n" + "=" * 70)
    print(f"ETAPA {etapa['numero']}: {etapa['nome']}")
    print("=" * 70)

    if not script.exists():
        print(f"ERRO: script '{script}' não encontrado nesta pasta.")
        return False

    resultado = subprocess.run([sys.executable, str(script)])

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


def main():
    parser = argparse.ArgumentParser(description="Orquestrador do pipeline soja x clima RS")
    parser.add_argument("--a-partir-de", type=int, default=1, help="Número da primeira etapa a rodar (1-7)")
    parser.add_argument("--ate", type=int, default=7, help="Número da última etapa a rodar (1-7)")
    parser.add_argument(
        "--continuar-com-erro", action="store_true",
        help="Continua para a próxima etapa mesmo se uma etapa falhar (por padrão, o pipeline para)"
    )
    args = parser.parse_args()

    etapas_a_rodar = [e for e in ETAPAS if args.a_partir_de <= e["numero"] <= args.ate]

    if not etapas_a_rodar:
        print("Nenhuma etapa selecionada. Confira os valores de --a-partir-de e --ate.")
        return

    print(f"Pipeline configurado para rodar {len(etapas_a_rodar)} etapa(s): "
          f"{', '.join(str(e['numero']) for e in etapas_a_rodar)}")

    resultados = {}
    for etapa in etapas_a_rodar:
        sucesso = rodar_etapa(etapa)
        resultados[etapa["numero"]] = sucesso
        if not sucesso and not args.continuar_com_erro:
            print(f"\nPipeline interrompido na etapa {etapa['numero']} ({etapa['nome']}).")
            print("Corrija o problema acima e rode novamente, ou use --continuar-com-erro")
            print("para pular para a próxima etapa mesmo assim (não recomendado se a")
            print("próxima etapa depende do resultado desta).")
            break

    print("\n" + "=" * 70)
    print("RESUMO DO PIPELINE")
    print("=" * 70)
    for numero, sucesso in resultados.items():
        nome = next(e["nome"] for e in ETAPAS if e["numero"] == numero)
        status = "OK" if sucesso else "FALHOU"
        print(f"  Etapa {numero} ({nome}): {status}")


if __name__ == "__main__":
    main()
