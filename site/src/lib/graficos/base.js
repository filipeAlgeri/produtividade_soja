// Import modular do ECharts (só os módulos usados no site, não o pacote
// inteiro) -- registrado uma vez, reaproveitado por todo gráfico da página.
import * as echarts from "echarts/core";
import { LineChart, BarChart, ScatterChart, CustomChart, MapChart } from "echarts/charts";
import {
  GridComponent, TooltipComponent, LegendComponent,
  DataZoomComponent, TitleComponent, MarkLineComponent,
  GeoComponent, VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([
  LineChart, BarChart, ScatterChart, CustomChart, MapChart,
  GridComponent, TooltipComponent, LegendComponent,
  DataZoomComponent, TitleComponent, MarkLineComponent,
  GeoComponent, VisualMapComponent,
  CanvasRenderer,
]);

export { echarts };

/** Redesenha o gráfico quando o container muda de tamanho (ex.: janela redimensionada). */
// Um observer por elemento: os gráficos que redesenham a mesma instância
// (troca de ano/métrica/município) chamam esta função a cada redesenho -- sem
// essa guarda, cada troca empilhava mais um ResizeObserver no mesmo nó.
const observados = new WeakSet();
export function observarRedimensionamento(instancia, elemento) {
  if (observados.has(elemento)) return;
  observados.add(elemento);
  const ro = new ResizeObserver(() => instancia.resize());
  ro.observe(elemento);
}

/** Lê as cores do tema (claro/escuro) direto das custom properties do CSS,
 *  para o gráfico ECharts (que não herda CSS) acompanhar o tema da página. */
export function coresTema() {
  const raiz = getComputedStyle(document.documentElement);
  const pega = (nome) => raiz.getPropertyValue(nome).trim();
  return {
    texto: pega("--cor-texto"),
    textoSuave: pega("--cor-texto-suave"),
    borda: pega("--cor-borda"),
    superficie: pega("--cor-superficie"),
  };
}

export const CORES_CULTURA = { soja: "#2c7a3f", milho: "#e08e2a", trigo: "#4c72b0" };


/** Instância do ECharts do elemento -- reaproveita a existente (redesenho por
 *  troca de tema, por exemplo) em vez de criar outra no mesmo nó. */
export function iniciar(el) {
  return echarts.getInstanceByDom(el) ?? echarts.init(el);
}

// Os gráficos leem as cores do tema (coresTema) só na hora de montar. Quando
// o sistema troca claro <-> escuro com a página aberta, o CSS muda sozinho
// mas o canvas do ECharts não: cada gráfico registra aqui como se redesenhar
// (com os argumentos da última montagem) e um único listener refaz todos.
const redesenhos = new Map();
let ouvindoTema = false;
export function aoMudarTema(el, redesenhar) {
  redesenhos.set(el, redesenhar);
  if (ouvindoTema || !window.matchMedia) return;
  ouvindoTema = true;
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    for (const fn of redesenhos.values()) fn();
  });
}
