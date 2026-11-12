// Só no build (frontmatter do Astro): lê o período da série de
// public/data/meta.json, que build_dados.py gera antes do `astro build`
// (ver o script deploy:build). Assim o "2000–2024" do texto não envelhece a
// cada atualização anual dos dados.
import { readFileSync } from "node:fs";
import { join } from "node:path";

export function periodoHistorico(): string {
  try {
    const meta = JSON.parse(readFileSync(join(process.cwd(), "public/data/meta.json"), "utf-8"));
    const { min, max } = meta.anos_historico;
    return `${min}–${max}`;
  } catch {
    return "desde 2000";
  }
}
