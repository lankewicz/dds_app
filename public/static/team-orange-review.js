/* Ficha mensal: competência do arquivo, evidência datada e confirmação explícita. */
(() => {
  const dialog = document.createElement('dialog');
  dialog.className = 'teamCatalog teamOrangeReview monthlyTeamReview isMaximized';
  dialog.setAttribute('aria-labelledby', 'orangeReviewTitle');
  dialog.innerHTML = `<header class="teamCatalogHeader"><div><span class="monthlyEyebrow">CONFERÊNCIA MENSAL</span><h2 id="orangeReviewTitle">Conferir equipe</h2><p data-context></p></div><div class="teamCatalogHeaderActions"><button type="button" data-maximize class="btnSecondary" aria-pressed="true">Restaurar tamanho</button><button type="button" data-close class="btnSecondary">Fechar</button></div></header>
    <div class="monthlyProgress"><span data-progress></span><progress data-progress-bar max="1" value="0" aria-label="Andamento da conferência"></progress></div>
    <nav class="monthlyTeamNavigation" aria-label="Navegação entre equipes" data-team-navigation hidden>
      <button type="button" class="btnSecondary" data-previous-team>← Anterior</button>
      <input type="search" data-team-search list="monthlyTeamCodes" aria-label="Código da equipe" placeholder="Localizar pelo código">
      <datalist id="monthlyTeamCodes" data-team-codes></datalist>
      <button type="button" class="btnSecondary" data-find-team>Ir para equipe</button>
      <button type="button" class="btnSecondary" data-next-team>Próxima →</button>
    </nav>
    <section class="monthlyFileGate" data-file-gate hidden><h3>De qual arquivo vamos conferir as equipes?</h3><p>A competência será identificada na planilha. O ROTALOG será consultado somente para esse mês.</p><label>Arquivo de produção BMG<input type="file" accept=".xlsx" data-context-file></label></section>
    <div class="monthlyReviewBody"><div class="monthlyReviewContent">
      <div class="monthlyIntro"><h3>Confira os dados que valiam neste mês</h3><span data-count></span></div>
      <p data-assignment></p><div class="monthlyAlert" data-evidence></div>
      <div class="monthlyMainFields" data-fields></div><div data-crew></div>
      <details class="monthlyDetails"><summary>Outros dados da equipe</summary><div class="monthlyOtherFields" data-other></div></details>
      <details class="monthlyDetails"><summary>Registros do ROTALOG neste mês</summary><div data-history></div><p data-origin></p></details>
      <details class="monthlyDetails"><summary>Períodos já confirmados</summary><div data-periods></div></details>
      <details class="monthlyDetails" data-notes><summary>Data da mudança e observações</summary><div class="monthlyDateNote"><label>Dados válidos desde<input type="date" data-effective required></label><label>Observação / motivo da pendência<textarea data-note rows="2" maxlength="2000" placeholder="O que mudou ou o que falta confirmar?"></textarea></label></div><p class="monthlyHint">Se a mudança ocorreu no meio do mês, explique qual vínculo receberá a produção mensal. Os totais da planilha não são divididos automaticamente.</p></details>
    </div></div><p data-message role="status" aria-live="polite"></p>
    <footer class="monthlyFooter"><div><button type="button" data-refresh class="btnSecondary">Atualizar comparação</button><button type="button" data-ignore-vehicle class="btnSecondary" hidden>Ignorar neste boletim</button></div><div><button type="button" data-pending class="btnSecondary" disabled>Deixar pendente</button><button type="button" data-save class="btnPrimary" disabled>Confirmar e ir para a próxima →</button></div></footer>`;
  document.body.append(dialog);
  const $ = selector => dialog.querySelector(selector);
  let teamKey = '', monthKey = '', review = null, busy = false, editors = new Map();
  let queue = [], queueIndex = 0, onComplete = null, importContext = null, empresa = '', generation = 0;
  let reviewRequest = null;
  const display = value => window.teamCatalogData.display(value) || 'Não informado';
  const same = (field, left, right) => window.teamCatalogData.sameValue(field, left, right);
  const monthLabel = month => new Intl.DateTimeFormat('pt-BR', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(month + '-01T12:00:00Z'));
  const dayLabel = day => /^\d{4}-\d{2}-\d{2}$/.test(day || '') ? day.split('-').reverse().join('/') : 'data não informada';
  const peopleText = value => (Array.isArray(value) ? value : []).map(p => `${p.fullName}${p.registration ? ' · matrícula ' + p.registration : ''}`).join('\n') || 'Não informado';
  const text = (tag, value, className) => { const node = document.createElement(tag); node.textContent = value; if (className) node.className = className; return node; };
  const status = message => { $('[data-message]').textContent = message; };

  function selected() {
    return Object.fromEntries([...editors].filter(([key, editor]) => !same(key, editor.read(), review?.current[key])).map(([key, editor]) => [key, editor.read()]));
  }
  function dirty() { return Boolean(review && (Object.keys(selected()).length || $('[data-note]').value !== ($('[data-note]').dataset.initial || '') || $('[data-effective]').value !== $('[data-effective]').dataset.initial)); }
  function lock(value) {
    busy = value;
    const ignoreButton = $('[data-ignore-vehicle]');
    ignoreButton.hidden = !(monthKey && importContext?.onIgnoreVehicle);
    ignoreButton.textContent = 'Ignorar ' + teamKey + ' neste boletim';
    const canNavigate = Boolean(monthKey && queue.length > 1);
    $('[data-team-navigation]').hidden = !canNavigate;
    dialog.querySelectorAll('input, select, textarea, button').forEach(control => {
      const teamNavigation = control.closest('[data-team-navigation]');
      const navigation = teamNavigation || control.matches('[data-close], [data-refresh], [data-maximize], [data-context-file], [data-ignore-vehicle]');
      control.disabled = busy || (!navigation && !review) || control.dataset.unavailable === 'true';
      if (teamNavigation && !canNavigate) control.disabled = true;
      if (control.matches('[data-previous-team]') && queueIndex === 0) control.disabled = true;
      if (control.matches('[data-next-team]') && queueIndex >= queue.length - 1) control.disabled = true;
      if (control.matches('[data-refresh]') && !monthKey) control.disabled = true;
    });
    ignoreButton.disabled = ignoreButton.hidden || (busy && !reviewRequest);
  }
  function setQueue(keys) {
    queue = [...new Set(keys)];
    queueIndex = 0;
    teamKey = queue[0];
    $('[data-team-search]').value = '';
    $('[data-team-codes]').replaceChildren(...queue.map(key => {
      const option = document.createElement('option');
      option.value = key;
      return option;
    }));
  }
  function goToTeam(index) {
    if (busy || !monthKey || index < 0 || index >= queue.length || index === queueIndex) return;
    if (dirty() && !confirm('Mudar de equipe sem salvar as alterações desta equipe?')) return;
    queueIndex = index;
    teamKey = queue[index];
    return load();
  }
  function findTeam() {
    const search = $('[data-team-search]');
    const code = search.value.trim().toUpperCase();
    const index = queue.findIndex(key => key.toUpperCase() === code);
    if (index < 0) {
      status(code ? 'Equipe não encontrada nesta conferência.' : 'Informe o código da equipe.');
      search.focus();
      return;
    }
    if (index === queueIndex) status('Esta equipe já está aberta.');
    else goToTeam(index);
  }
  function update() {
    let changed = 0, differences = 0;
    for (const [key, editor] of editors) {
      const isChanged = !same(key, editor.read(), review.current[key]);
      changed += Number(isChanged); differences += Number(editor.different);
      editor.card.classList.toggle('monthlyFieldChanged', isChanged);
      editor.badge.textContent = isChanged ? 'Alteração preparada' : editor.different ? 'Conferir diferença' : editor.available ? 'Sem diferença' : 'Conferência manual';
    }
    $('[data-count]').textContent = `${differences} diferença(s) no mês · ${changed} alteração(ões) preparada(s)`;
  }
  function field(key, label) {
    const observation = review.observation, current = review.current[key];
    const available = Boolean(observation.available[key]);
    const received = observation.values[key];
    const sheetContracts = key === 'contract'
      ? importContext?.reviewTeams?.find(item => item.teamKey === teamKey)?.sheetContracts || []
      : [];
    const different = (available && !same(key, current, received))
      || (sheetContracts.length > 0 && !sheetContracts.some(contract => same(key, current, contract)));
    const card = document.createElement('section'); card.className = 'monthlyField';
    card.setAttribute('aria-label', label);
    const heading = document.createElement('div'); heading.className = 'monthlyFieldTitle';
    const badge = text('span', '', 'monthlyFieldBadge'); heading.append(text('h3', label), badge); card.append(heading);
    const inputs = document.createElement('div'); inputs.className = key === 'electricians' ? 'monthlyPeopleInputs' : 'monthlyInputs';
    card.append(inputs);
    function input(title, value, limit) {
      const labelNode = text('label', title); const control = document.createElement('input');
      control.value = value || ''; control.maxLength = limit; control.type = 'text';
      control.addEventListener('input', update); labelNode.append(control); inputs.append(labelNode); return control;
    }
    let read, write;
    if (key === 'electricians') {
      const crew = Array.isArray(current) ? current : [], receivedCrew = Array.isArray(received) ? received : [];
      const pairs = [];
      for (let index = 0; index < Math.max(2, crew.length, receivedCrew.length); index++) {
        pairs.push([input('Eletricista ' + (index + 1), crew[index]?.fullName, 200), input('Matrícula ' + (index + 1), crew[index]?.registration, 40)]);
      }
      read = () => pairs.map(([name, registration]) => ({ fullName: name.value.trim(), registration: registration.value.trim() })).filter(p => p.fullName || p.registration);
      write = value => pairs.forEach(([name, registration], index) => { name.value = value?.[index]?.fullName || ''; registration.value = value?.[index]?.registration || ''; });
    } else {
      let control;
      if (['insurance', 'vehicleBlock'].includes(key)) {
        const labelNode = text('label', 'Valor para ' + monthLabel(monthKey));
        control = window.teamFieldControls.booleanSelect(key, current);
        control.addEventListener('change', update); labelNode.append(control); inputs.append(labelNode);
      } else control = input('Valor para ' + monthLabel(monthKey), window.teamCatalogData.display(current), 200);
      if (key === 'city') window.cityAutocomplete?.attach(control);
      if (key === 'licensePlate') window.teamFieldControls.attachPlate(control);
      read = () => control.value.trim(); write = value => { window.teamFieldControls.setValue(control, window.teamCatalogData.display(value)); };
    }
    const source = document.createElement('div'); source.className = 'monthlyReceived';
    if (available) {
      const meta = observation.provenance[key] || {};
      source.append(text('span', 'ROTALOG · ' + dayLabel(meta.operationalDate), 'monthlySourceDate'));
      source.append(text('p', key === 'electricians' ? peopleText(received) : display(received), 'monthlySourceValue'));
      const use = text('button', key === 'electricians' ? 'Usar esta composição' : 'Usar este valor', 'btnSecondary'); use.type = 'button';
      use.addEventListener('click', () => { write(received); update(); }); source.append(use);
    } else source.append(text('p', `Sem ${label.toLowerCase()} no ROTALOG desta competência.`, 'monthlyHint'));
    card.append(source);
    if (sheetContracts.length) {
      const sheet = text('div', '', 'monthlyReceived');
      sheet.append(text('span', 'Planilha de produção', 'monthlySourceDate'));
      for (const contract of sheetContracts) {
        sheet.append(text('p', contract, 'monthlySourceValue'));
        if (same(key, current, contract)) continue;
        const use = text('button', 'Usar contrato da planilha', 'btnSecondary');
        use.type = 'button';
        use.addEventListener('click', () => { write(contract); update(); });
        sheet.append(use);
      }
      card.append(sheet);
    }
    const restore = text('button', 'Restaurar dados de partida', 'monthlyRestore'); restore.type = 'button';
    restore.addEventListener('click', () => { write(current); update(); }); card.append(restore);
    editors.set(key, { card, badge, read, write, available, different });
    return card;
  }
  function render() {
    editors = new Map(); $('[data-fields]').replaceChildren(); $('[data-crew]').replaceChildren(); $('[data-other]').replaceChildren();
    const observation = review.observation, assignment = review.assignment;
    $('#orangeReviewTitle').textContent = 'Equipe ' + teamKey;
    $('[data-context]').textContent = `${monthLabel(monthKey)}${review.importContext?.fileName ? ' · Arquivo: ' + review.importContext.fileName : ''}`;
    $('[data-progress]').textContent = queue.length ? `Equipe ${queueIndex + 1} de ${queue.length}` : 'Conferência individual';
    $('[data-progress-bar]').max = queue.length || 1; $('[data-progress-bar]').value = queueIndex;
    $('[data-pending]').dataset.unavailable = String(Boolean(review.newTeam));
    $('[data-save]').textContent = review.newTeam ? 'Cadastrar e confirmar →' : 'Confirmar e ir para a próxima →';
    $('[data-assignment]').textContent = review.newTeam
      ? 'Equipe nova. Informe a cidade/base, o contrato e a composição para cadastrar e confirmar o mês.'
      : review.initialRegistryFallback
      ? 'Primeira conferência: o cadastro atual é apenas o ponto de partida. Confirme os dados que valiam no mês do arquivo.'
      : `Ponto de partida: ${assignment.status === 'pending' ? 'conferência pendente' : 'dados confirmados'} de ${monthLabel(assignment.monthKey)}.`;
    const history = observation.history || [], available = Object.values(observation.available).some(Boolean);
    $('[data-evidence]').textContent = available ? `Comparação com os registros do ROTALOG de ${monthLabel(monthKey)}. Cada campo mostra a data de sua observação.` : 'Sem dados no ROTALOG nesta competência. Confira os dados de partida ou preencha manualmente.';
    for (const [key, label] of Object.entries(review.labels)) {
      const node = field(key, label);
      (['city', 'contract'].includes(key) ? $('[data-fields]') : key === 'electricians' ? $('[data-crew]') : $('[data-other]')).append(node);
    }
    $('[data-history]').replaceChildren();
    history.forEach(entry => $('[data-history]').append(text('p', `${dayLabel(entry.operationalDate)} · ${entry.label}: ${entry.field === 'electricians' ? peopleText(entry.value) : display(entry.value)}`)));
    if (!history.length) $('[data-history]').textContent = 'Não há observações disponíveis para este mês.';
    $('[data-origin]').textContent = `Consulta restrita a ${monthLabel(monthKey)}. ${(observation.warnings || []).join(' ')}`;
    $('[data-periods]').replaceChildren();
    const periods = assignment?.monthKey === monthKey ? assignment.periods || [] : [];
    periods.forEach(period => $('[data-periods]').append(text('p', `Desde ${dayLabel(period.from)}${period.untilExclusive ? ' até antes de ' + dayLabel(period.untilExclusive) : ' até o fim do mês'}: ${period.values.city || 'cidade não informada'} · contrato ${period.values.contract || 'não informado'}`)));
    if (!periods.length) $('[data-periods]').textContent = 'Nenhum período confirmado neste mês.';
    const effective = $('[data-effective]');
    effective.value = assignment?.effectiveFrom?.slice(0, 7) === monthKey ? assignment.effectiveFrom : monthKey + '-01';
    effective.min = monthKey + '-01'; const [year, month] = monthKey.split('-').map(Number);
    effective.max = `${monthKey}-${new Date(year, month, 0).getDate()}`; effective.dataset.initial = effective.value;
    const note = $('[data-note]'); note.value = assignment?.monthKey === monthKey ? assignment.note || '' : ''; note.dataset.initial = note.value;
    $('[data-notes]').open = effective.value !== monthKey + '-01';
    status('Confira os valores finais e confirme a equipe para este mês.'); update();
  }
  async function load() {
    if (busy) return;
    const request = ++generation; review = null; editors.clear();
    reviewRequest = new AbortController();
    $('[data-team-search]').value = '';
    $('.monthlyReviewBody').scrollTop = 0;
    $('#orangeReviewTitle').textContent = 'Equipe ' + teamKey;
    $('[data-context]').textContent = `${monthLabel(monthKey)}${importContext?.fileName ? ' · Arquivo: ' + importContext.fileName : ''}`;
    $('[data-progress]').textContent = queue.length ? `Equipe ${queueIndex + 1} de ${queue.length}` : '';
    $('[data-fields]').replaceChildren(); $('[data-crew]').replaceChildren(); $('[data-other]').replaceChildren();
    $('[data-history]').replaceChildren(); $('[data-periods]').replaceChildren();
    $('[data-assignment]').textContent = ''; $('[data-count]').textContent = '';
    $('[data-origin]').textContent = ''; $('[data-evidence]').textContent = 'Consultando os registros da competência…';
    $('[data-progress-bar]').max = queue.length || 1; $('[data-progress-bar]').value = queueIndex;
    lock(true); status('Lendo o cadastro e os registros do ROTALOG da competência…');
    try {
      const query = new URLSearchParams({ empresa: empresa || window.monitorState?.getEmpresa?.() || 'ChicoEletro', month: monthKey });
      if (importContext?.token) query.set('importContext', importContext.token);
      const response = await fetch(`/api/teams/${encodeURIComponent(teamKey)}/orange-review?${query}`, {
        cache: 'no-store', signal: reviewRequest.signal
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Não foi possível carregar a conferência.');
      if (data.monthKey !== monthKey) throw new Error('A competência da conferência diverge da competência solicitada. Analise o arquivo novamente.');
      if (request !== generation) return;
      review = data; render();
    } catch (error) {
      if (request !== generation) return;
      $('[data-evidence]').textContent = 'Não foi possível carregar a conferência.';
      status(error.message + ' Nenhuma alteração foi gravada.');
    }
    finally {
      if (request === generation) {
        reviewRequest = null;
        lock(false);
      }
    }
  }
  async function save(decision = 'confirmed') {
    if (busy || !review) return;
    const plateInput = dialog.querySelector('[data-brazil-plate]');
    if (decision === 'confirmed' && plateInput && !plateInput.checkValidity()) {
      const details = plateInput.closest('details'); if (details) details.open = true;
      plateInput.reportValidity(); return;
    }
    const effective = $('[data-effective]'), note = $('[data-note]');
    if (!effective.checkValidity() || ((decision === 'pending' || effective.value !== monthKey + '-01') && !note.value.trim())) {
      $('[data-notes]').open = true;
      if (!effective.checkValidity()) effective.reportValidity();
      else { status(decision === 'pending' ? 'Informe o motivo da pendência.' : 'Explique a atribuição da produção mensal na observação.'); note.focus(); }
      return;
    }
    lock(true); status('Registrando a conferência mensal…');
    try {
      const response = await fetch('/api/teams/orange-review', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reviewToken: review.reviewToken, changes: decision === 'pending' ? {} : selected(), effectiveFrom: effective.value, note: note.value, decision }) });
      const data = await response.json(); if (!response.ok) throw new Error(data.detail || 'Não foi possível salvar.');
      review = null; window.dispatchEvent(new Event('team-catalog-saved'));
      status(decision === 'pending' ? 'Pendência registrada.' : 'Competência confirmada e salva no histórico.');
      if (queue.length && queueIndex + 1 < queue.length) { lock(false); await goToTeam(queueIndex + 1); }
      else if (queue.length) dialog.close();
    } catch (error) { status(error.message); }
    finally { lock(false); }
  }
  $('[data-close]').addEventListener('click', () => { if (!dirty() || confirm('Fechar sem salvar as alterações desta equipe?')) dialog.close(); });
  $('[data-ignore-vehicle]').addEventListener('click', () => {
    if ($('[data-ignore-vehicle]').disabled) return;
    if (!confirm('Ignorar todas as linhas de ' + teamKey + ' neste boletim e voltar à prévia?')) return;
    if (reviewRequest) {
      ++generation;
      reviewRequest.abort();
      reviewRequest = null;
      lock(false);
    }
    importContext.onIgnoreVehicle(teamKey);
    dialog.close();
  });
  dialog.addEventListener('cancel', event => { if (busy || (dirty() && !confirm('Fechar sem salvar as alterações desta equipe?'))) event.preventDefault(); });
  dialog.addEventListener('close', () => { if (onComplete) { const done = onComplete; onComplete = null; done(); } else window.teamCatalog?.open(teamKey); });
  $('[data-refresh]').addEventListener('click', () => { if (!dirty() || confirm('Recarregar e descartar as alterações desta equipe?')) load(); });
  $('[data-previous-team]').addEventListener('click', () => goToTeam(queueIndex - 1));
  $('[data-next-team]').addEventListener('click', () => goToTeam(queueIndex + 1));
  $('[data-find-team]').addEventListener('click', findTeam);
  $('[data-team-search]').addEventListener('keydown', event => {
    if (event.key !== 'Enter' || event.isComposing) return;
    event.preventDefault();
    findTeam();
  });
  $('[data-maximize]').addEventListener('click', () => { const expanded = dialog.classList.toggle('isMaximized'); $('[data-maximize]').textContent = expanded ? 'Restaurar tamanho' : 'Maximizar'; $('[data-maximize]').setAttribute('aria-pressed', String(expanded)); });
  $('[data-save]').addEventListener('click', () => save()); $('[data-pending]').addEventListener('click', () => save('pending'));
  $('[data-context-file]').addEventListener('change', async event => {
    const file = event.target.files[0]; if (!file || busy) return;
    lock(true); status('Identificando a competência e as equipes do arquivo…');
    try {
      const payload = new FormData(); payload.append('file', file);
      const response = await fetch('/api/producao/import/preview', { method: 'POST', body: payload });
      const data = await response.json(); if (!response.ok) throw new Error(data.detail || 'Não foi possível ler o arquivo.');
      if (!data.importContext) throw new Error('Analise o arquivo novamente para iniciar a conferência.');
      const requested = new Set(queue.map(key => key.toUpperCase()));
      const keys = data.reviewTeams.filter(item => requested.has(item.teamKey.toUpperCase())).map(item => item.teamKey);
      if (!keys.length) throw new Error('Nenhuma das equipes selecionadas consta neste arquivo. Selecione a planilha correspondente.');
      setQueue(keys); monthKey = data.detectedCompetencia.monthKey;
      importContext = { token: data.importContext, fileName: data.fileName, reviewTeams: data.reviewTeams };
      $('[data-file-gate]').hidden = true; $('.monthlyReviewBody').hidden = false;
      lock(false); await load();
    } catch (error) { status(error.message); }
    finally { lock(false); }
  });
  function begin(keys, month, done, company, context) {
    if (busy || !keys.length) return;
    if (context?.token && !/^\d{4}-\d{2}$/.test(month || '')) throw new Error('A competência não foi identificada no arquivo.');
    review = null; editors.clear(); setQueue(keys); onComplete = done || null;
    importContext = context || null; empresa = company || ''; monthKey = context?.token ? month : '';
    $('[data-file-gate]').hidden = Boolean(monthKey); $('.monthlyReviewBody').hidden = !monthKey;
    $('[data-context-file]').value = '';
    $('#orangeReviewTitle').textContent = 'Conferir equipes'; $('[data-context]').textContent = 'Competência definida pelo arquivo de produção';
    $('[data-progress]').textContent = `${queue.length} equipe(s) selecionada(s)`; status('');
    dialog.showModal(); lock(false); if (monthKey) load();
  }
  window.teamOrangeReview = {
    open(key) { begin([key]); },
    openQueue: begin
  };
})();
