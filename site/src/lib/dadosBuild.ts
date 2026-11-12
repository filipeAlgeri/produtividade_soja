// Só no build (frontmatter do Astro): lê um JSON do contrato direto de
// public/data/ (gerado por build_dados.py antes do `astro build`). Usado para
// renderizar no HTML o que não muda entre visitas -- sem "Carregando…", sem
// salto de layout, e indexável por buscador. Retorna null se o arquivo não
// existir (o script do navegador então busca e renderiza, como antes).
import { readFileSync } from "node:fs";
import { join } from "node:path";

export function lerDado<T = any>(caminho: string): T | null {
  try {
    return JSON.parse(readFileSync(join(process.cwd(), "public/data", caminho), "utf-8"));
  } catch {
    return null;
  }
}
