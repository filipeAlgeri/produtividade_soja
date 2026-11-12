// Download de CSV gerado no navegador, no formato que o Excel em português
// abre direto com duplo clique: separador ";", vírgula decimal e BOM UTF-8
// (sem o BOM, acentos de nomes de município saem quebrados no Excel).
import { anoSafra } from "./formato.js";

function celula(v) {
  if (v === null || v === undefined || (typeof v === "number" && Number.isNaN(v))) return "";
  if (typeof v === "number") return String(v).replace(".", ",");
  const t = String(v);
  return /[";\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
}

/** colunas: [{ rotulo, valor: (linha) => any }] */
export function baixarCSV(nomeArquivo, colunas, linhas) {
  const texto = [
    colunas.map((c) => celula(c.rotulo)).join(";"),
    ...linhas.map((l) => colunas.map((c) => celula(c.valor(l))).join(";")),
  ].join("\r\n");
  const blob = new Blob(["﻿" + texto], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: nomeArquivo });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Colunas da série histórica municipal (serie/<cultura>.json). */
export function colunasSerie(cultura, nomePorCodigo) {
  return [
    { rotulo: "Município", valor: (l) => nomePorCodigo.get(l.codigo) ?? "" },
    { rotulo: "Código IBGE", valor: (l) => l.codigo },
    { rotulo: "Safra", valor: (l) => anoSafra(cultura, l.ano) },
    { rotulo: "Área plantada (ha)", valor: (l) => l.area_plantada_ha },
    { rotulo: "Área colhida (ha)", valor: (l) => l.area_colhida_ha },
    { rotulo: "Produção (t)", valor: (l) => l.producao_t },
    { rotulo: "Rendimento (kg/ha)", valor: (l) => l.rendimento_kg_ha },
    { rotulo: "Valor da produção (mil R$ nominais)", valor: (l) => l.valor_producao_nominal_mil_rs },
    { rotulo: "Valor da produção (mil R$ do último ano, IPCA)", valor: (l) => l.valor_producao_real_mil_rs },
    { rotulo: "Chuva na janela crítica (mm)", valor: (l) => l.precip_critico_mm },
    { rotulo: "Temp. máxima média na janela crítica (°C)", valor: (l) => l.temp_max_critico_c },
    { rotulo: "Dias secos na janela crítica", valor: (l) => l.dias_secos_critico_d },
    { rotulo: "Dias de calor na janela crítica", valor: (l) => l.dias_calor_critico_d },
    { rotulo: "Anomalia de chuva no ciclo (mm)", valor: (l) => l.precip_ciclo_anom_mm },
  ];
}

/** Colunas da previsão municipal (previsoes/<cultura>.json -> municipal). */
export function colunasPrevisao(cultura, nomePorCodigo) {
  return [
    { rotulo: "Município", valor: (l) => nomePorCodigo.get(l.codigo) ?? "" },
    { rotulo: "Código IBGE", valor: (l) => l.codigo },
    { rotulo: "Safra", valor: (l) => anoSafra(cultura, l.ano) },
    { rotulo: "Rendimento P10 (kg/ha)", valor: (l) => l.rend_p10 },
    { rotulo: "Rendimento mais provável P50 (kg/ha)", valor: (l) => l.rend_p50 },
    { rotulo: "Rendimento P90 (kg/ha)", valor: (l) => l.rend_p90 },
    { rotulo: "Chance de quebra >20% abaixo do P50 (%)", valor: (l) => (l.prob_quebra_20 == null ? null : Math.round(l.prob_quebra_20 * 100)) },
    { rotulo: "Área colhida projetada (ha)", valor: (l) => l.area_colhida_ha_p50 },
    { rotulo: "Produção P10 (t)", valor: (l) => l.prod_t_p10 },
    { rotulo: "Produção P50 (t)", valor: (l) => l.prod_t_p50 },
    { rotulo: "Produção P90 (t)", valor: (l) => l.prod_t_p90 },
  ];
}
