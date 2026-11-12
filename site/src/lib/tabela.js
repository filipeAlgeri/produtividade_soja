// Tabela municipal pesquisável/ordenável (site/CONTRATO.md: serie/<cultura>.json
// + municipios.json). Sem framework -- ~450 linhas não precisa de virtualização.
import { buscarJSON } from "./dados.js";
import { fmtInt, fmtNum, fmtMoeda, anoSafra } from "./formato.js";
import { baixarCSV } from "./csv.js";

// Definido em montarTabelaMunicipios -- o rótulo de safra depende da cultura.
let culturaAtual = "soja";

const COLUNAS = [
  { campo: "nome", rotulo: "Município", fmt: (v) => v },
  { campo: "ano", rotulo: "Última safra", fmt: (v) => (v == null ? "—" : anoSafra(culturaAtual, v)) },
  { campo: "area_colhida_ha", rotulo: "Área colhida (ha)", fmt: fmtInt },
  { campo: "producao_t", rotulo: "Produção (t)", fmt: fmtInt },
  { campo: "rendimento_kg_ha", rotulo: "Rendimento (kg/ha)", fmt: (v) => fmtNum(v, 0) },
  { campo: "valor_producao_nominal_mil_rs", rotulo: "Valor da produção", fmt: (v) => (v == null ? "—" : fmtMoeda(v * 1000)) },
];

function normalizar(txt) {
  // NFD separa "á" em "a" + acento combinante (faixa Unicode U+0300-U+036F);
  // removemos o acento para a busca ignorar acentuação ("acu" encontra "Açu-Guaçu").
  return txt.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

/** Para cada município, pega a linha do ano mais recente com dado (municípios
 *  entraram na base SIDRA em anos diferentes, então "mais recente" varia). */
function linhasMaisRecentes(serie, municipios) {
  const nomePorCodigo = new Map(municipios.map((m) => [m.codigo, m.nome]));
  const porCodigo = new Map();
  for (const linha of serie) {
    const atual = porCodigo.get(linha.codigo);
    if (!atual || linha.ano > atual.ano) porCodigo.set(linha.codigo, linha);
  }
  return [...porCodigo.values()]
    .map((linha) => ({ ...linha, nome: nomePorCodigo.get(linha.codigo) ?? `#${linha.codigo}` }))
    .filter((linha) => linha.nome);
}

/** `aoClicar(codigo)`, se dado, é chamado ao clicar numa linha (ou Enter nela). */
export async function montarTabelaMunicipios(idTabela, idBusca, cultura, aoClicar = null, idBotaoCSV = null) {
  culturaAtual = cultura;
  const tabela = document.getElementById(idTabela);
  const corpo = tabela.querySelector("tbody");
  const cabecalhos = tabela.querySelectorAll("thead th");
  const campoBusca = document.getElementById(idBusca);

  let linhas = [];
  let visiveis = []; // o que está na tela agora (filtro + ordem) -- é o que o CSV exporta
  let ordemCampo = "nome";
  let ordemAsc = true;

  function desenhar() {
    const termo = normalizar(campoBusca.value || "");
    const filtradas = linhas.filter((l) => normalizar(l.nome).includes(termo));
    visiveis = filtradas;
    filtradas.sort((a, b) => {
      const va = a[ordemCampo], vb = b[ordemCampo];
      if (va == null) return 1;
      if (vb == null) return -1;
      const cmp = typeof va === "string" ? va.localeCompare(vb, "pt-BR") : va - vb;
      return ordemAsc ? cmp : -cmp;
    });
    const atribs = (l) => (aoClicar ? ` data-codigo="${l.codigo}" tabindex="0" class="clicavel" title="Ver ${l.nome} no gráfico"` : "");
    corpo.innerHTML = filtradas.map((l) => `<tr${atribs(l)}>${COLUNAS.map((c) => `<td>${c.fmt(l[c.campo])}</td>`).join("")}</tr>`).join("")
      || `<tr><td colspan="${COLUNAS.length}" style="text-align:center;color:var(--cor-texto-suave)">Nenhum município encontrado.</td></tr>`;
  }

  cabecalhos.forEach((th, i) => {
    th.title = "Clique para ordenar";
    th.addEventListener("click", () => {
      const campo = COLUNAS[i].campo;
      ordemAsc = ordemCampo === campo ? !ordemAsc : true;
      ordemCampo = campo;
      cabecalhos.forEach((h) => h.classList.remove("ordenado", "asc", "desc"));
      th.classList.add("ordenado", ordemAsc ? "asc" : "desc");
      desenhar();
    });
  });
  campoBusca.addEventListener("input", desenhar);
  if (idBotaoCSV) {
    document.getElementById(idBotaoCSV)?.addEventListener("click", () => {
      const colunas = COLUNAS.map((c) => ({
        rotulo: c.campo === "valor_producao_nominal_mil_rs" ? "Valor da produção (R$ nominais)" : c.rotulo,
        valor: (l) => (c.campo === "ano" ? anoSafra(cultura, l.ano)
          : c.campo === "valor_producao_nominal_mil_rs" ? (l[c.campo] == null ? null : l[c.campo] * 1000)
          : l[c.campo]),
      }));
      baixarCSV(`${cultura}_municipios_ultima_safra.csv`, [
        colunas[0], { rotulo: "Código IBGE", valor: (l) => l.codigo }, ...colunas.slice(1),
      ], visiveis);
    });
  }
  if (aoClicar) {
    const acionar = (e) => {
      const tr = e.target.closest("tr[data-codigo]");
      if (tr) aoClicar(Number(tr.dataset.codigo));
    };
    corpo.addEventListener("click", acionar);
    corpo.addEventListener("keydown", (e) => { if (e.key === "Enter") acionar(e); });
  }

  try {
    const [serie, municipios] = await Promise.all([
      buscarJSON(`/data/serie/${cultura}.json`),
      buscarJSON("/data/municipios.json"),
    ]);
    linhas = linhasMaisRecentes(serie, municipios);
    desenhar();
  } catch (erro) {
    console.error(erro);
    corpo.innerHTML = `<tr><td colspan="${COLUNAS.length}">Não foi possível carregar a tabela agora.</td></tr>`;
  }
}

export { COLUNAS };
