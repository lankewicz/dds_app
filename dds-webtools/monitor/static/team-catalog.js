/* Lista do cadastro e conferência manual de linhas copiadas do Excel. */
(() => {
  const fields = { contract: 'Contrato', agency: 'Agência', city: 'Base / cidade',
    workSchedule: 'Turno previsto', tracker: 'Rastreador', vehicleBlock: 'Bloqueio',
    licensePlate: 'Placa', insurance: 'Seguro' };
  const grid = document.getElementById('formDisplayName')?.closest('.formGrid');
  for (const [key, title] of Object.entries(fields)) {
    const label = document.createElement('label');
    label.className = 'formField';
    const span = document.createElement('span');
    span.className = 'formLabel'; span.textContent = title;
    const input = ['insurance', 'vehicleBlock'].includes(key) ? window.teamFieldControls.booleanSelect(key) : document.createElement(key === 'workSchedule' ? 'textarea' : 'input');
    if (key === 'workSchedule') input.rows = 2;
    if (input.tagName === 'INPUT') input.type = 'text'; input.dataset.teamMetadata = key;
    input.maxLength = key === 'workSchedule' ? 1000 : key === 'licensePlate' ? 20 : ['contract', 'vehicleBlock', 'insurance'].includes(key) ? 80 : 120;
    input.addEventListener('input', () => updateDirtyState());
    input.addEventListener('change', () => updateDirtyState());
    if (key === 'licensePlate') window.teamFieldControls.attachPlate(input);
    label.append(span, input); grid?.append(label);
    if (key === 'city') window.cityAutocomplete?.attach(input);
  }
  const dialog = document.createElement('dialog');
  dialog.className = 'teamCatalog teamCatalogList';
  dialog.setAttribute('aria-labelledby', 'teamCatalogTitle');
  dialog.innerHTML = `<div class="teamCatalogHeader"><h2 id="teamCatalogTitle">Cadastro de equipes</h2><div class="teamCatalogHeaderActions"><button type="button" data-maximize class="btnSecondary" aria-pressed="false">Maximizar</button><button type="button" data-close class="btnSecondary">Fechar</button></div></div>
    <p>Esta lista mostra o cadastro confirmado. Use <strong>Conferir mês do arquivo</strong> para comparar com os registros do ROTALOG da competência da planilha.</p>
    <div class="teamCatalogTools"><label>Buscar <input type="search" data-search placeholder="Veículo, eletricista, base, tablet ou placa"></label>
    <label>Situação <select data-status><option value="all">Todas</option><option value="active">Ativas</option><option value="inactive">Inativas</option></select></label>
    <label>Visualização <select data-layout><option value="compact">Resumo</option><option value="full">Todos os campos</option></select></label>
    <button type="button" data-reload class="btnSecondary">Recarregar lista</button></div>
    <div class="teamCatalogTools"><button type="button" data-new class="btnPrimary">Nova equipe</button><button type="button" data-review-monthly class="btnSecondary">Conferir equipes deste filtro com arquivo</button></div>
    <details><summary>Conferir tabela do Excel</summary><p>Copie as 14 colunas, de VEÍCULO até SEGURO, e cole abaixo, com ou sem cabeçalhos. A conferência não grava os dados. Células vazias preservam o cadastro.</p>
    <label>Tabela copiada<textarea data-paste rows="4" placeholder="Cole aqui as células do Excel"></textarea></label>
    <button type="button" data-preview class="btnSecondary">Conferir tabela</button>
    <button type="button" data-current class="btnSecondary">Voltar ao cadastro</button></details>
    <p data-message role="status" aria-live="polite"></p><div class="teamCatalogScroll"><table><thead><tr></tr></thead><tbody></tbody></table></div>`;
  document.body.append(dialog);
  const $ = selector => dialog.querySelector(selector);
  const columns = ['Ações', 'Veículo / equipe', 'Contrato', 'Agência cadastrada', 'Base / cidade', 'Turno', 'Tablet', 'Tipo', 'Nº Tablet', 'Eletricistas', 'Rastreio', 'Bloqueio', 'Placa', 'Seguro', 'Situação'];
  const columnKeys = ['actions', 'teamKey', 'contract', 'agency', 'city', 'workSchedule', 'tablet', 'teamType', 'tabletPhone', 'members', 'tracker', 'vehicleBlock', 'licensePlate', 'insurance', 'active'];
  const compactColumns = new Set(['actions', 'teamKey', 'agency', 'city', 'tablet', 'teamType', 'members', 'active']);
  columns.forEach((title, index) => { const th = document.createElement('th'); th.textContent = title; th.dataset.catalogColumn = columnKeys[index]; $('thead tr').append(th); });
  let saved = [], preview = null, loading = false;
  $('[data-review-monthly]').addEventListener('click', () => {
    const query = normalize($('[data-search]').value), status = $('[data-status]').value;
    const keys = saved.filter(item => (!query || normalize(JSON.stringify(item)).includes(query)) &&
      (status === 'all' || (status === 'active' ? item.active !== false : item.active === false))).map(item => item.teamKey);
    if (!keys.length) return;
    dialog.close(); window.teamOrangeReview.openQueue(keys);
  });
  const normalize = value => String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toUpperCase();
  function draw() {
    const query = normalize($('[data-search]').value);
    const status = $('[data-status]').value;
    const items = (preview || saved).filter(item => (!query || normalize(JSON.stringify(item)).includes(query)) &&
      (status === 'all' || (status === 'active' ? item.active !== false : item.active === false)));
    $('tbody').replaceChildren();
    items.forEach(item => {
      const tr = document.createElement('tr');
      const members = Array.isArray(item.members) ? item.members.filter(Boolean) : String(item.members || '').split(',').map(name => name.trim()).filter(Boolean);
      const values = [item.vehicle || (item.vehicleCode && item.vehicleCode !== item.teamKey ? `${item.teamKey} · veículo ${item.vehicleCode}` : item.teamKey), item.contract, item.agency, item.city, item.workScheduleNote || item.workSchedule,
        item.tablet || item.equipment?.tablet?.identifier, item.teamType,
        item.tabletPhone || item.equipment?.tablet?.phoneNumber, members.join(' / '),
        item.tracker, item.vehicleBlock, item.licensePlate, item.insurance,
        preview ? (item.match ? 'Conferência' : 'Sem vínculo') : item.active === false ? 'Inativa' : 'Ativa'];
      values.forEach((value, index) => {
        const td = document.createElement('td'); td.dataset.catalogColumn = columnKeys[index + 1];
        if (columnKeys[index + 1] === 'members') {
          members.forEach(name => { const line = document.createElement('div'); line.textContent = name; td.append(line); });
          if (!td.childNodes.length) td.textContent = '—';
        } else td.textContent = window.teamCatalogData.display(value) || '—';
        tr.append(td);
      });
      const td = document.createElement('td'), button = document.createElement('button');
      button.type = 'button'; button.className = 'btnSecondary';
      button.textContent = preview ? 'Revisar' : 'Editar manualmente';
      button.disabled = Boolean(preview && !item.match);
      button.title = button.disabled ? 'Veículo sem correspondência única no cadastro. Confira o vínculo antes de editar.' : 'Abrir formulário da equipe';
      button.addEventListener('click', async () => {
        dialog.close();
        if (preview) await window.teamForm.reviewSpreadsheetRow(item, item.match);
        else await window.teamForm.openTeamForm(item.teamKey);
      });
      td.append(button);
      if (!preview) {
        const update = document.createElement('button');
        update.type = 'button'; update.className = 'btnSecondary'; update.textContent = 'Conferir mês do arquivo';
        update.addEventListener('click', () => { dialog.close(); window.teamOrangeReview.open(item.teamKey); });
        td.append(update);
        const history = document.createElement('button');
        history.type = 'button'; history.className = 'btnSecondary'; history.textContent = 'Histórico da equipe';
        history.addEventListener('click', () => { dialog.close(); window.teamHistory.open(item.teamKey); });
        td.append(history);
      }
      td.className = 'teamCatalogActions';
      td.dataset.catalogColumn = 'actions';
      tr.prepend(td); $('tbody').append(tr);
    });
    const compact = $('[data-layout]').value === 'compact';
    dialog.querySelectorAll('[data-catalog-column]').forEach(cell => { cell.hidden = compact && !compactColumns.has(cell.dataset.catalogColumn); });
    $('[data-message]').textContent = `${items.length} de ${(preview || saved).length} equipes${preview ? ' na conferência. Nenhuma gravação realizada. Linhas sem vínculo precisam de identificação no cadastro.' : ' no cadastro.'}`;
  }
  async function load() {
    if (loading) return;
    loading = true; $('[data-reload]').disabled = true;
    $('[data-message]').textContent = 'Carregando cadastro…';
    try {
      const response = await fetch('/api/teams/catalog', { cache: 'no-store' });
      if (!response.ok) throw new Error(response.status === 403 ? 'Sem permissão para consultar o cadastro.' : 'Não foi possível carregar o cadastro.');
      const data = await response.json();
      if (!Array.isArray(data.items)) throw new Error('Resposta inválida do cadastro.');
      saved = data.items; preview = null; draw();
    } catch (error) { $('[data-message]').textContent = `${error.message} A última lista carregada foi mantida.`; }
    finally { loading = false; $('[data-reload]').disabled = false; }
  }
  $('[data-preview]').addEventListener('click', () => {
    try {
      preview = window.teamCatalogData.parse($('[data-paste]').value).map(row => {
        const matches = saved.filter(item => normalize(item.teamKey) === normalize(row.vehicle) || normalize(item.displayName) === normalize(row.vehicle));
        return { ...row, match: matches.length === 1 ? matches[0].teamKey : null, active: matches[0]?.active };
      });
      $('[data-layout]').value = 'full';
      draw();
    } catch (error) { $('[data-message]').textContent = error.message; }
  });
  $('[data-current]').addEventListener('click', () => { preview = null; draw(); });
  $('[data-close]').addEventListener('click', () => dialog.close());
  $('[data-search]').addEventListener('input', draw);
  $('[data-status]').addEventListener('change', draw);
  $('[data-layout]').addEventListener('change', draw);
  $('[data-maximize]').addEventListener('click', () => {
    const expanded = dialog.classList.toggle('isMaximized');
    $('[data-maximize]').textContent = expanded ? 'Restaurar tamanho' : 'Maximizar';
    $('[data-maximize]').setAttribute('aria-pressed', String(expanded));
  });
  $('[data-reload]').addEventListener('click', load);
  window.addEventListener('team-catalog-saved', () => { if (dialog.open) load(); });
  $('[data-new]').addEventListener('click', () => { dialog.close(); window.teamCatalogCreate.open(); });
  window.teamCatalog = { open(search) {
    if (search) { $('[data-search]').value = search; $('[data-status]').value = 'all'; }
    if (!dialog.open) dialog.showModal();
    load();
  }};
  document.getElementById('teamCatalogOpen')?.addEventListener('click', () => window.teamCatalog.open());
})();
