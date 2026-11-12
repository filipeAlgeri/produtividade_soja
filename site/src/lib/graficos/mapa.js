// Mapa coroplético dos municípios do RS (site/CONTRATO.md: geo/municipios_rs.geojson
// + serie/<cultura>.json). Reaproveita o ECharts já carregado pelo site (sem lib
// de mapa nova) -- ver base.js para o registro de MapChart/GeoComponent/VisualMap.
import { echarts, aoMudarTema, observarRedimensionamento, coresTema } from "./base.js";
import { buscarJSON, mostrarErro } from "../dados.js";
import { escolherLinhaSafraCorrente, fmtProb } from "../formato.js";

const NOME_MAPA = "RS-municipios";
let malhaRegistrada = null;

// O GeoJSON do IBGE só traz o código do município (`properties.codarea`), sem
// nome -- injeta o nome (de municipios.json) em cada feature antes de
// registrar, para o ECharts casar `data[].name` com o polígono certo e o
// tooltip já sair com o nome do município, não o código.
async function registrarMalha(municipios) {
  if (!malhaRegistrada) {
    malhaRegistrada = buscarJSON("/data/geo/municipios_rs.geojson").then((geojson) => {
      const nomePorCodigo = new Map(municipios.map((m) => [String(m.codigo), m.nome]));
      for (const feature of geojson.features) {
        feature.properties.name = nomePorCodigo.get(String(feature.properties.codarea)) ?? feature.properties.codarea;
      }
      echarts.registerMap(NOME_MAPA, geojson);
    });
  }
  return malhaRegistrada;
}

export const METRICAS_MAPA = {
  rendimento_kg_ha: { rotulo: "Rendimento (kg/ha)" },
  producao_t: { rotulo: "Produção (t)" },
  area_colhida_ha: { rotulo: "Área colhida (ha)" },
  // previsão da safra em curso (previsoes/<cultura>.json -> municipal) -- o
  // seletor de ano não se aplica a estas
  previsao_rend_p50: { rotulo: "Previsão: rendimento mais provável (kg/ha)", previsao: "rend_p50" },
  previsao_prob_quebra: {
    rotulo: "Previsão: chance de quebra (>20% abaixo do mais provável)",
    previsao: "prob_quebra_20", fmt: fmtProb,
  },
};

/** Linhas {codigo, valor} do mapa para uma métrica de previsão (safra em curso). */
async function linhasPrevisao(cultura, campo) {
  const { municipal } = await buscarJSON(`/data/previsoes/${cultura}.json`);
  const anos = [...new Set(municipal.map((d) => d.ano))].map((ano) => ({ ano }));
  const { ano } = escolherLinhaSafraCorrente(cultura, anos);
  return {
    ano,
    linhas: municipal.filter((d) => d.ano === ano && d[campo] != null).map((d) => ({ codigo: d.codigo, valor: d[campo] })),
  };
}

// Rampa sequencial (uma cor por cultura, clara -> escura) na mesma família de
// matiz da linha já usada nos outros gráficos (CORES_CULTURA em base.js) --
// claro e escuro são escalas distintas, calibradas para cada superfície (ver
// a skill de dataviz: sequencial = uma cor, do claro pro escuro, sem virada
// automática entre os dois modos).
const RAMPAS_SEQUENCIAIS = {
  soja: {
    claro: ["#eaf5ec", "#a9d4b3", "#2c7a3f", "#173d20"],
    escuro: ["#26311f", "#3f6b45", "#6fbf73", "#c8f5c9"],
  },
  milho: {
    claro: ["#fdf3e2", "#f0c98a", "#e08e2a", "#8a4e12"],
    escuro: ["#3a2c18", "#a8681c", "#e8a53f", "#ffd9a0"],
  },
  trigo: {
    claro: ["#eaeff8", "#a8bede", "#4c72b0", "#28406e"],
    escuro: ["#1f2836", "#3f5c8f", "#6a90cc", "#b7cef0"],
  },
};

// Risco é uma grandeza "ruim quando alta": rampa de alerta (amarelo-claro ->
// vermelho), independente da cultura -- verde escuro leria como "bom".
const RAMPA_RISCO = {
  claro: ["#fff5e0", "#f6c27a", "#e0702a", "#9e2a1c"],
  escuro: ["#3a2e1c", "#a8561f", "#e8763a", "#ffb4a0"],
};

function ehModoEscuro() {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
}

// Sem isso, rolar a página com o cursor sobre o mapa dá zoom em vez de rolar
// -- muito incômodo em mouse de rolagem livre (a roda gira sem "cliques" e
// manda muitos eventos de wheel de uma vez, o zoom dispara descontrolado).
// Mesma convenção do Google Maps/Mapbox: scroll simples rola a página normal;
// Ctrl/Cmd+scroll (ou pinça no touchpad, que o navegador já reporta com
// ctrlKey) dá zoom no mapa. O aviso aparece só na primeira tentativa "sem
// ctrl", pra explicar o comportamento sem poluir a tela depois.
//
// O listener vai no PAI de `el` (o `.cartao`), não em `el`: o zrender (motor
// do ECharts) registra o próprio listener de wheel exatamente no elemento
// passado a echarts.init(el) -- se o nosso listener também fosse nesse mesmo
// nó, a ordem entre os dois dependeria só de quem foi registrado primeiro
// (echarts.init roda antes), e stopPropagation() não desfaz um handler que já
// rodou. Num ancestral, a fase de captura garante que a gente vê o evento
// ANTES dele chegar em `el`/zrender, não importa a ordem de registro.
function ativarGuardaDeZoom(el) {
  if (el.dataset.guardaZoom) return;
  el.dataset.guardaZoom = "1";

  const aviso = document.createElement("div");
  aviso.className = "aviso-zoom-mapa";
  aviso.textContent = "Use Ctrl + scroll (ou pinça) para dar zoom no mapa";
  el.style.position = "relative";
  el.appendChild(aviso);

  let escondeTimeout = null;
  const ancestral = el.parentElement ?? el;
  ancestral.addEventListener("wheel", (e) => {
    if (!el.contains(e.target) && e.target !== el) return; // só guarda wheel sobre o mapa
    if (e.ctrlKey || e.metaKey) return; // deixa o ECharts tratar o zoom
    e.stopPropagation();
    aviso.classList.add("visivel");
    clearTimeout(escondeTimeout);
    escondeTimeout = setTimeout(() => aviso.classList.remove("visivel"), 1400);
  }, { capture: true });
}

const LARGURA_MOBILE = 700; // mesmo corte de .grafico.grande em global.css

/** Em telas estreitas, o tooltip seguindo o dedo some pela borda do mapa
 *  (touch não tem "hover" pra reposicionar antes de tocar, então ele nasce
 *  perto da borda tocada e o confine empurra o conteúdo, cortando texto).
 *  Fixa centralizado no topo do mapa nesse caso; em telas largas, segue o
 *  cursor normalmente (mouse tem espaço de sobra pra o confine só entrar
 *  em ação perto das bordas). */
function posicionarTooltip(point, params, dom, rect, size) {
  if (window.innerWidth >= LARGURA_MOBILE) return point;
  const [largura] = size.contentSize;
  const [larguraMapa] = size.viewSize;
  return [Math.max(0, (larguraMapa - largura) / 2), 10];
}

let instancia = null;

/** Mapa coroplético de UM ano/métrica, para todos os municípios do RS.
 *  Redesenha a mesma instância se chamado de novo (troca de ano/métrica). */
export async function montarMapaMunicipios(elId, cultura, ano, metrica = "rendimento_kg_ha", aoClicar = null) {
  const el = document.getElementById(elId);
  try {
    const def = METRICAS_MAPA[metrica];
    const [municipios, fonte] = await Promise.all([
      buscarJSON("/data/municipios.json"),
      def.previsao
        ? linhasPrevisao(cultura, def.previsao)
        : buscarJSON(`/data/serie/${cultura}.json`).then((serie) => ({
          linhas: serie
            .filter((d) => d.ano === Number(ano) && d[metrica] != null)
            .map((d) => ({ codigo: d.codigo, valor: d[metrica] })),
        })),
    ]);
    await registrarMalha(municipios);
    const nomePorCodigo = new Map(municipios.map((m) => [m.codigo, m.nome]));
    const codigoPorNome = new Map(municipios.map((m) => [m.nome, m.codigo]));
    const dados = fonte.linhas
      .map((d) => ({ name: nomePorCodigo.get(d.codigo), value: d.valor }))
      .filter((d) => d.name);
    const fmtValor = def.fmt ?? ((v) => v.toLocaleString("pt-BR", { maximumFractionDigits: 0 }));

    const c = coresTema();
    const modo = ehModoEscuro() ? "escuro" : "claro";
    const rampa = def.previsao === "prob_quebra_20" ? RAMPA_RISCO[modo] : RAMPAS_SEQUENCIAIS[cultura][modo];
    const valores = dados.map((d) => d.value);
    const min = valores.length ? Math.min(...valores) : 0;
    const max = valores.length ? Math.max(...valores) : 1;

    if (!instancia) instancia = echarts.init(el);
    aoMudarTema(el, () => montarMapaMunicipios(elId, cultura, ano, metrica, aoClicar));
    ativarGuardaDeZoom(el);

    instancia.setOption({
      textStyle: { color: c.texto, fontFamily: "inherit" },
      tooltip: {
        trigger: "item",
        // Sem isso, em telas estreitas (mobile) o tooltip segue o dedo até a
        // borda do mapa e é cortado/empurrado pra fora da tela -- confine
        // trava dentro do container, e position centraliza no topo do mapa
        // em vez de seguir o toque, que já resolve o problema mesmo sem
        // confine ter efeito perfeito (ver posicionarTooltip abaixo).
        confine: true,
        position: posicionarTooltip,
        formatter: (p) => `${p.name}<br>${def.rotulo}: ${p.value == null || Number.isNaN(p.value) ? "sem dado" : fmtValor(p.value)}` +
          (aoClicar ? `<br><span style="opacity:.7">Clique para ver o município</span>` : ""),
      },
      visualMap: {
        // rótulos nas pontas da barra de cor (sem eles, a escala não diz nada)
        min, max, text: [fmtValor(max), fmtValor(min)], calculable: false,
        itemHeight: 120,
        inRange: { color: rampa },
        left: "left", bottom: 10,
        textStyle: { color: c.textoSuave },
      },
      series: [{
        name: def.rotulo,
        type: "map",
        map: NOME_MAPA,
        roam: true,
        scaleLimit: { min: 1, max: 8 },
        selectedMode: false,
        label: { show: false },
        // areaColor é o preenchimento-padrão de município SEM dado no ano
        // selecionado -- precisa ser visivelmente cinza/neutro, não a cor da
        // superfície (branco/preto do cartão), senão o município "some" no
        // fundo em vez de ler como "sem dado".
        itemStyle: { borderColor: c.borda, borderWidth: 0.5, areaColor: c.borda },
        emphasis: { label: { show: false }, itemStyle: { borderColor: c.texto, borderWidth: 1.2 } },
        data: dados,
      }],
    }, true);
    instancia.off("click");
    if (aoClicar) {
      instancia.on("click", (p) => {
        const codigo = codigoPorNome.get(p.name);
        if (codigo) aoClicar(codigo);
      });
    }
    observarRedimensionamento(instancia, el);
    return { anoPrevisao: fonte.ano ?? null };
  } catch (erro) {
    mostrarErro(el, erro);
  }
}
