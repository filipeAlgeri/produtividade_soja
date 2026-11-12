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

