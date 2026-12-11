/* Inclusão manual: grava apenas cadastro, sem criar atividade operacional. */
(() => {
  const dialog = document.createElement('dialog');
  dialog.className = 'teamCatalog teamCatalogCreate';
  dialog.setAttribute('aria-labelledby', 'manualTeamTitle');
  dialog.innerHTML = `<div class="teamCatalogHeader"><h2 id="manualTeamTitle">Nova equipe</h2><div class="teamCatalogHeaderActions"><button type="button" data-maximize class="btnSecondary" aria-pressed="false">Maximizar</button><button type="button" data-close class="btnSecondary">Fechar</button></div></div>
    <p>Preencha os dados disponíveis. O código identifica a equipe e permanece o mesmo quando o veículo mudar.</p>
    <form><div class="teamCatalogScroll"><div class="manualTeamGrid" data-fields></div></div>
    <p data-message role="status" aria-live="polite"></p><div class="teamCatalogTools"><button type="submit" class="btnPrimary">Cadastrar equipe no Firebase</button></div></form>`;
  document.body.append(dialog);
  const $ = selector => dialog.querySelector(selector);
  const inputs = new Map();
  const definitions = [
    ['teamKey', 'Código da equipe', 40, 'Ex.: E4A62'], ['displayName', 'Nome de exibição', 120, 'Opcional; usa o código se vazio'],
    ['vehicleCode', 'Veículo vinculado', 40, 'Opcional'], ['teamType', 'Tipo de equipe'], ['active', 'Situação'],
    ['contract', 'Contrato', 80], ['agency', 'Agência', 120], ['city', 'Base / cidade', 120],
    ['workSchedule', 'Descrição do turno previsto', 1000, 'Ex.: segunda a sexta, 08:00 às 18:00'],
    ['person1', 'Eletricista 1 — nome', 200], ['registration1', 'Eletricista 1 — matrícula', 40],
    ['person2', 'Eletricista 2 — nome', 200], ['registration2', 'Eletricista 2 — matrícula', 40],
    ['tablet', 'Identificador do tablet', 80, 'Ex.: CA010'], ['tabletPhone', 'Nº / telefone do tablet', 80],
    ['tracker', 'Rastreio', 120], ['vehicleBlock', 'Bloqueio', 80], ['licensePlate', 'Placa', 20], ['insurance', 'Seguro', 80],
  ];
  for (const [key, title, maxLength, placeholder] of definitions) {
    const label = document.createElement('label'), span = document.createElement('span');
    span.textContent = title;
    const boolean = ['insurance', 'vehicleBlock'].includes(key);
    const field = boolean ? window.teamFieldControls.booleanSelect(key) : document.createElement(key === 'teamType' || key === 'active' ? 'select' : 'input');
    field.name = key;
    if (field.tagName === 'INPUT') {
      field.type = 'text'; field.maxLength = maxLength; field.placeholder = placeholder || 'Não informado';
      field.required = key === 'teamKey';
      if (key === 'teamKey' || key === 'vehicleCode') field.pattern = '[A-Za-z0-9][A-Za-z0-9_-]{1,39}';
    } else if (!boolean) {
      const choices = key === 'active' ? [['true', 'Ativa'], ['false', 'Inativa']] :
        [['', 'Não definido'], ['STC', 'STC (NR-10)'], ['STC_CESTO', 'STC — Cesto'], ['EP', 'EP'], ['LINHA_VIVA', 'Linha viva'], ['ROCADA', 'Roçada'], ['CONSTRUCAO', 'Construção']];
      choices.forEach(([value, text]) => { const option = document.createElement('option'); option.value = value; option.textContent = text; field.append(option); });
    }
    label.append(span, field); $('[data-fields]').append(label); inputs.set(key, field);
    if (key === 'city') window.cityAutocomplete?.attach(field);
    if (key === 'licensePlate') window.teamFieldControls.attachPlate(field);
  }
  let busy = false, dirty = false, requestId = '', createdKey = '';
  const value = key => inputs.get(key).value.trim();
  function lock(flag) {
    busy = flag;
    dialog.querySelectorAll('input,select,button').forEach(control => { control.disabled = flag || (Boolean(createdKey) && control.type === 'submit'); });
    if (createdKey) inputs.forEach(field => { field.disabled = true; });
  }
  $('form').addEventListener('input', () => { dirty = true; });
  $('form').addEventListener('change', () => { dirty = true; });
  $('form').addEventListener('submit', async event => {
    event.preventDefault();
    if (busy || createdKey || !$('form').reportValidity()) return;
    const key = value('teamKey').toUpperCase();
    if (!confirm(`Cadastrar a equipe ${key} no Firebase com os dados informados?`)) return;
    const equipment = { tablet: { identifier: value('tablet') || null, phoneNumber: value('tabletPhone') || null } };
    const team = { teamKey: key, displayName: value('displayName') || key, active: value('active') === 'true', teamType: value('teamType') || null, equipment };
    for (const field of ['contract','agency','city','workSchedule','tracker','vehicleBlock','licensePlate','insurance']) team[field] = value(field);
    const electricians = [1,2].map(index => ({ fullName: value('person' + index), registration: value('registration' + index) }));
    lock(true); $('[data-message]').textContent = 'Cadastrando equipe no Firebase…';
    try {
      const response = await fetch('/api/teams/catalog', { method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({requestId, empresa: window.monitorState?.getEmpresa?.() || '', team, electricians, vehicleCode: value('vehicleCode') || null}) });
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Confira os dados informados.');
      createdKey = data.teamKey; dirty = false;
      $('[data-message]').textContent = `Equipe ${createdKey} cadastrada no Firebase. Feche para consultar o cadastro.`;
      window.dispatchEvent(new Event('team-catalog-saved'));
    } catch (error) { $('[data-message]').textContent = error.message; }
    finally { lock(false); }
  });
  function canClose() { return !busy && (!dirty || confirm('Fechar sem cadastrar a equipe?')); }
  $('[data-close]').addEventListener('click', () => { if (canClose()) dialog.close(); });
  dialog.addEventListener('cancel', event => { if (!canClose()) event.preventDefault(); });
  dialog.addEventListener('close', () => { window.teamCatalog?.open(createdKey); });
  $('[data-maximize]').addEventListener('click', () => {
    const expanded = dialog.classList.toggle('isMaximized');
    $('[data-maximize]').textContent = expanded ? 'Restaurar tamanho' : 'Maximizar';
    $('[data-maximize]').setAttribute('aria-pressed', String(expanded));
  });
  window.teamCatalogCreate = { open() {
    if (busy) return;
    $('form').reset(); dirty = false; createdKey = ''; requestId = crypto.randomUUID();
    $('[data-message]').textContent = ''; lock(false); dialog.showModal(); inputs.get('teamKey').focus();
  }};
})();
