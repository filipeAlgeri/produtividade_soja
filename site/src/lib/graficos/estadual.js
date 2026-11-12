import { echarts, iniciar, aoMudarTema, observarRedimensionamento, coresTema, CORES_CULTURA } from "./base.js";
import { buscarJSON, mostrarErro } from "../dados.js";

async function buscarEstadual(cultura) {
  return buscarJSON(`/data/estadual/${cultura}.json`);
}

function baseOpcoes() {
  const c = coresTema();
  return {
    textStyle: { color: c.texto, fontFamily: "inherit" },
    grid: { left: 56, right: 56, top: 40, bottom: 60 },
    tooltip: { trigger: "axis", confine: true, valueFormatter: (v) => (v == null ? "—" : v.toLocaleString("pt-BR")) },
    dataZoom: [{ type: "inside" }, { type: "slider", height: 18, bottom: 8 }],
    xAxis: { type: "category", axisLine: { lineStyle: { color: c.borda } } },
  };
}

/** Área colhida (barra) + rendimento (linha), eixos duplos, série estadual histórica. */
export async function montarSerieEstadual(elId, cultura) {
  const el = document.getElementById(elId);
  try {
    const serie = await buscarEstadual(cultura);
    const anos = serie.map((d) => d.ano);
    const c = coresTema();
    const inst = iniciar(el);
    aoMudarTema(el, () => montarSerieEstadual(elId, cultura));
    inst.setOption({
      ...baseOpcoes(),
      legend: { data: ["Área colhida (ha)", "Rendimento (kg/ha)"], textStyle: { color: c.textoSuave }, top: 0 },
      xAxis: { ...baseOpcoes().xAxis, data: anos },
      yAxis: [
        { type: "value", name: "ha", splitLine: { lineStyle: { color: c.borda } } },
        { type: "value", name: "kg/ha", splitLine: { show: false } },
      ],
      series: [
        {
          name: "Área colhida (ha)", type: "bar", yAxisIndex: 0,
          data: serie.map((d) => d.area_colhida_ha), itemStyle: { color: c.borda },
        },
        {
          name: "Rendimento (kg/ha)", type: "line", yAxisIndex: 1, smooth: true,
          data: serie.map((d) => d.rendimento_kg_ha),
          lineStyle: { color: CORES_CULTURA[cultura], width: 2.5 },
          itemStyle: { color: CORES_CULTURA[cultura] },
        },
      ],
    });
    observarRedimensionamento(inst, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}

/** Valor da produção -- nominal x real (deflacionado pelo IPCA), estadual. */
export async function montarValorProducao(elId, cultura) {
  const el = document.getElementById(elId);
  try {
    const serie = await buscarEstadual(cultura);
    const anos = serie.map((d) => d.ano);
    const anoBase = Math.max(...anos);
    const rotuloReal = `Real (deflacionado p/ ${anoBase})`;
    const c = coresTema();
    const inst = iniciar(el);
    aoMudarTema(el, () => montarValorProducao(elId, cultura));
    inst.setOption({
      ...baseOpcoes(),
      legend: { data: ["Nominal", rotuloReal], textStyle: { color: c.textoSuave }, top: 0 },
      xAxis: { ...baseOpcoes().xAxis, data: anos },
      yAxis: { type: "value", name: "milhões de R$", axisLabel: { formatter: (v) => (v / 1000).toLocaleString("pt-BR") } },
      series: [
        {
          name: "Nominal", type: "line", smooth: true,
          data: serie.map((d) => d.valor_producao_nominal_mil_rs),
          lineStyle: { color: c.textoSuave, type: "dashed" }, itemStyle: { color: c.textoSuave },
        },
        {
          name: rotuloReal, type: "line", smooth: true,
          data: serie.map((d) => d.valor_producao_real_mil_rs),
          lineStyle: { color: CORES_CULTURA[cultura], width: 2.5 }, itemStyle: { color: CORES_CULTURA[cultura] },
        },
      ],
    });
    observarRedimensionamento(inst, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}

/** Preço implícito (valor / quantidade) -- nominal x real, só nível estadual. */
export async function montarPreco(elId, cultura) {
  const el = document.getElementById(elId);
  try {
    const serie = await buscarEstadual(cultura);
    const anos = serie.map((d) => d.ano);
    const anoBase = Math.max(...anos);
    const rotuloReal = `Real (deflacionado p/ ${anoBase})`;
    const c = coresTema();
    const inst = iniciar(el);
    aoMudarTema(el, () => montarPreco(elId, cultura));
    inst.setOption({
      ...baseOpcoes(),
      legend: { data: ["Nominal", rotuloReal], textStyle: { color: c.textoSuave }, top: 0 },
      xAxis: { ...baseOpcoes().xAxis, data: anos },
      yAxis: { type: "value", name: "R$/t" },
      series: [
        {
          name: "Nominal", type: "line", smooth: true,
          data: serie.map((d) => d.preco_implicito_nominal_rs_t),
          lineStyle: { color: c.textoSuave, type: "dashed" }, itemStyle: { color: c.textoSuave },
        },
        {
          name: rotuloReal, type: "line", smooth: true,
          data: serie.map((d) => d.preco_implicito_real_rs_t),
          lineStyle: { color: CORES_CULTURA[cultura], width: 2.5 }, itemStyle: { color: CORES_CULTURA[cultura] },
        },
      ],
    });
    observarRedimensionamento(inst, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}
