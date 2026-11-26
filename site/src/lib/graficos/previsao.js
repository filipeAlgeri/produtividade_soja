import { echarts, iniciar, aoMudarTema, observarRedimensionamento, coresTema, CORES_CULTURA } from "./base.js";
import { buscarJSON, mostrarErro } from "../dados.js";
import { anoSafra, rotuloSafra, fmtInt, fmtNum, fmtProb, textoFaixa, anosPrevisaoFuturos } from "../formato.js";
import { fmtData } from "../previsaoAtual.js";
import { buscarProvisorio, rotuloProvisorio, provisoriosNoEixo } from "../provisorio.js";

/** Rendimento histórico + previsão P10/P50/P90 dos próximos anos, num só
 *  gráfico -- o P50 e a faixa "nascem" exatamente no último ano observado,
 *  para a previsão parecer uma continuação da série, não um salto. */
export async function montarPrevisao(elId, cultura) {
  const el = document.getElementById(elId);
  try {
    const [estadual, previsaoBruta, provisorioBruto] = await Promise.all([
      buscarJSON(`/data/estadual/${cultura}.json`),
      buscarJSON(`/data/previsoes/${cultura}.json`),
      buscarProvisorio(cultura),
    ]);

    const ultimoAnoHist = Math.max(...estadual.map((d) => d.ano));
    const previsao = { ...previsaoBruta, estadual: anosPrevisaoFuturos(previsaoBruta.estadual, ultimoAnoHist) };
    const ultimoRendHist = estadual.find((d) => d.ano === ultimoAnoHist).rendimento_kg_ha;
    const anos = [...estadual.map((d) => d.ano), ...previsao.estadual.map((d) => d.ano)];
    // só os provisórios com ponto visível -- senão a legenda teria a série sem ponto
    const provisorio = { anos: provisoriosNoEixo(provisorioBruto.anos, anos) };

    const acha = (lista, ano) => lista.find((d) => d.ano === ano);
    const historico = anos.map((a) => (a <= ultimoAnoHist ? acha(estadual, a)?.rendimento_kg_ha ?? null : null));
    const p10 = anos.map((a) => (a === ultimoAnoHist ? ultimoRendHist : acha(previsao.estadual, a)?.rend_ponderado_p10 ?? null));
    const p50 = anos.map((a) => (a === ultimoAnoHist ? ultimoRendHist : acha(previsao.estadual, a)?.rend_ponderado_p50 ?? null));
    const p90 = anos.map((a) => (a === ultimoAnoHist ? ultimoRendHist : acha(previsao.estadual, a)?.rend_ponderado_p90 ?? null));
    const faixa = anos.map((_, i) => (p90[i] == null || p10[i] == null ? null : p90[i] - p10[i]));

    // previsão atualizada com o clima observado (nowcast), se houver
    const linhaNc = previsao.nowcast?.estadual?.[0];
    const nc = linhaNc ? { ano: linhaNc.ano, linha: linhaNc, corte: previsao.nowcast.corte } : null;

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
          const prov = provisorio.anos.find((p) => p.ano === anos[i]);
          if (prov) linhas.push(`<strong>${fmtInt(prov.rendimento_kg_ha)} kg/ha</strong> — ${rotuloProvisorio(prov)}`);
          if (nc && anos[i] === nc.ano) {
            linhas.push(`<strong>Atualizada (clima até ${fmtData(nc.corte)})</strong>: ${fmtInt(nc.linha.rend_ponderado_p50)} kg/ha`,
              `faixa ${fmtInt(nc.linha.rend_ponderado_p10)}–${fmtInt(nc.linha.rend_ponderado_p90)} kg/ha`);
          }
          return linhas.join("<br/>");
        },
      },
      legend: {
        data: ["Histórico", "Previsão (P50)", "Faixa P10–P90",
          ...(provisorio.anos.length ? ["Estimativa IBGE (provisória)"] : []), ...(nc ? ["Atualizada"] : [])],
        // o rótulo "Atualizada" só existe com nowcast -- montá-lo sem ele lançava
        // TypeError (nc é null em soja/milho) e derrubava o gráfico inteiro
        formatter: (n) => (n === "Atualizada" && nc ? `Atualizada (clima até ${fmtData(nc.corte)})`
          : { "Previsão (P50)": "Mais provável", "Faixa P10–P90": "8 em 10 cenários",
              "Estimativa IBGE (provisória)": "Estimativa IBGE (provisória)" }[n] ?? "Observado"),
        textStyle: { color: c.textoSuave }, top: 0, type: "scroll",
      },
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
        ...(provisorio.anos.length ? [{
          name: "Estimativa IBGE (provisória)", type: "scatter", symbol: "emptyCircle", symbolSize: 11, z: 4,
          data: anos.map((a) => provisorio.anos.find((p) => p.ano === a)?.rendimento_kg_ha ?? null),
          itemStyle: { color: cor, borderColor: cor, borderWidth: 2 },
        }] : []),
        ...(nc ? [{
          name: "Atualizada", type: "scatter", symbol: "diamond", symbolSize: 14, z: 5,
          data: anos.map((a) => (a === nc.ano ? nc.linha.rend_ponderado_p50 : null)),
          itemStyle: { color: c.texto, borderColor: cor, borderWidth: 2 },
        }] : []),
      ],
    });
    observarRedimensionamento(inst, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}

/** Bloco de texto "Atualizada com o clima já observado" (nowcast), com o
 *  ganho medido em safras passadas no mesmo ponto do calendário. Remove o
 *  container se não houver atualização para esta cultura. */
export async function montarAtualizacao(idContainer, cultura) {
  const el = document.getElementById(idContainer);
  try {
    const { nowcast: nc } = await buscarJSON(`/data/previsoes/${cultura}.json`);
    const l = nc?.estadual?.[0];
    if (!l) {
      el.remove();
      return;
    }
    const bt = Object.fromEntries((nc.backtest?.por_metodo ?? []).map((d) => [d.metodo, d]));
    const ganho = bt.nowcast && bt.climatologia
      ? `Em ${bt.nowcast.anos} safras passadas, atualizar a previsão no mesmo ponto do calendário reduziu o erro
         médio do número mais provável de ${fmtNum(bt.climatologia.erro_abs_p50_pct, 0)}% para
         ${fmtNum(bt.nowcast.erro_abs_p50_pct, 0)}%, e a faixa acertou ${Math.round(100 * bt.nowcast.cobertura)}% das safras
         (sem atualizar: ${Math.round(100 * bt.climatologia.cobertura)}%). A maior parte da incerteza que sobra vem
         do próprio modelo, não do clima.`
      : "";
    el.innerHTML = `
      <div class="aviso">
        <strong>Atualizada com o clima já observado</strong> (dados de satélite/reanálise da NASA POWER até
        ${fmtData(nc.corte)}, ${Math.round(100 * nc.fracao_observada)}% do período da safra):
        ${rotuloSafra(cultura, l.ano).toLowerCase()} — mais provável <strong>${fmtInt(l.rend_ponderado_p50)} kg/ha</strong>.
        ${textoFaixa(l.rend_ponderado_p10, l.rend_ponderado_p90)}.
        ${l.prob_quebra_20 != null ? `Chance de quebra (&gt;20% abaixo do mais provável): ${fmtProb(l.prob_quebra_20)}.` : ""}
        ${ganho}
      </div>`;
  } catch (erro) {
    console.error(erro);
    el.remove();
  }
}
