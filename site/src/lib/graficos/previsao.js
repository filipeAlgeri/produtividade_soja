import { echarts, iniciar, aoMudarTema, observarRedimensionamento, coresTema, CORES_CULTURA } from "./base.js";
import { buscarJSON, mostrarErro } from "../dados.js";
import { anoSafra, rotuloSafra } from "../formato.js";

/** Rendimento histórico + previsão P10/P50/P90 dos próximos anos, num só
 *  gráfico -- o P50 e a faixa "nascem" exatamente no último ano observado,
 *  para a previsão parecer uma continuação da série, não um salto. */
export async function montarPrevisao(elId, cultura) {
  const el = document.getElementById(elId);
  try {
    const [estadual, previsao] = await Promise.all([
      buscarJSON(`/data/estadual/${cultura}.json`),
      buscarJSON(`/data/previsoes/${cultura}.json`),
    ]);

    const ultimoAnoHist = Math.max(...estadual.map((d) => d.ano));
    const ultimoRendHist = estadual.find((d) => d.ano === ultimoAnoHist).rendimento_kg_ha;
    const anos = [...estadual.map((d) => d.ano), ...previsao.estadual.map((d) => d.ano)];

    const acha = (lista, ano) => lista.find((d) => d.ano === ano);
    const historico = anos.map((a) => (a <= ultimoAnoHist ? acha(estadual, a)?.rendimento_kg_ha ?? null : null));
    const p10 = anos.map((a) => (a === ultimoAnoHist ? ultimoRendHist : acha(previsao.estadual, a)?.rend_ponderado_p10 ?? null));
    const p50 = anos.map((a) => (a === ultimoAnoHist ? ultimoRendHist : acha(previsao.estadual, a)?.rend_ponderado_p50 ?? null));
    const p90 = anos.map((a) => (a === ultimoAnoHist ? ultimoRendHist : acha(previsao.estadual, a)?.rend_ponderado_p90 ?? null));
    const faixa = anos.map((_, i) => (p90[i] == null || p10[i] == null ? null : p90[i] - p10[i]));

    const c = coresTema();
    const cor = CORES_CULTURA[cultura];
    const inst = iniciar(el);
    aoMudarTema(el, () => montarPrevisao(elId, cultura));
    inst.setOption({
      textStyle: { color: c.texto, fontFamily: "inherit" },
      grid: { left: 56, right: 24, top: 44, bottom: 30 },
      tooltip: {
        trigger: "axis",
        confine: true,
        formatter: (params) => {
          const porNome = Object.fromEntries(params.map((p) => [p.seriesName, p.data]));
          const i = params[0].dataIndex;
          const linhas = [`<strong>${rotuloSafra(cultura, anos[i])}</strong>`];
          if (porNome["Histórico"] != null) linhas.push(`Observado: ${Math.round(porNome["Histórico"]).toLocaleString("pt-BR")} kg/ha`);
          if (porNome["Previsão (P50)"] != null && anos[i] !== ultimoAnoHist) linhas.push(`Mais provável: ${Math.round(porNome["Previsão (P50)"]).toLocaleString("pt-BR")} kg/ha`);
          if (p10[i] != null && p90[i] != null && anos[i] !== ultimoAnoHist) {
            linhas.push(`8 de cada 10 cenários: ${Math.round(p10[i]).toLocaleString("pt-BR")}–${Math.round(p90[i]).toLocaleString("pt-BR")} kg/ha`);
          }
          return linhas.join("<br/>");
        },
      },
      legend: { data: ["Histórico", "Previsão (P50)", "Faixa P10–P90"], formatter: (n) => ({ "Previsão (P50)": "Mais provável", "Faixa P10–P90": "8 em 10 cenários" }[n] ?? "Observado"), textStyle: { color: c.textoSuave }, top: 0 },
      xAxis: { type: "category", data: anos.map((a) => anoSafra(cultura, a)), axisLine: { lineStyle: { color: c.borda } } },
      yAxis: { type: "value", name: "kg/ha", splitLine: { lineStyle: { color: c.borda } } },
      series: [
        { name: "base-faixa", type: "line", stack: "faixa", data: p10, lineStyle: { opacity: 0 }, showSymbol: false, tooltip: { show: false } },
        {
          name: "Faixa P10–P90", type: "line", stack: "faixa", data: faixa,
          lineStyle: { opacity: 0 }, showSymbol: false, areaStyle: { color: cor, opacity: 0.15 },
          itemStyle: { color: cor, opacity: 0.35 }, // ícone da legenda na cor da cultura
        },
        { name: "Histórico", type: "line", data: historico, lineStyle: { color: cor, width: 2.5 }, itemStyle: { color: cor } },
        { name: "Previsão (P50)", type: "line", data: p50, lineStyle: { color: cor, width: 2.5, type: "dashed" }, itemStyle: { color: cor } },
      ],
    });
    observarRedimensionamento(inst, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}
