// Safra provisória: estimativa estadual do IBGE (LSPA) para os anos que a PAM
// ainda não cobre (site/CONTRATO.md -> provisorio/<cultura>.json). Fica sempre
// separada da série oficial, com o rótulo de provisória.
import { buscarJSON } from "./dados.js";

const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

/** "2026-10" -> "out/2026" */
export function mesAno(levantamento) {
  const [a, m] = levantamento.split("-");
  return `${MESES[Number(m) - 1]}/${a}`;
}

/** { anos: [...] } -- lista vazia se o arquivo não existir (contrato < 1.4.0). */
export async function buscarProvisorio(cultura) {
  try {
    return await buscarJSON(`/data/provisorio/${cultura}.json`);
  } catch {
    return { anos: [] };
  }
}

/** A safra provisória mais recente que já é RESULTADO (levantamento feito com
 *  a colheita iniciada); null se não houver. O levantamento de janeiro estima
 *  a safra do ano antes da colheita (ou do plantio): não entra nos números
 *  "da safra". Registros de contrato antigo (sem o campo) contam como resultado. */
export function escolherProvisorioResultado(anos) {
  return [...(anos ?? [])].reverse().find((p) => p.colheita_iniciada !== false) ?? null;
}

/** Texto do selo/tooltip de um registro provisório. */
export function rotuloProvisorio(reg) {
  return `estimativa do IBGE (LSPA, levantamento de ${mesAno(reg.levantamento)}) — provisória até a PAM`;
}
