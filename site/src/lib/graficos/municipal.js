import { echarts, aoMudarTema, observarRedimensionamento, coresTema, CORES_CULTURA } from "./base.js";
import { buscarJSON, mostrarErro } from "../dados.js";
import { anoSafra, rotuloSafra } from "../formato.js";

/** Série completa (todos os municípios x anos) de uma cultura -- cacheada por buscarJSON. */
export async function buscarSerieMunicipal(cultura) {
  return buscarJSON(`/data/serie/${cultura}.json`);
}

/** Linhas de previsão de UM município (todas as safras projetadas), ordenadas. */
export async function buscarPrevisaoMunicipio(cultura, codigo) {
  const { municipal } = await buscarJSON(`/data/previsoes/${cultura}.json`);
  return municipal.filter((d) => d.codigo === Number(codigo)).sort((a, b) => a.ano - b.ano);
}

let instancia = null;

const fmtKg = (v) => (v == null ? "—" : `${Math.round(v).toLocaleString("pt-BR")} kg/ha`);
const fmtHa = (v) => (v == null ? "—" : `${Math.round(v).toLocaleString("pt-BR")} ha`);

/** Área colhida (barra) + rendimento (linha) de UM município, com a previsão
 *  das próximas safras (mediana tracejada + faixa de 8 em 10 cenários).
 *  Redesenha a mesma instância se chamado de novo (troca de município). */
export async function montarSerieMunicipal(elId, cultura, codigo) {
  const el = document.getElementById(elId);
  try {
    const [serieCompleta, previsao] = await Promise.all([
      buscarSerieMunicipal(cultura),
      buscarPrevisaoMunicipio(cultura, codigo).catch(() => []),
    ]);
    const serie = serieCompleta.filter((d) => d.codigo === Number(codigo)).sort((a, b) => a.ano - b.ano);
    const c = coresTema();
    if (!instancia) instancia = echarts.init(el);
    aoMudarTema(el, () => montarSerieMunicipal(elId, cultura, codigo));

    if (serie.length === 0) {
      instancia.setOption({ title: { text: "Sem dados para este município.", left: "center", top: "middle", textStyle: { color: c.textoSuave, fontSize: 14 } } }, true);
      return;
    }

    const ultimoAno = serie.at(-1).ano;
    const futuro = previsao.filter((d) => d.ano > ultimoAno);
    const anos = [...serie.map((d) => d.ano), ...futuro.map((d) => d.ano)];
    const porAnoHist = new Map(serie.map((d) => [d.ano, d]));
    const porAnoPrev = new Map(futuro.map((d) => [d.ano, d]));
    const ultimoRend = serie.at(-1).rendimento_kg_ha;

    // previsão "nasce" no último ano observado, para parecer continuação da série
    const ancora = (a, campo) => (a === ultimoAno ? ultimoRend : porAnoPrev.get(a)?.[campo] ?? null);
    const p10 = anos.map((a) => ancora(a, "rend_p10"));
    const p50 = anos.map((a) => ancora(a, "rend_p50"));
    const p90 = anos.map((a) => ancora(a, "rend_p90"));
    const temPrevisao = futuro.length > 0 && ultimoRend != null;
    const cor = CORES_CULTURA[cultura];

    instancia.setOption({
      textStyle: { color: c.texto, fontFamily: "inherit" },
      grid: { left: 56, right: 56, top: 58, bottom: 30 },
      tooltip: {
        trigger: "axis", confine: true,
        formatter: (params) => {
          const a = anos[params[0].dataIndex];
          const h = porAnoHist.get(a);
          const p = porAnoPrev.get(a);
          const linhas = [`<strong>${rotuloSafra(cultura, a)}</strong>`];
          if (h) {
            linhas.push(`Área colhida: ${fmtHa(h.area_colhida_ha)}`, `Rendimento: ${fmtKg(h.rendimento_kg_ha)}`);
          } else if (p) {
            linhas.push(`Previsão (mais provável): ${fmtKg(p.rend_p50)}`,
              `8 de cada 10 cenários: ${fmtKg(p.rend_p10)} – ${fmtKg(p.rend_p90)}`);
          }
          return linhas.join("<br>");
        },
      },
      legend: {
        data: ["Área colhida (ha)", "Rendimento (kg/ha)", ...(temPrevisao ? ["Previsão", "8 em 10 cenários"] : [])],
        textStyle: { color: c.textoSuave }, top: 0,
        type: "scroll", // uma linha só -- em tela estreita, 2 linhas cobriam os nomes dos eixos
      },
      xAxis: { type: "category", data: anos.map((a) => anoSafra(cultura, a)), axisLine: { lineStyle: { color: c.borda } } },
      yAxis: [
        { type: "value", name: "ha", splitLine: { lineStyle: { color: c.borda } } },
        { type: "value", name: "kg/ha", splitLine: { show: false } },
      ],
      series: [
        { name: "Área colhida (ha)", type: "bar", yAxisIndex: 0, data: anos.map((a) => porAnoHist.get(a)?.area_colhida_ha ?? null), itemStyle: { color: c.borda } },
        {
          name: "Rendimento (kg/ha)", type: "line", yAxisIndex: 1, smooth: true,
          data: anos.map((a) => porAnoHist.get(a)?.rendimento_kg_ha ?? null),
          lineStyle: { color: cor, width: 2.5 }, itemStyle: { color: cor },
        },
        ...(temPrevisao ? [
          { name: "base-faixa", type: "line", yAxisIndex: 1, stack: "faixa", data: p10, lineStyle: { opacity: 0 }, showSymbol: false, silent: true },
          {
            name: "8 em 10 cenários", type: "line", yAxisIndex: 1, stack: "faixa",
            data: anos.map((_, i) => (p10[i] == null || p90[i] == null ? null : p90[i] - p10[i])),
            lineStyle: { opacity: 0 }, showSymbol: false, areaStyle: { color: cor, opacity: 0.15 },
            itemStyle: { color: cor, opacity: 0.35 },
          },
          {
            name: "Previsão", type: "line", yAxisIndex: 1, data: p50,
            lineStyle: { color: cor, width: 2.5, type: "dashed" }, itemStyle: { color: cor },
          },
        ] : []),
      ],
    }, true);
    observarRedimensionamento(instancia, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}
