import { echarts, iniciar, aoMudarTema, observarRedimensionamento, coresTema } from "./base.js";
import { buscarJSON, mostrarErro } from "../dados.js";

const MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];

/** Climatologia mensal do RS: faixa P10-P90 de chuva (barra empilhada com
 *  base invisível) + mediana de chuva + temperatura média (linha, eixo 2). */
export async function montarClimatologia(elId) {
  const el = document.getElementById(elId);
  try {
    const { climatologia_mensal: clima, ano_inicio_climatologia: anoInicio } = await buscarJSON("/data/clima/estadual.json");
    const c = coresTema();
    const inst = iniciar(el);
    aoMudarTema(el, () => montarClimatologia(elId));
    inst.setOption({
      textStyle: { color: c.texto, fontFamily: "inherit" },
      grid: { left: 56, right: 56, top: 44, bottom: 30 },
      tooltip: {
        trigger: "axis",
        confine: true,
        formatter: (params) => {
          const p = params.find((x) => x.seriesName === "Faixa P10–P90");
          const med = params.find((x) => x.seriesName === "Mediana de chuva");
          const temp = params.find((x) => x.seriesName === "Temperatura média");
          const base = p ? p.data + clima[p.dataIndex].precip_mm_p10 : null;
          return [
            `<strong>${params[0].axisValue}</strong>`,
            med ? `Chuva mediana: ${med.data.toLocaleString("pt-BR")} mm` : "",
            p ? `Faixa (P10–P90): ${clima[p.dataIndex].precip_mm_p10.toLocaleString("pt-BR")}–${base.toLocaleString("pt-BR")} mm` : "",
            temp ? `Temperatura média: ${temp.data.toLocaleString("pt-BR")} °C` : "",
          ].filter(Boolean).join("<br/>");
        },
      },
      legend: { data: ["Faixa P10–P90", "Mediana de chuva", "Temperatura média"], textStyle: { color: c.textoSuave }, top: 0 },
      xAxis: { type: "category", data: MESES, axisLine: { lineStyle: { color: c.borda } } },
      yAxis: [
        { type: "value", name: "mm", splitLine: { lineStyle: { color: c.borda } } },
        { type: "value", name: "°C", splitLine: { show: false } },
      ],
      series: [
        {
          name: "base", type: "bar", stack: "precip", yAxisIndex: 0,
          data: clima.map((m) => m.precip_mm_p10),
          itemStyle: { color: "transparent" }, tooltip: { show: false }, silent: true,
        },
        {
          name: "Faixa P10–P90", type: "bar", stack: "precip", yAxisIndex: 0,
          data: clima.map((m) => m.precip_mm_p90 - m.precip_mm_p10),
          itemStyle: { color: c.borda },
        },
        {
          name: "Mediana de chuva", type: "scatter", yAxisIndex: 0, symbolSize: 8,
          data: clima.map((m) => m.precip_mm_mediana), itemStyle: { color: "#4c72b0" },
        },
        {
          name: "Temperatura média", type: "line", yAxisIndex: 1, smooth: true,
          data: clima.map((m) => m.temp_media_c),
          lineStyle: { color: "#c0522d", width: 2.5 }, itemStyle: { color: "#c0522d" },
        },
      ],
    });
    observarRedimensionamento(inst, el);

    const notaEl = document.getElementById(`${elId}-nota`);
    if (notaEl) notaEl.textContent = `Climatologia calculada com dados de ${anoInicio}–presente (período com painel de estações mais estável).`;
  } catch (erro) {
    mostrarErro(el, erro);
  }
}

/** Precipitação total e temperatura média do RS, por ano (a partir do mesmo
 *  corte da climatologia mensal -- ver nota em montar_clima_estadual, no
 *  build_dados.py, sobre por que não começa em 2000). */
export async function montarSerieAnualClima(elId, notaElId) {
  const el = document.getElementById(elId);
  try {
    const { serie_anual: serie } = await buscarJSON("/data/clima/estadual.json");
    if (notaElId) {
      const notaEl = document.getElementById(notaElId);
      if (notaEl) notaEl.textContent = `Precipitação total e temperatura média do estado, ${serie[0].ano}–${serie[serie.length - 1].ano}.`;
    }
    const c = coresTema();
    const inst = iniciar(el);
    aoMudarTema(el, () => montarSerieAnualClima(elId, notaElId));
    inst.setOption({
      textStyle: { color: c.texto, fontFamily: "inherit" },
      grid: { left: 56, right: 56, top: 44, bottom: 30 },
      tooltip: { trigger: "axis", confine: true },
      legend: { data: ["Precipitação total (mm)", "Temperatura média (°C)"], textStyle: { color: c.textoSuave }, top: 0 },
      xAxis: { type: "category", data: serie.map((d) => d.ano), axisLine: { lineStyle: { color: c.borda } } },
      yAxis: [
        { type: "value", name: "mm", splitLine: { lineStyle: { color: c.borda } } },
        { type: "value", name: "°C", splitLine: { show: false } },
      ],
      series: [
        { name: "Precipitação total (mm)", type: "bar", yAxisIndex: 0, data: serie.map((d) => d.precip_total_mm), itemStyle: { color: "#4c72b0" } },
        { name: "Temperatura média (°C)", type: "line", yAxisIndex: 1, smooth: true, data: serie.map((d) => d.temp_media_c), lineStyle: { color: "#c0522d", width: 2.5 }, itemStyle: { color: "#c0522d" } },
      ],
    });
    observarRedimensionamento(inst, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}
