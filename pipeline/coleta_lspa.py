"""
Coleta do LSPA (IBGE) -- estimativa estadual da safra mais recente
=================================================================
O LSPA (Levantamento Sistemático da Produção Agrícola, SIDRA tabela 6588) é a
estimativa MENSAL do IBGE para a safra do ano, por estado. Cobre o intervalo em
que a PAM (dado municipal definitivo, tabela 1612) ainda não saiu -- a PAM do
ano Y só é publicada por volta de setembro/outubro de Y+1. O LSPA de dezembro
fica a menos de 0,5 % da PAM no total do RS (conferido para 2025).

Para cada cultura (soja, milho, trigo) mantém o HISTÓRICO de levantamentos em
dados/lspa/<cultura>_rs_lspa.csv -- uma linha por (levantamento, ano):

  levantamento (AAAAMM), ano, area_plantada_ha, area_colhida_ha, producao_t,
  rendimento_kg_ha, baixado_em (AAAA-MM-DD)

O `ano` é o ano civil do levantamento (= ano SIDRA da safra estimada: soja e
milho 2025/26 -> 2026; trigo 2026 -> 2026). Milho: o LSPA separa 1ª e 2ª safra;
no RS a 2ª vem vazia ("-") e a 1ª equivale ao "milho em grão" da PAM. Se a 2ª
vier preenchida, as duas são somadas.

Validação (nada é gravado se alguma cultura falhar): valores numéricos e
positivos, rendimento numa faixa plausível. Variação > 25 % contra o
levantamento anterior do mesmo ano não bloqueia (quebra de safra real
acontece) -- vira um aviso "revisar" no resumo, que a rotina mensal usa no PR.

Uso:
  python coleta_lspa.py                          # último levantamento publicado
  python coleta_lspa.py --levantamento 202512    # um levantamento específico
  python coleta_lspa.py --resumo-em resumo.md    # grava o resumo (para o PR)
Saída: exit 0 = gravou ou nada mudou; exit 1 = erro de rede/validação (nada gravado).

Depende de: requests, pandas
"""

import argparse
import sys
import time
from datetime import date
from pathlib import Path

import pandas as pd
import requests

from culturas import get_cultura

URL_PERIODOS = "https://servicodados.ibge.gov.br/api/v3/agregados/6588/periodos"
URL_VALORES = ("https://apisidra.ibge.gov.br/values/t/6588/n3/43/v/109,216,35,36"
               "/p/{levantamento}/c48/39441,39442,39443,39445")
TENTATIVAS = 3

# produto (C48) -> cultura do projeto
PRODUTOS = {"39443": "soja", "39441": "milho", "39442": "milho_2a", "39445": "trigo"}
VARIAVEIS = {"109": "area_plantada_ha", "216": "area_colhida_ha", "35": "producao_t", "36": "rendimento_kg_ha"}
CULTURAS = ["soja", "milho", "trigo"]
FAIXA_RENDIMENTO = {"soja": (500, 5000), "milho": (1000, 12000), "trigo": (500, 5000)}
LIMIAR_VARIACAO = 0.25
COLUNAS = ["levantamento", "ano", "area_plantada_ha", "area_colhida_ha", "producao_t",
           "rendimento_kg_ha", "baixado_em"]
VALORES = ["area_plantada_ha", "area_colhida_ha", "producao_t", "rendimento_kg_ha"]


def _numero(v: str) -> float | None:
    """Valor do SIDRA -> float; None para os marcadores sem dado ("-", "...", "X", "..")."""
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_resposta(linhas: list[dict], baixado_em: str | None = None) -> dict[str, pd.DataFrame]:
    """Resposta da API apisidra (1ª linha = cabeçalho) -> {cultura: DataFrame de 1 linha}."""
    baixado_em = baixado_em or date.today().isoformat()
    brutos: dict[str, dict[str, float | None]] = {}
    levantamento = None
    for r in linhas[1:]:
        prod = PRODUTOS.get(r["D4C"])
        var = VARIAVEIS.get(r["D2C"])
        if prod is None or var is None:
            continue
        levantamento = int(r["D3C"])
        brutos.setdefault(prod, {})[var] = _numero(r["V"])
    if levantamento is None:
        raise ValueError("resposta do LSPA vazia")

    saida = {}
    for cultura in CULTURAS:
        v = brutos.get(cultura, {})
        faltando = [c for c in VALORES if v.get(c) is None]
        if faltando:
            raise ValueError(f"LSPA {levantamento}: {cultura} sem valor numérico em {faltando}")
        v = dict(v)
        if cultura == "milho":
            segunda = brutos.get("milho_2a", {})
            if all(segunda.get(c) is not None for c in ("area_plantada_ha", "area_colhida_ha", "producao_t")):
                for c in ("area_plantada_ha", "area_colhida_ha", "producao_t"):
                    v[c] += segunda[c]
                v["rendimento_kg_ha"] = v["producao_t"] * 1000 / v["area_colhida_ha"]
        saida[cultura] = pd.DataFrame([{"levantamento": levantamento, "ano": levantamento // 100,
                                        **{c: float(v[c]) for c in VALORES}, "baixado_em": baixado_em}],
                                      columns=COLUNAS)
    return saida


def validar(novo: pd.DataFrame, historico: pd.DataFrame, cultura: str) -> list[str]:
    """Erro (ValueError) se impossível; avisos (lista) se mudou muito desde o levantamento anterior."""
    lo, hi = FAIXA_RENDIMENTO[cultura]
    avisos = []
    for _, r in novo.iterrows():
        if (r[VALORES] <= 0).any():
            raise ValueError(f"{cultura} {r['ano']}: valor zero ou negativo")
        if not lo <= r["rendimento_kg_ha"] <= hi:
            raise ValueError(f"{cultura} {r['ano']}: rendimento {r['rendimento_kg_ha']:.0f} kg/ha fora de [{lo}, {hi}]")
        antes = historico[(historico["ano"] == r["ano"]) & (historico["levantamento"] < r["levantamento"])]
        if antes.empty:
            continue
        ant = antes.sort_values("levantamento").iloc[-1]
        grandes = [f"{100 * (r[col] / ant[col] - 1):+.0f}% {nome}"
                   for col, nome in (("rendimento_kg_ha", "no rendimento"), ("producao_t", "na produção"))
                   if abs(r[col] / ant[col] - 1) > LIMIAR_VARIACAO]
        if grandes:
            avisos.append(f"{cultura} {r['ano']}: variação de {', '.join(grandes)} "
                          f"desde o levantamento {ant['levantamento']} — revisar")
    return avisos


def mesclar(historico: pd.DataFrame, novo: pd.DataFrame) -> pd.DataFrame:
    """Junta o levantamento novo ao histórico. Mesmo (levantamento, ano) com os
    mesmos números: mantém a linha antiga (idempotente -- rodar de novo não muda
    o arquivo). Números diferentes (revisão do IBGE): substitui."""
    chave = ["levantamento", "ano"]
    if historico.empty:
        return novo[COLUNAS].reset_index(drop=True)
    h = historico.set_index(chave)
    linhas = []
    for _, r in novo.iterrows():
        k = (r["levantamento"], r["ano"])
        if k in h.index and all(abs(h.loc[k, c] - r[c]) < 1e-6 for c in VALORES):
            continue  # nada mudou
        linhas.append(r)
    if not linhas:
        return historico.reset_index(drop=True)
    trocar = pd.DataFrame(linhas)[COLUNAS]
    resto = historico[~historico.set_index(chave).index.isin(trocar.set_index(chave).index)]
    return (pd.concat([resto, trocar], ignore_index=True)
            .sort_values(chave).reset_index(drop=True)[COLUNAS])


def _fmt_int(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


def resumo(historico: pd.DataFrame, novo: pd.DataFrame, cultura: str) -> str:
    """Uma linha legível: o que mudou desde o levantamento anterior do mesmo ano."""
    r = novo.iloc[0]
    antes = historico[(historico["ano"] == r["ano"]) & (historico["levantamento"] < r["levantamento"])]
    mt = lambda t: f"{t / 1e6:.2f}".replace(".", ",")
    if antes.empty:
        return (f"{cultura} {r['ano']}: {_fmt_int(r['rendimento_kg_ha'])} kg/ha, "
                f"{mt(r['producao_t'])} Mt (primeiro levantamento)")
    a = antes.sort_values("levantamento").iloc[-1]
    return (f"{cultura} {r['ano']}: {_fmt_int(a['rendimento_kg_ha'])} → {_fmt_int(r['rendimento_kg_ha'])} kg/ha "
            f"(produção {mt(a['producao_t'])} → {mt(r['producao_t'])} Mt)")


def _get_json(url: str):
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            resp = requests.get(url, timeout=60)
            resp.raise_for_status()
            return resp.json()
        except Exception:
            if tentativa == TENTATIVAS:
                raise
            time.sleep(5 * tentativa)


def ultimo_levantamento() -> int:
    return max(int(p["id"]) for p in _get_json(URL_PERIODOS))


def main() -> int:
    ap = argparse.ArgumentParser(description="Coleta do LSPA (IBGE): estimativa estadual da safra mais recente")
    ap.add_argument("--levantamento", type=int, default=None, help="AAAAMM (padrão: o último publicado)")
    ap.add_argument("--resumo-em", type=Path, default=None, help="Arquivo para o resumo (corpo do PR)")
    args = ap.parse_args()

    try:
        lev = args.levantamento or ultimo_levantamento()
        novos = parse_resposta(_get_json(URL_VALORES.format(levantamento=lev)))
        historicos, linhas_resumo, avisos, mudou = {}, [], [], {}
        for cultura in CULTURAS:
            caminho = Path(get_cultura(cultura).path_lspa)
            hist = pd.read_csv(caminho) if caminho.exists() else pd.DataFrame(columns=COLUNAS)
            avisos += validar(novos[cultura], hist, cultura)
            mesclado = mesclar(hist, novos[cultura])
            mudou[cultura] = not mesclado.equals(hist.reset_index(drop=True)) if not hist.empty else True
            historicos[cultura] = (caminho, mesclado)
            linhas_resumo.append(resumo(hist, novos[cultura], cultura))
    except Exception as e:  # rede, formato ou validação: não grava nada
        print(f"ERRO: {e}", file=sys.stderr)
        return 1

    for cultura, (caminho, df) in historicos.items():
        if mudou[cultura]:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(caminho, index=False)

    mes = f"{lev % 100:02d}/{lev // 100}"
    if not any(mudou.values()):
        texto = f"LSPA {mes}: sem mudança em relação ao que já está no repositório."
    else:
        texto = "\n".join([f"## LSPA (IBGE) — levantamento {mes}", "",
                           *[f"- {l}" for l in linhas_resumo],
                           *([""] + [f"- ⚠️ {a}" for a in avisos] if avisos else []),
                           "", "Fonte: IBGE, SIDRA tabela 6588 (RS). Estimativa provisória até a PAM."])
    print(texto)
    if args.resumo_em:
        args.resumo_em.write_text(texto + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
