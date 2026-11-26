"""
Configuração por cultura (soja, milho, trigo)
=============================================

Fonte única de verdade para tudo que muda de uma lavoura para outra: código da
categoria no SIDRA, janelas fenológicas, limiares de clima, conjuntos de
preditores da projeção e convenção de nomes de arquivo.

Os scripts do pipeline importam daqui e recebem `--cultura {soja,milho,trigo}`
(padrão: soja). Nenhuma escolha específica de cultura deve ficar embutida nos
scripts.

Como a safra é reportada pelo SIDRA no ano Y, cada janela fenológica é uma
lista de `(mes, deslocamento_de_ano)`:
  deslocamento -1 = o mês pertence ao ano civil anterior ao da safra colhida
  deslocamento  0 = o mês pertence ao próprio ano da safra

Ex. soja (safra de verão): a safra Y vai de out/Y-1 a abr/Y.
    trigo (cultura de inverno): a safra Y fica toda dentro de Y (deslocamento 0).
"""

from dataclasses import dataclass, field
from pathlib import Path

from caminhos import (
    DIR_SIDRA, DIR_PAINEL, DIR_EDA, DIR_MODELO, DIR_PROJECAO,
    DIR_EMATER, DIR_CONAB, DIR_LSPA, DIR_VALIDACAO,
)


def _conjuntos_features_verao(janela_critica: str, janela_ampla: str) -> list:
    """
    Conjuntos de preditores de clima para culturas de verão (soja, milho), em
    ordem de preferência -- a resposta ao rendimento é dominada por seca e calor
    na janela crítica e pelo déficit hídrico do ciclo. As colunas do painel têm
    nomes fixos (dias_calor_decfev_d etc.); `janela_critica` / `janela_ampla` são
    só rótulos legíveis nas mensagens da projeção.

    Todos foram comparados por backtesting walk-forward para a soja (menor RMSE
    fora da amostra). Para o milho a validação é refeita na Fase 1 do plano.
    """
    return [
        # Melhor conjunto (soja). deficit_hidrico_ciclo_mm e deficit_x_calor são
        # derivados em projecao_clima.derivar_features().
        {
            "rotulo": f"intra-safra diário + déficit hídrico não-linear (ciclo + {janela_ampla})",
            "requer": ["precip_ciclo_anom_mm", "dias_calor_decfev_d",
                       "dias_secos_decfev_d"],
            "features": ["deficit_hidrico_ciclo_mm", "deficit_x_calor",
                         "dias_secos_decfev_d", "dias_calor_decfev_d"],
        },
        {
            "rotulo": f"intra-safra diário (contagem de dias na janela crítica {janela_critica})",
            "requer": ["dias_secos_critico_d", "dias_calor_critico_d",
                       "precip_critico_mm", "precip_colheita_mm"],
            "features": ["dias_secos_critico_d", "dias_calor_critico_d",
                         "precip_critico_mm", "precip_colheita_mm"],
        },
        {
            "rotulo": "intra-safra mensal (janelas fenológicas)",
            "requer": ["precip_critico_mm", "precip_colheita_mm",
                       "temp_max_critico_c", "meses_secos_ciclo"],
            "features": ["precip_critico_mm", "precip_colheita_mm",
                         "temp_max_critico_c", "meses_secos_ciclo"],
        },
        {
            "rotulo": "anual agregado (MVP)",
            "requer": ["precip_total_mm", "temp_media_c", "meses_com_geada"],
            "features": ["precip_total_mm", "temp_media_c", "meses_com_geada"],
        },
    ]


def _conjuntos_features_inverno() -> list:
    """
    Conjuntos de preditores para culturas de inverno (trigo). Os riscos são
    invertidos em relação ao verão: **geada** na floração (set-out) e **excesso
    de chuva** na floração (giberela) e na colheita (germinação na espiga /
    queda do número de queda). Seca de verão não se aplica -- não há termo de
    déficit hídrico rectificado aqui.

    Hipótese da Fase 2 do plano; os coeficientes e a escolha do conjunto são o
    que o backtest walk-forward decide.
    """
    return [
        {
            "rotulo": "intra-safra diário (geada na floração + chuva)",
            "requer": ["dias_geada_critico_d", "precip_critico_mm",
                       "precip_colheita_mm", "temp_max_critico_c"],
            "features": ["dias_geada_critico_d", "precip_critico_mm",
                         "precip_colheita_mm", "temp_max_critico_c"],
        },
        {
            "rotulo": "intra-safra mensal (floração + colheita + geada no ciclo)",
            "requer": ["precip_critico_mm", "precip_colheita_mm",
                       "temp_max_critico_c", "meses_geada_ciclo"],
            "features": ["precip_critico_mm", "precip_colheita_mm",
                         "temp_max_critico_c", "meses_geada_ciclo"],
        },
        {
            "rotulo": "anual agregado (MVP)",
            "requer": ["precip_total_mm", "temp_media_c", "meses_com_geada"],
            "features": ["precip_total_mm", "temp_media_c", "meses_com_geada"],
        },
    ]


# Códigos de variável da tabela 1612 do SIDRA (Produção Agrícola Municipal).
# Iguais para qualquer lavoura temporária; só a categoria C81 (o produto) muda.
RENOMEAR_SIDRA = {
    "109": "area_plantada_ha",
    "216": "area_colhida_ha",
    "214": "quantidade_produzida_t",
    "112": "rendimento_kg_ha",
    "215": "valor_producao_mil_r",
}
VARIAVEIS_SIDRA = "109,216,214,112,215"


@dataclass(frozen=True)
class Cultura:
    slug: str                              # "soja" | "milho" | "trigo"
    nome: str                              # rótulo p/ gráficos e relatórios
    sidra_categoria: int                   # categoria C81 na tabela 1612

    # Janelas fenológicas para as features a partir do clima MENSAL.
    janelas: dict                          # {nome: [(mes, deslocamento), ...]}
    meses_ciclo: list                      # [(mes, deslocamento), ...] o ciclo todo
    meses_criticos_obrigatorios: set       # sem esses meses a linha estação/safra é descartada

    # Janelas para os índices a partir do clima DIÁRIO (veranico, dias de calor,
    # chuva forte). Mesmas chaves que o script de features espera.
    janelas_diarias: dict                  # {"critico", "decfev", "ciclo", "colheita"}

    limiar_dia_calor_c: float              # dia com máxima acima disto = estresse térmico
    limiar_mes_seco_mm: float              # mês com menos que isto de chuva = "mês seco"
    limiar_dia_seco_mm: float = 1.0        # dia com menos que isto de chuva = "seco" (veranico)
    limiar_chuva_forte_mm: float = 25.0    # dia com mais que isto = chuva forte (risco de perda)

    # "verao"  -> safra a cavaleiro do ano civil (soja, milho); risco = seca + calor
    # "inverno" -> safra toda dentro do ano Y (trigo); risco = geada + chuva na floração/colheita.
    #             Ativa as features de geada diária na janela crítica.
    perfil: str = "verao"
    limiar_geada_c: float = 2.0            # dia com mínima <= isto = risco de geada (proxy de abrigo; só perfil "inverno")

    # Projeção
    conjuntos_features: list = field(default_factory=list)  # preditores de clima, em ordem de preferência
    ano_inicio_modelo: int = 2008          # antes disso o painel do INMET é raso demais
    regime_area: str = "estavel"           # "expansao" | "estavel" | "volatil" | "declinio" (mensagens da projeção)
    alvo_log: bool = True                  # modela log(rendimento) (resposta multiplicativa); --nivel força o aditivo
    testar_preco: bool = False             # projeção imprime backtest com preço real nas features de rendimento
    testar_oni: bool = False               # projeção imprime backtest com oni_son nas features de rendimento
    # Tendência com "joelho" (projecao_clima.K_TENDENCIA_RECENTE): os últimos K
    # anos do treino ganham inclinação própria. None = tendência linear única.
    k_tendencia_recente: int | None = None

    # ------------------------------------------------------------------
    # Convenção de nomes de arquivo (clima é compartilhado, sem prefixo)
    # ------------------------------------------------------------------
    @property
    def path_sidra_bruto(self) -> str:
        return str(DIR_SIDRA / f"{self.slug}_rs_bruto.csv")

    @property
    def path_sidra_limpo(self) -> str:
        return str(DIR_SIDRA / f"{self.slug}_rs_limpo.csv")

    @property
    def path_emater(self) -> str:
        """Estimativa estadual da Emater-RS/Ascar, digitada à mão a partir do
        Informativo Conjuntural (não há API/planilha oficial). Usada só para
        validação cruzada -- ver `validacao_emater.py`."""
        return str(DIR_EMATER / f"{self.slug}_rs_emater.csv")

    @property
    def dir_conab_bruto(self) -> Path:
        """Pasta com as 3 planilhas baixadas à mão do "Séries Históricas de
        Grãos por UF" da CONAB (areaPlantadaUF.xls, producaoUF.xls,
        produtividadeUF.xls) para esta cultura -- o filtro de produto do site
        da CONAB precisa estar em "Soja" / "Milho total" / "Trigo" antes do
        download, um de cada vez (os 3 arquivos saem sempre com esse nome)."""
        return DIR_CONAB / self.slug

    @property
    def path_lspa(self) -> str:
        """Histórico de levantamentos do LSPA (IBGE) para a cultura, gerado por
        `coleta_lspa.py` -- estimativa estadual da safra mais recente, até a PAM sair."""
        return str(DIR_LSPA / f"{self.slug}_rs_lspa.csv")

    @property
    def path_conab(self) -> str:
        """Série estadual da CONAB, gerada por `coleta_conab.py` a partir de
        `dir_conab_bruto`. Usada só para validação cruzada -- ver
        `validacao_conab.py`."""
        return str(DIR_CONAB / f"{self.slug}_rs_conab.csv")

    @property
    def path_painel_anual(self) -> str:
        return str(DIR_PAINEL / f"painel_{self.slug}_clima_rs.csv")

    @property
    def path_painel_features(self) -> str:
        return str(DIR_PAINEL / f"painel_{self.slug}_clima_features.csv")

    @property
    def path_painel_features_nasa_power(self) -> str:
        """Mesmo painel, com o clima da NASA POWER (features_intrasafra.py --fonte nasa_power)."""
        return str(DIR_PAINEL / f"painel_{self.slug}_clima_features_nasa_power.csv")

    @property
    def path_preco_real(self) -> str:
        return f"preco_{self.slug}_real"      # nome da COLUNA de preço real no painel

    @property
    def dir_eda(self) -> Path:
        return DIR_EDA / self.slug

    @property
    def dir_modelo(self) -> Path:
        return DIR_MODELO / self.slug

    @property
    def dir_projecao(self) -> Path:
        return DIR_PROJECAO / self.slug

    @property
    def dir_validacao(self) -> Path:
        return DIR_VALIDACAO / self.slug


# ---------------------------------------------------------------------------
# SOJA -- safra de verão. Janela crítica jan-fev (floração + enchimento de grão).
# Constantes idênticas às que estavam embutidas em features_intrasafra.py e
# projecao_soja_clima.py antes da parametrização.
# ---------------------------------------------------------------------------
SOJA = Cultura(
    slug="soja",
    nome="Soja (em grão)",
    sidra_categoria=2713,
    janelas={
        "semeadura": [(10, -1), (11, -1)],
        "vegetativo": [(12, -1)],
        "critico": [(1, 0), (2, 0)],          # floração + enchimento de grão
        "colheita": [(3, 0), (4, 0)],
    },
    meses_ciclo=[(10, -1), (11, -1), (12, -1), (1, 0), (2, 0), (3, 0), (4, 0)],
    meses_criticos_obrigatorios={(1, 0), (2, 0)},
    janelas_diarias={
        "critico": [(1, 0), (2, 0)],
        "decfev": [(12, -1), (1, 0), (2, 0)],
        "ciclo": [(11, -1), (12, -1), (1, 0), (2, 0), (3, 0)],
        "colheita": [(3, 0), (4, 0)],
    },
    limiar_dia_calor_c=34.0,
    limiar_mes_seco_mm=60,
    ano_inicio_modelo=2008,
    # backtest 2017-2024: RMSE 648 -> 633, viés +117 -> +30 kg/ha, CRPS da faixa 22,0 -> 20,4 %
    k_tendencia_recente=6,
    regime_area="expansao",
    conjuntos_features=_conjuntos_features_verao(janela_critica="jan-fev", janela_ampla="dez-fev"),
)


# ---------------------------------------------------------------------------
# MILHO (em grão) -- safra de verão, ~1 mês mais cedo que a soja no RS.
# Janela crítica = pendoamento/polinização (dez-jan), muito sensível a déficit
# hídrico; limiar de estresse térmico mais baixo (~32 °C). Área em declínio
# secular no estado (perde espaço para soja e milho silagem).
# Categoria C81 = 2711 (confirmada nos metadados da tabela 1612).
# Janelas e limiares são a hipótese da Fase 1 do plano -- a validação por
# backtest walk-forward é o que decide se ficam.
# ---------------------------------------------------------------------------
MILHO = Cultura(
    slug="milho",
    nome="Milho (em grão)",
    sidra_categoria=2711,
    janelas={
        "semeadura": [(8, -1), (9, -1), (10, -1)],
        "vegetativo": [(11, -1)],
        "critico": [(12, -1), (1, 0)],        # pendoamento + polinização
        "colheita": [(2, 0), (3, 0), (4, 0)],
    },
    meses_ciclo=[(8, -1), (9, -1), (10, -1), (11, -1), (12, -1),
                 (1, 0), (2, 0), (3, 0), (4, 0)],
    meses_criticos_obrigatorios={(12, -1), (1, 0)},
    janelas_diarias={
        "critico": [(12, -1), (1, 0)],
        "decfev": [(11, -1), (12, -1), (1, 0)],           # veg tardio + polinização
        "ciclo": [(10, -1), (11, -1), (12, -1), (1, 0), (2, 0)],
        "colheita": [(2, 0), (3, 0), (4, 0)],
    },
    limiar_dia_calor_c=32.0,
    limiar_mes_seco_mm=60,
    ano_inicio_modelo=2008,
    # Joelho NÃO adotado no milho: no backtest 2017-2024 ele ganha com folga
    # (RMSE 2.236 -> 1.886, viés +891 -> +212), mas erra as duas safras novas
    # conferidas na CONAB (2024/25 e 2025/26) em -22 a -31 %, fora da faixa,
    # para K = 6, 8 ou 10; a tendência linear acerta (-4 % e -2 %). O joelho
    # absorve como "queda de patamar" a quebra das secas 2020-2023 que o clima
    # do modelo subestima. Ver RELATORIO_milho.md.
    k_tendencia_recente=None,
    regime_area="declinio",
    conjuntos_features=_conjuntos_features_verao(janela_critica="dez-jan", janela_ampla="nov-jan"),
)


# ---------------------------------------------------------------------------
# TRIGO (em grão) -- cultura de INVERNO. A safra Y fica toda dentro do ano civil
# Y (nenhum mês com deslocamento -1). Riscos invertidos em relação ao verão:
#   - geada na floração (set) é O risco -> features de geada diária (tmin);
#   - excesso de chuva na floração (giberela) e na colheita (germinação na
#     espiga) -> precip_critico_mm e precip_colheita_mm entram com sinal
#     negativo, ao contrário da soja;
#   - dias de calor > limiar são quase irrelevantes (é primavera).
# Área muito volátil e sensível a preço (decisão anual, baixo custo afundado):
# testar_preco/testar_oni ligados para a projeção reavaliar os dois no backtest.
# Categoria C81 = 2716 (confirmada nos metadados da tabela 1612).
# Cultivado sobretudo no N/NO do estado -- cobertura menor que soja/milho.
# ---------------------------------------------------------------------------
TRIGO = Cultura(
    slug="trigo",
    nome="Trigo (em grão)",
    sidra_categoria=2716,
    janelas={
        "semeadura": [(6, 0), (7, 0)],
        "vegetativo": [(8, 0)],               # perfilhamento
        "critico": [(9, 0), (10, 0)],         # espigamento + floração + início do enchimento
        "colheita": [(11, 0), (12, 0)],
    },
    meses_ciclo=[(6, 0), (7, 0), (8, 0), (9, 0), (10, 0), (11, 0), (12, 0)],
    meses_criticos_obrigatorios={(9, 0), (10, 0)},
    janelas_diarias={
        "critico": [(9, 0), (10, 0)],
        "decfev": [(8, 0), (9, 0), (10, 0)],              # janela ampla: perfilhamento + floração
        "ciclo": [(7, 0), (8, 0), (9, 0), (10, 0), (11, 0)],
        "colheita": [(11, 0), (12, 0)],
    },
    limiar_dia_calor_c=30.0,                  # dia quente no enchimento de grão (out) = enchimento abreviado
    limiar_mes_seco_mm=40,                    # inverno gaúcho é mais seco que o verão
    limiar_chuva_forte_mm=20.0,
    perfil="inverno",
    limiar_geada_c=2.0,
    ano_inicio_modelo=2008,
    regime_area="volatil",
    alvo_log=False,          # no backtest o alvo aditivo tem RMSE e viés bem menores (753/-2 vs 790/-134)
    testar_preco=True,
    testar_oni=True,
    conjuntos_features=_conjuntos_features_inverno(),
)


CULTURAS = {
    "soja": SOJA,
    "milho": MILHO,
    "trigo": TRIGO,
}


def get_cultura(slug: str) -> Cultura:
    if slug not in CULTURAS:
        disponiveis = ", ".join(sorted(CULTURAS))
        raise SystemExit(
            f"Cultura '{slug}' não configurada em culturas.py. Disponíveis: {disponiveis}"
        )
    return CULTURAS[slug]


def adicionar_argumento_cultura(parser) -> None:
    """Adiciona `--cultura` de forma padronizada a um argparse.ArgumentParser."""
    parser.add_argument(
        "--cultura", default="soja", choices=sorted(CULTURAS),
        help="Cultura a processar (padrão: soja)",
    )
