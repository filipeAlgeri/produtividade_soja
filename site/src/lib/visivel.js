// Monta um componente só quando o elemento chega perto da tela -- o mapa, a
// tabela e o gráfico municipal dependem de serie/<cultura>.json (~3 MB, ~300 KB
// gzip) e da malha municipal (~55 KB gzip); quem só olha o topo da página
// (números do último ano, série estadual) não precisa baixar nada disso.

/** Chama `fn` uma única vez, quando `el` estiver a menos de `margem` da tela.
 *  Sem IntersectionObserver (navegador antigo), chama na hora. */
export function quandoVisivel(el, fn, margem = "400px") {
  if (!el) return;
  if (!("IntersectionObserver" in window)) {
    fn();
    return;
  }
  const io = new IntersectionObserver((entradas) => {
    if (entradas.some((e) => e.isIntersecting)) {
      io.disconnect();
      fn();
    }
  }, { rootMargin: margem });
  io.observe(el);
}
