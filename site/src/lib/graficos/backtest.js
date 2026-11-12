import { echarts, observarRedimensionamento, coresTema, CORES_CULTURA } from "./base.js";
import { buscarJSON, mostrarErro } from "../dados.js";
import { anoSafra, fmtNum } from "../formato.js";

const ROTULOS_METODO = {
  modelo: "Modelo (com clima)",
  so_tend: "Só tendência (sem clima)",
  persist: "Repetir a safra anterior",
};

/** Erro % na produção estadual por safra de teste (backtest walk-forward),
 *  modelo x baseline "só tendência" -- mais fácil de ler para quem não é
 *  estatístico do que RMSE/MAE em kg/ha no nível municipal. Preenche também
 *  um resumo em texto (erro médio absoluto de cada método) em `idResumo`. */
export async function montarBacktest(elId, cultura, idResumo) {
  const el = document.getElementById(elId);
  try {
    const { backtest } = await buscarJSON(`/data/previsoes/${cultura}.json`);
    const linhas = backtest.producao_estadual_por_ano ?? [];
    const anos = [...new Set(linhas.map((d) => d.ano))].sort((a, b) => a - b);
    const erro = (metodo, ano) => linhas.find((d) => d.metodo === metodo && d.ano === ano)?.erro_pct ?? null;
    const mediaAbs = (metodo) => {
      const v = anos.map((a) => erro(metodo, a)).filter((x) => x != null);
      return v.length ? v.reduce((s, x) => s + Math.abs(x), 0) / v.length : null;
    };

    if (idResumo) {
      const resumo = document.getElementById(idResumo);
      const partes = Object.keys(ROTULOS_METODO)
        .map((m) => [m, mediaAbs(m)])
        .filter(([, v]) => v != null)
        .map(([m, v]) => `${ROTULOS_METODO[m].toLowerCase()}: <strong>${fmtNum(v, 1)}%</strong>`);
      if (partes.length) {
        resumo.insertAdjacentHTML("beforeend",
          ` Erro médio (para mais ou para menos), safras ${anoSafra(cultura, anos[0])} a ${anoSafra(cultura, anos.at(-1))} — ${partes.join(" · ")}.`);
      }
    }

    const c = coresTema();
    const cor = CORES_CULTURA[cultura];
    const inst = echarts.init(el);
    const fmtPct = (v) => (v == null ? "—" : `${v > 0 ? "+" : ""}${fmtNum(v, 1)}%`);
    inst.setOption({
      textStyle: { color: c.texto, fontFamily: "inherit" },
      grid: { left: 56, right: 24, top: 44, bottom: 30 },
      tooltip: { trigger: "axis", confine: true, valueFormatter: fmtPct },
      legend: { data: [ROTULOS_METODO.modelo, ROTULOS_METODO.so_tend], textStyle: { color: c.textoSuave }, top: 0 },
      xAxis: {
        type: "category", data: anos.map((a) => anoSafra(cultura, a)),
        axisLine: { lineStyle: { color: c.borda } },
      },
      yAxis: {
        type: "value", name: "erro %",
        axisLabel: { formatter: (v) => `${v}%` },
        splitLine: { lineStyle: { color: c.borda } },
      },
      series: [
        { name: ROTULOS_METODO.modelo, type: "bar", data: anos.map((a) => erro("modelo", a)), itemStyle: { color: cor } },
        { name: ROTULOS_METODO.so_tend, type: "bar", data: anos.map((a) => erro("so_tend", a)), itemStyle: { color: c.borda } },
      ],
    });
    observarRedimensionamento(inst, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}
