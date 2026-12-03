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
    const fmtData = (iso) => iso.split("-").reverse().join("/");
    const rotuloAno = (d) => (d.parcial ? `${d.ano} (parcial)` : String(d.ano));
    // Ano parcial: barra esmaecida e listrada, ponto vazado -- o total cobre só
    // jan até d.ate e não é comparável a um ano cheio.
    const barra = (d) => (d.parcial
      ? { value: d.precip_total_mm, itemStyle: { color: "#4c72b0", opacity: 0.45, decal: { symbol: "rect", dashArrayX: [1, 0], dashArrayY: [3, 5], rotation: -Math.PI / 4, color: "rgba(255,255,255,0.35)" } } }
      : d.precip_total_mm);
    const ponto = (d) => (d.parcial ? { value: d.temp_media_c, symbol: "emptyCircle", itemStyle: { opacity: 0.6 } } : d.temp_media_c);
    const fmt = (v, casas) => (v == null ? "sem dado" : v.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas }));
    const c = coresTema();
    const inst = iniciar(el);
    aoMudarTema(el, () => montarSerieAnualClima(elId, notaElId));
    inst.setOption({
      textStyle: { color: c.texto, fontFamily: "inherit" },
      grid: { left: 56, right: 56, top: 44, bottom: 30 },
      tooltip: {
        trigger: "axis", confine: true,
        formatter: (params) => {
          const d = serie[params[0].dataIndex];
          const cab = d.parcial ? `<b>${d.ano}</b> — parcial, 1º/jan a ${fmtData(d.ate)}` : `<b>${d.ano}</b>`;
          return `${cab}<br>Precipitação total: ${fmt(d.precip_total_mm, 0)} mm<br>Temperatura média: ${fmt(d.temp_media_c, 1)} °C` +
            `<br><span style="opacity:.75">Média de ${d.n_estacoes} estações com o ano completo</span>`;
        },
      },
      legend: { data: ["Precipitação total (mm)", "Temperatura média (°C)"], textStyle: { color: c.textoSuave }, top: 0 },
      xAxis: { type: "category", data: serie.map(rotuloAno), axisLine: { lineStyle: { color: c.borda } } },
      yAxis: [
        { type: "value", name: "mm", splitLine: { lineStyle: { color: c.borda } } },
        { type: "value", name: "°C", splitLine: { show: false } },
      ],
      series: [
        { name: "Precipitação total (mm)", type: "bar", yAxisIndex: 0, data: serie.map(barra), itemStyle: { color: "#4c72b0" } },
        { name: "Temperatura média (°C)", type: "line", yAxisIndex: 1, smooth: true, data: serie.map(ponto), lineStyle: { color: "#c0522d", width: 2.5 }, itemStyle: { color: "#c0522d" } },
      ],
    });
    observarRedimensionamento(inst, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}
