// Formatação de números em pt-BR, usada por toda página que exibe dado do
// contrato (site/CONTRATO.md). Um valor `null` no JSON é dado ausente -- vira
// "—", nunca "0".

const nf = (casas) => new Intl.NumberFormat("pt-BR", {
  minimumFractionDigits: casas,
  maximumFractionDigits: casas,
});

export function fmtInt(n) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return nf(0).format(n);
}

export function fmtNum(n, casas = 1) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return nf(casas).format(n);
}

export function fmtMoeda(n, casas = 0) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return new Intl.NumberFormat("pt-BR", {
    style: "currency", currency: "BRL",
    minimumFractionDigits: casas, maximumFractionDigits: casas,
  }).format(n);
}

/** Milhões de hectares/toneladas, ex.: fmtMilhoes(6776638) -> "6,78 milhões" */
export function fmtMilhoes(n, casas = 2) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `${fmtNum(n / 1e6, casas)} milhões`;
}

export const NOMES_CULTURA = { soja: "Soja", milho: "Milho", trigo: "Trigo" };

// Culturas de verão: o "ano" do SIDRA/PAM é o ano da COLHEITA (safra Y = plantio
// em out/Y-1, colheita até abr/Y). O produtor fala "safra 2024/25", não "2025".
// Trigo é de inverno: planta e colhe no mesmo ano civil.
const CULTURAS_VERAO = new Set(["soja", "milho"]);

/** "Safra 2024/25" (soja/milho) ou "Safra 2025" (trigo), a partir do ano do SIDRA. */
export function rotuloSafra(cultura, ano) {
  return `Safra ${anoSafra(cultura, ano)}`;
}

/** Só o ano-safra, sem a palavra "Safra": "2024/25" ou "2025". */
export function anoSafra(cultura, ano) {
  const a = Number(ano);
  if (!CULTURAS_VERAO.has(cultura)) return String(a);
  return `${a - 1}/${String(a).slice(-2)}`;
}

/** Ano (no padrão SIDRA) da safra "em curso" numa data: a partir de julho as
 *  culturas de verão já são a safra seguinte (plantio set–dez, colheita no ano
 *  seguinte); o trigo é a safra do próprio ano a partir de março. */
export function anoSafraCorrente(cultura, hoje = new Date()) {
  const ano = hoje.getFullYear();
  const mes = hoje.getMonth() + 1;
  if (CULTURAS_VERAO.has(cultura)) return mes >= 7 ? ano + 1 : ano;
  return mes >= 3 ? ano : ano - 1;
}

/** Faixa P10–P90 em linguagem simples (sem jargão estatístico). */
export function textoFaixa(p10, p90, unidade = "kg/ha") {
  return `Em 8 de cada 10 cenários: entre ${fmtInt(p10)} e ${fmtInt(p90)} ${unidade}`;
}
export const CORES_CULTURA = { soja: "#2c7a3f", milho: "#e08e2a", trigo: "#4c72b0" };

/** Dentre as linhas de previsão (cada uma com `ano`), a da safra em curso pela
 *  data de hoje; se a projeção não a cobre, a mais próxima à frente; em último
 *  caso, a última -- nunca uma safra já colhida, se houver outra. */
export function escolherLinhaSafraCorrente(cultura, linhas, hoje = new Date()) {
  const alvo = anoSafraCorrente(cultura, hoje);
  const ordenadas = [...linhas].sort((a, b) => a.ano - b.ano);
  return ordenadas.find((d) => d.ano === alvo)
    ?? ordenadas.find((d) => d.ano > alvo)
    ?? ordenadas[ordenadas.length - 1];
}

/** Probabilidade (0–1) em texto: "12%", com "<5%" para valores pequenos. */
export function fmtProb(p) {
  if (p === null || p === undefined || Number.isNaN(p)) return "—";
  if (p > 0 && p < 0.05) return "menos de 5%";
  return `${Math.round(p * 100)}%`;
}

/** Previsões só de anos sem dado observado: um ano que aparece observado e
 *  previsto duplica a categoria no eixo do gráfico (e o quebra). O JSON já vem
 *  filtrado (build_dados.filtrar_previsoes); isto protege contra um JSON velho. */
export function anosPrevisaoFuturos(linhasPrevisao, ultimoAnoObservado) {
  return linhasPrevisao.filter((d) => d.ano > ultimoAnoObservado);
}
