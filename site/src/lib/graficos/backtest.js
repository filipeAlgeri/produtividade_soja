import { echarts, observarRedimensionamento, coresTema, CORES_CULTURA } from "./base.js";
import { buscarJSON, mostrarErro } from "../dados.js";

const ROTULOS_METODO = { modelo: "Modelo (clima)", so_tend: "Só tendência", persist: "Persistência (ano anterior)" };
const ORDEM_METODO = ["modelo", "so_tend", "persist"];

/** RMSE / MAE / viés do backtest walk-forward, por método -- menor é melhor
 *  em RMSE/MAE; viés perto de zero é melhor (não "menor"). */
export async function montarBacktest(elId, cultura) {
  const el = document.getElementById(elId);
  try {
    const { backtest } = await buscarJSON(`/data/previsoes/${cultura}.json`);
    const porMetodo = Object.fromEntries(backtest.rendimento_por_metodo.map((d) => [d.metodo, d]));
    const metodos = ORDEM_METODO.filter((m) => porMetodo[m]);
    const c = coresTema();
    const cor = CORES_CULTURA[cultura];
    const inst = echarts.init(el);
    inst.setOption({
      textStyle: { color: c.texto, fontFamily: "inherit" },
      grid: { left: 56, right: 24, top: 44, bottom: 30 },
      tooltip: { trigger: "axis", confine: true, valueFormatter: (v) => `${Math.round(v).toLocaleString("pt-BR")} kg/ha` },
      legend: { data: ["RMSE", "MAE", "Viés"], textStyle: { color: c.textoSuave }, top: 0 },
      xAxis: { type: "category", data: metodos.map((m) => ROTULOS_METODO[m] ?? m), axisLine: { lineStyle: { color: c.borda } } },
      yAxis: { type: "value", name: "kg/ha", splitLine: { lineStyle: { color: c.borda } } },
      series: [
        { name: "RMSE", type: "bar", data: metodos.map((m) => porMetodo[m].rmse), itemStyle: { color: cor } },
        { name: "MAE", type: "bar", data: metodos.map((m) => porMetodo[m].mae), itemStyle: { color: cor, opacity: 0.55 } },
        { name: "Viés", type: "bar", data: metodos.map((m) => porMetodo[m].vies), itemStyle: { color: c.textoSuave } },
      ],
    });
    observarRedimensionamento(inst, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}
