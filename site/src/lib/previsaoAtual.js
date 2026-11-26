// Qual previsão mostrar para a safra em curso: a ATUALIZADA com o clima já
// observado (previsoes/<c>.json -> nowcast, pipeline/nowcast.py), quando ela
// existe para essa safra; senão, a projeção climatológica de sempre. Um lugar
// só decide -- home, página de previsões, faixa do município e mapa mostram
// sempre o mesmo número.
import { escolherLinhaSafraCorrente } from "./formato.js";

/** "2026-11-09" -> "09/11/2026" */
export function fmtData(iso) {
  const [a, m, d] = iso.split("-");
  return `${d}/${m}/${a}`;
}

/** { linha (estadual), ano, nowcast: {corte, fracao_observada, backtest} | null } */
export function previsaoEstadualAtual(cultura, previsoes, hoje = new Date()) {
  const linha = escolherLinhaSafraCorrente(cultura, previsoes.estadual ?? [], hoje) ?? null;
  // sem nenhuma previsão (projeções mais velhas que a PAM, à espera de novo
  // treino): quem chama trata linha nula em vez de quebrar
  if (!linha) return { linha: null, ano: null, nowcast: null };
  const nc = previsoes.nowcast;
  const linhaNc = nc?.estadual?.find((d) => d.ano === linha.ano);
  if (linhaNc) return { linha: linhaNc, ano: linha.ano, nowcast: nc };
  return { linha, ano: linha.ano, nowcast: null };
}

/** Linhas municipais da safra em curso: { ano, linhas, nowcast } */
export function previsaoMunicipalAtual(cultura, previsoes, hoje = new Date()) {
  const { ano, nowcast } = previsaoEstadualAtual(cultura, previsoes, hoje);
  if (ano == null) return { ano: null, nowcast: null, linhas: [] };
  const fonte = nowcast ? nowcast.municipal : previsoes.municipal;
  return { ano, nowcast, linhas: fonte.filter((d) => d.ano === ano) };
}

/** Frase curta "atualizada com o clima até 09/11/2026", ou "" */
export function rotuloAtualizacao(nowcast) {
  return nowcast ? `atualizada com o clima observado até ${fmtData(nowcast.corte)}` : "";
}
