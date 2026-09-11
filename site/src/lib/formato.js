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
export const CORES_CULTURA = { soja: "#2c7a3f", milho: "#e08e2a", trigo: "#4c72b0" };
