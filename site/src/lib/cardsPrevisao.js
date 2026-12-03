// HTML dos cards de previsão da home -- usado no build (frontmatter) e, se a
// safra em curso mudou desde o build, no navegador. Mesma função nos dois
// lados para o HTML não divergir.
import {
  fmtInt, fmtProb, NOMES_CULTURA, CORES_CULTURA, rotuloSafra, anoSafra, textoFaixa, anoSafraCorrente,
} from "./formato.js";
import { previsaoEstadualAtual, rotuloAtualizacao } from "./previsaoAtual.js";
import { mesAno } from "./provisorio.js";

export const CULTURAS = ["soja", "milho", "trigo"];

/** Retorna { html, anos }: `anos` = safra em curso (padrão SIDRA) por cultura
 *  na data de agora, para o navegador saber se precisa refazer.
 *  `provisorios` (opcional, na ordem de CULTURAS): provisorio/<c>.json -- se a
 *  safra do card já tem estimativa do IBGE, o card ganha uma linha com ela. */
export function cardsPrevisao(meta, previsoes, hoje = new Date(), provisorios = []) {
  const html = CULTURAS.map((c, i) => {
    // último ano de TREINO do modelo desta cultura (o trigo 2025 ficou fora por
    // falta de clima completo); a PAM (anos_historico) pode estar à frente
    const ultimoObs = meta?.ano_fim_modelo_cultura?.[c] ?? meta?.ano_fim_modelo ?? meta?.anos_historico?.max;
    const { linha: prev, nowcast } = previsaoEstadualAtual(c, previsoes[i], hoje);
    if (!prev) {
      return `
      <a class="card-cultura" href="/culturas/${c}" style="--cor-linha:${CORES_CULTURA[c]}">
        <p class="rotulo">Previsão</p>
        <h3>${NOMES_CULTURA[c]}</h3>
        <p class="legenda" style="margin:0;color:var(--cor-texto-suave);font-size:0.85rem">
          Sem previsão para a safra em curso: o modelo aguarda novo treino com os dados mais recentes.
        </p>
      </a>`;
    }
    const base = nowcast
      ? `Previsão ${rotuloAtualizacao(nowcast)}.`
      : ultimoObs ? `Projeção com dados até a safra ${anoSafra(c, ultimoObs)}.` : "";
    const ibge = provisorios[i]?.anos?.find((p) => p.ano === prev.ano);
    const linhaIbge = ibge
      ? `<br>Estimativa do IBGE (${mesAno(ibge.levantamento)}): <strong>${fmtInt(ibge.rendimento_kg_ha)}</strong> kg/ha.`
      : "";
    const quebra = prev.prob_quebra_20 != null
      ? `Chance de quebra (mais de 20% abaixo disso): <strong>${fmtProb(prev.prob_quebra_20)}</strong>.`
      : "";
    return `
      <a class="card-cultura" href="/culturas/${c}" style="--cor-linha:${CORES_CULTURA[c]}">
        <p class="rotulo">Previsão · ${rotuloSafra(c, prev.ano)}</p>
        <h3>${NOMES_CULTURA[c]}</h3>
        <p class="numero">${fmtInt(prev.rend_ponderado_p50)} <small>kg/ha</small></p>
        <p class="legenda" style="margin:0;color:var(--cor-texto-suave);font-size:0.85rem">
          ${textoFaixa(prev.rend_ponderado_p10, prev.rend_ponderado_p90)}. ${quebra} ${base}${linhaIbge}
        </p>
      </a>`;
  }).join("");
  return { html, anos: CULTURAS.map((c) => anoSafraCorrente(c, hoje)) };
}
