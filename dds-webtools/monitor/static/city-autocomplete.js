/* Mesma lista de municípios usada no GerMat; sugestões não restringem o cadastro. */
(() => {
  let citiesPromise = null, sequence = 0;
  function loadCities() {
    if (!citiesPromise) {
      citiesPromise = fetch('/static/data/municipios.csv', { cache: 'force-cache' })
        .then(response => { if (!response.ok) throw new Error('Lista de municípios indisponível.'); return response.text(); })
        .then(contents => [...new Set(contents.replace(/^\uFEFF/, '').split(/\r?\n/)
          .map(line => line.trim()).filter(line => line && !/^munic[ií]pio$/i.test(line)))]
          .sort((left, right) => left.localeCompare(right, 'pt-BR')))
        .catch(error => { citiesPromise = null; throw error; });
    }
    return citiesPromise;
  }
  function attach(input) {
    if (!input || input.dataset.cityAutocomplete === 'true') return;
    input.dataset.cityAutocomplete = 'true';
    input.placeholder = 'Busque uma cidade do Paraná…';
    input.setAttribute('autocomplete', 'address-level2');
    const list = document.createElement('datalist');
    list.id = 'dds-city-options-' + (++sequence);
    input.setAttribute('list', list.id);
    input.after(list);
    const populate = () => loadCities().then(cities => {
      if (!input.isConnected || list.options.length) return;
      const options = document.createDocumentFragment();
      for (const city of cities) { const option = document.createElement('option'); option.value = city; options.append(option); }
      list.append(options);
    }).catch(() => { /* A digitação manual continua disponível se a lista não carregar. */ });
    input.addEventListener('focus', populate);
    if (input.isConnected) populate();
  }
  window.cityAutocomplete = { attach };
})();
