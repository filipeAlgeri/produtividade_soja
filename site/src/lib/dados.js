// Busca o JSON do contrato (site/CONTRATO.md) com cache em memória -- várias
// seções de uma mesma página podem pedir o mesmo arquivo (ex.: serie/soja.json
// é usado pelo gráfico municipal e pela tabela) sem baixar duas vezes.

const cache = new Map();

export async function buscarJSON(caminho) {
  if (cache.has(caminho)) return cache.get(caminho);
  const promessa = fetch(caminho).then((resp) => {
    if (!resp.ok) throw new Error(`Falha ao buscar ${caminho}: HTTP ${resp.status}`);
    return resp.json();
  });
  cache.set(caminho, promessa);
  try {
    return await promessa;
  } catch (erro) {
    cache.delete(caminho);
    throw erro;
  }
}

export function mostrarErro(container, erro) {
  console.error(erro);
  container.innerHTML = `<p class="carregando">Não foi possível carregar este dado agora.</p>`;
}
