// Testes das funções puras do site (rodar: npm test). Sem dependência:
// node:test + node:assert, Node >= 20.
import { test } from "node:test";
import assert from "node:assert/strict";

import { anosPrevisaoFuturos } from "../src/lib/formato.js";
import { cardsPrevisao } from "../src/lib/cardsPrevisao.js";

const linha = (ano, p50 = 3000) => ({ ano, rend_ponderado_p10: p50 * 0.7, rend_ponderado_p50: p50, rend_ponderado_p90: p50 * 1.1, prob_quebra_20: 0.2 });

test("anosPrevisaoFuturos descarta anos já observados", () => {
  const linhas = [linha(2025), linha(2026), linha(2027)];
  assert.deepEqual(anosPrevisaoFuturos(linhas, 2025).map((d) => d.ano), [2026, 2027]);
  assert.deepEqual(anosPrevisaoFuturos(linhas, 2027), []);
});

const META = { anos_historico: { min: 2000, max: 2025 }, ano_fim_modelo: 2024 };
const PREVISOES = [
  { estadual: [linha(2026), linha(2027)] },             // soja
  { estadual: [linha(2026, 7500), linha(2027, 7600)] }, // milho
  { estadual: [linha(2026, 2700), linha(2027, 2750)] }, // trigo
];
const HOJE = new Date(2026, 10, 26); // 26/11/2026: verão -> 2027 (2026/27); trigo -> 2026

test("cards usam o último ano de treino, não o último ano da PAM", () => {
  const { html } = cardsPrevisao(META, PREVISOES, HOJE);
  assert.match(html, /dados até a safra 2023\/24/);
  assert.doesNotMatch(html, /dados até a safra 2024\/25/);
});

test("card ganha a estimativa do IBGE quando a safra dele tem provisório", () => {
  const prov = (ano, rend) => ({ anos: [{ fonte: "IBGE/LSPA", levantamento: "2026-10", ano, rendimento_kg_ha: rend }] });
  const { html } = cardsPrevisao(META, PREVISOES, HOJE, [prov(2026, 2734), prov(2026, 7728), prov(2026, 2647)]);
  assert.match(html, /Estimativa do IBGE \(out\/2026\): <strong>2\.647<\/strong> kg\/ha/);
  // soja/milho: card é da safra 2026/27, o provisório é de 2025/26 -> não aparece
  assert.doesNotMatch(html, /2\.734/);
});

// --- revisão final ---
import { escolherProvisorioResultado } from "../src/lib/provisorio.js";
import { previsaoEstadualAtual } from "../src/lib/previsaoAtual.js";

test("cards usam a última safra provisória com colheita iniciada, não a estimativa de janeiro", () => {
  const anos = [
    { ano: 2026, levantamento: "2026-12", colheita_iniciada: true, rendimento_kg_ha: 2734 },
    { ano: 2027, levantamento: "2027-01", colheita_iniciada: false, rendimento_kg_ha: 3100 },
  ];
  assert.equal(escolherProvisorioResultado(anos).ano, 2026);
  assert.equal(escolherProvisorioResultado([anos[1]]), null);
  // JSON de contrato antigo, sem o campo: conta como resultado
  assert.equal(escolherProvisorioResultado([{ ano: 2026, levantamento: "2026-10" }]).ano, 2026);
});

test("sem previsão (lista vazia) não quebra: linha nula e card com aviso", () => {
  assert.equal(previsaoEstadualAtual("soja", { estadual: [], municipal: [] }, HOJE).linha, null);
  const vazio = [{ estadual: [] }, { estadual: [] }, { estadual: [] }];
  const { html } = cardsPrevisao(META, vazio, HOJE);
  assert.match(html, /Sem previsão para a safra em curso/);
});

// --- pendências menores ---
import { normalizarProvisorio, provisoriosNoEixo } from "../src/lib/provisorio.js";

test("provisório malformado vira lista vazia, sem quebrar", () => {
  assert.deepEqual(normalizarProvisorio({}), { anos: [] });
  assert.deepEqual(normalizarProvisorio(null), { anos: [] });
  assert.deepEqual(normalizarProvisorio({ anos: "x" }), { anos: [] });
  const ok = { anos: [{ ano: 2026, rendimento_kg_ha: 2734 }] };
  assert.deepEqual(normalizarProvisorio(ok), ok);
});

test("série provisória só entra no gráfico se algum ano dela está no eixo", () => {
  const prov = [{ ano: 2026 }, { ano: 2027 }];
  assert.deepEqual(provisoriosNoEixo(prov, [2024, 2025, 2026]).map((p) => p.ano), [2026]);
  assert.deepEqual(provisoriosNoEixo(prov, [2024, 2025]), []);
});
