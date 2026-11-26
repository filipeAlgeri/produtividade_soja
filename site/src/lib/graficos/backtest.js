import { echarts, iniciar, aoMudarTema, observarRedimensionamento, coresTema, CORES_CULTURA } from "./base.js";
import { buscarJSON, mostrarErro } from "../dados.js";
import { anoSafra, rotuloSafra, fmtNum } from "../formato.js";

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
      if (partes.length && !resumo.dataset.preenchido) {
        resumo.dataset.preenchido = "1";
        resumo.insertAdjacentHTML("beforeend",
          ` Erro médio (para mais ou para menos), safras ${anoSafra(cultura, anos[0])} a ${anoSafra(cultura, anos.at(-1))} — ${partes.join(" · ")}.`);
      }
    }

    const c = coresTema();
    const cor = CORES_CULTURA[cultura];
    const inst = iniciar(el);
    aoMudarTema(el, () => montarBacktest(elId, cultura, idResumo));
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

/** Teste da FAIXA: para cada safra passada, a faixa P10–P90 que o modelo
 *  teria publicado antes da safra (clima sorteado, como numa previsão real)
 *  x o rendimento estadual colhido. Ponto fora da barra = a faixa errou. */
export async function montarCalibracao(elId, cultura, idResumo) {
  const el = document.getElementById(elId);
  try {
    const { backtest } = await buscarJSON(`/data/previsoes/${cultura}.json`);
    const cal = backtest.calibracao?.rendimento;
    if (!cal) {
      el.closest(".cartao")?.remove();
      return;
    }
    const linhas = cal.por_ano;
    const fora = linhas.filter((d) => !d.dentro_p10_p90);
    const abaixo = fora.filter((d) => d.obs < d.p10).map((d) => anoSafra(cultura, d.ano));
    const acima = fora.filter((d) => d.obs > d.p90).map((d) => anoSafra(cultura, d.ano));

    if (idResumo) {
      const partes = [];
      if (abaixo.length) partes.push(`abaixo da faixa em ${abaixo.join(", ")}`);
      if (acima.length) partes.push(`acima em ${acima.join(", ")}`);
      document.getElementById(idResumo).innerHTML =
        `Teste da faixa: nas safras ${anoSafra(cultura, cal.ano_inicio)} a ${anoSafra(cultura, cal.ano_fim)}, o rendimento colhido ` +
        `caiu dentro da faixa prevista em <strong>${cal.anos_dentro_da_faixa} de ${cal.anos_testados}</strong> ` +
        `(se a faixa fosse perfeita, seriam cerca de ${Math.round(cal.anos_testados * 0.8)}).` +
        (partes.length ? ` Ficou ${partes.join("; ")}.` : "") +
        (abaixo.length > acima.length
          ? " Ou seja: em quebras fortes por seca, o resultado real pode ficar abaixo até do cenário pessimista."
          : "");
    }

    const c = coresTema();
    const cor = CORES_CULTURA[cultura];
    const categorias = linhas.map((d) => anoSafra(cultura, d.ano));
    const inst = iniciar(el);
    aoMudarTema(el, () => montarCalibracao(elId, cultura, idResumo));
    const fmt = (v) => `${Math.round(v).toLocaleString("pt-BR")} kg/ha`;
    inst.setOption({
      textStyle: { color: c.texto, fontFamily: "inherit" },
      grid: { left: 64, right: 24, top: 44, bottom: 30 },
      tooltip: {
        trigger: "axis", confine: true,
        formatter: (params) => {
          const d = linhas[params[0].dataIndex];
          return `<strong>${rotuloSafra(cultura, d.ano)}</strong><br>` +
            `Faixa prevista: ${fmt(d.p10)} – ${fmt(d.p90)}<br>` +
            `Colhido: ${fmt(d.obs)} ${d.dentro_p10_p90 ? "(dentro)" : "(fora)"}`;
        },
      },
      legend: {
        data: ["Faixa prevista (8 em 10 cenários)", "Colhido"],
        textStyle: { color: c.textoSuave }, top: 0,
      },
      xAxis: { type: "category", data: categorias, axisLine: { lineStyle: { color: c.borda } } },
      yAxis: {
        type: "value", name: "kg/ha",
        axisLabel: { formatter: (v) => v.toLocaleString("pt-BR") },
        splitLine: { lineStyle: { color: c.borda } },
      },
      series: [
        // barra flutuante: base invisível até o P10 + segmento P10–P90
        { name: "base", type: "bar", stack: "faixa", data: linhas.map((d) => d.p10), itemStyle: { color: "transparent" }, tooltip: { show: false }, silent: true },
        {
          name: "Faixa prevista (8 em 10 cenários)", type: "bar", stack: "faixa", barWidth: "45%",
          data: linhas.map((d) => d.p90 - d.p10), itemStyle: { color: cor, opacity: 0.3 },
        },
        {
          name: "Colhido", type: "scatter", symbolSize: 10,
          data: linhas.map((d) => ({
            value: d.obs,
            itemStyle: d.dentro_p10_p90
              ? { color: c.texto }
              : { color: c.superficie, borderColor: "#c0392b", borderWidth: 2.5 },
          })),
          itemStyle: { color: c.texto },
        },
      ],
    });
    observarRedimensionamento(inst, el);
  } catch (erro) {
    mostrarErro(el, erro);
  }
}

/** "Previsões que já dá para conferir": safras projetadas sem o modelo ter
 *  visto o resultado, comparadas com a estimativa da CONAB (na escala do
 *  SIDRA). Esconde a seção inteira se não houver nada para conferir. */
export async function montarConferenciaConab(idContainer, cultura) {
  const el = document.getElementById(idContainer);
  try {
    const { backtest } = await buscarJSON(`/data/previsoes/${cultura}.json`);
    // v1.4.0: backtest.conferencia (PAM > LSPA > CONAB); antes, só CONAB
    const linhas = backtest.conferencia
      ?? (backtest.conferencia_conab?.por_ano ?? []).map((d) => ({ ...d, fonte: "CONAB", observado_kg_ha: d.equivalente_sidra_kg_ha }));
    if (!linhas.length) {
      el.remove();
      return;
    }
    const FONTES = { PAM: "IBGE (oficial)", LSPA: "IBGE (provisória)", CONAB: "CONAB (ajustada)" };
    const kg = (v) => Math.round(v).toLocaleString("pt-BR");
    const dentro = linhas.filter((d) => d.dentro_p10_p90).length;
    el.innerHTML = `
      <h3>Previsões que já dá para conferir</h3>
      <p class="legenda">
        Safras que o modelo previu <em>sem ter visto o resultado</em>, contra o melhor
        dado disponível de cada uma: o oficial do IBGE (PAM), a estimativa provisória do
        IBGE (LSPA) enquanto o oficial não sai, ou a CONAB ajustada à escala do IBGE.
        Resultado: <strong>${dentro} de ${linhas.length}</strong> dentro da faixa.
      </p>
      <div class="tabela-caixa">
        <table class="tabela-dados">
          <thead><tr>
            <th>Safra</th><th>Colhido</th><th>Fonte</th><th>Previsto com dados até</th><th>Previsão mais provável</th>
            <th>Faixa (8 em 10 cenários)</th><th>Erro da previsão</th><th>Na faixa?</th>
          </tr></thead>
          <tbody>${linhas.map((d) => `<tr>
            <td>${anoSafra(cultura, d.ano)}</td>
            <td>${kg(d.observado_kg_ha)} kg/ha</td>
            <td>${FONTES[d.fonte] ?? d.fonte}</td>
            <td>${d.treino != null ? `safra ${anoSafra(cultura, d.treino)}` : "—"}</td>
            <td>${kg(d.p50)} kg/ha</td>
            <td>${kg(d.p10)} – ${kg(d.p90)}</td>
            <td>${d.erro_p50_pct > 0 ? "+" : ""}${fmtNum(d.erro_p50_pct, 1)}%</td>
            <td>${d.dentro_p10_p90 ? "sim" : "<strong>não</strong>"}</td>
          </tr>`).join("")}</tbody>
        </table>
      </div>`;
  } catch (erro) {
    console.error(erro);
    el.remove();
  }
}
