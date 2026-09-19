import { echarts, observarRedimensionamento, coresTema, CORES_CULTURA } from "./base.js";
import { buscarJSON, mostrarErro } from "../dados.js";

/** Série completa (todos os municípios x anos) de uma cultura -- cacheada por buscarJSON. */
export async function buscarSerieMunicipal(cultura) {
  return buscarJSON(`/data/serie/${cultura}.json`);
}

let instancia = null;

/** Área colhida (barra) + rendimento (linha) de UM município. Redesenha a
 *  mesma instância se chamado de novo (troca de município no seletor). */
export async function montarSerieMunicipal(elId, cultura, codigo) {
  const el = document.getElementById(elId);
  try {
    const serieCompleta = await buscarSerieMunicipal(cultura);
    const serie = serieCompleta.filter((d) => d.codigo === Number(codigo)).sort((a, b) => a.ano - b.ano);
    const c = coresTema();
    if (!instancia) instancia = echarts.init(el);

    if (serie.length === 0) {
      instancia.setOption({ title: { text: "Sem dados para este município.", left: "center", top: "middle", textStyle: { color: c.textoSuave, fontSize: 14 } } }, true);
      return;
    }

    instancia.setOption({
      textStyle: { color: c.texto, fontFamily: "inherit" },
      grid: { left: 56, right: 56, top: 40, bottom: 30 },
      tooltip: { trigger: "axis", confine: true, valueFormatter: (v) => (v == null ? "—" : v.toLocaleString("pt-BR")) },
      legend: { data: ["Área colhida (ha)", "Rendimento (kg/ha)"], textStyle: { color: c.textoSuave }, top: 0 },
      xAxis: { type: "category", data: serie.map((d) => d.ano), axisLine: { lineStyle: { color: c.borda } } },
      yAxis: [
        { type: "value", name: "ha", splitLine: { lineStyle: { color: c.borda } } },
        { type: "value", name: "kg/ha", splitLine: { show: false } },
      ],
      series: [
        { name: "Área colhida (ha)", type: "bar", yAxisIndex: 0, data: serie.map((d) => d.area_colhida_ha), itemStyle: { color: c.borda } },
        {
          name: "Rendimento (kg/ha)", type: "line", yAxisIndex: 1, smooth: true,
          data: serie.map((d) => d.rendimento_kg_ha),
          lineStyle: { color: CORES_CULTURA[cultura], width: 2.5 }, itemStyle: { color: CORES_CULTURA[cultura] },
        },
      ],
    }, true);
    observarRedimensionamento(instancia, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}
