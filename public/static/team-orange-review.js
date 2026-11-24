/* A comparação não grava dados. Somente a confirmação envia os campos escolhidos. */
(() => {
  const dialog = document.createElement('dialog');
  dialog.className = 'teamCatalog teamOrangeReview isMaximized';
  dialog.setAttribute('aria-labelledby', 'orangeReviewTitle');
  dialog.innerHTML = `<div class="teamCatalogHeader"><h2 id="orangeReviewTitle">Atualizar equipe</h2><div class="teamCatalogHeaderActions"><button type="button" data-maximize class="btnSecondary" aria-pressed="true">Restaurar tamanho</button><button type="button" data-close class="btnSecondary">Fechar</button></div></div>
    <p>Compare as fontes e defina <strong>Como ficará</strong>. Use o cadastro atual, copie o valor recebido ou digite uma correção manual. Só os campos marcados serão salvos.</p>
    <details class="orangeProvenance"><summary>Origem e data da coleta</summary><p data-origin></p></details>
    <div class="teamCatalogTools orangeReviewFilters"><label><input type="checkbox" data-differences checked>Mostrar apenas diferenças</label><button type="button" data-use-received class="btnSecondary" disabled>Preencher diferenças com Orange Pi</button><span data-count></span></div>
    <div class="teamCatalogScroll"><table><thead><tr><th>Campo / aplicar</th><th>Cadastro atual</th><th>Recebido do Orange Pi</th><th>Como ficará — editável</th></tr></thead><tbody></tbody></table></div>
    <p data-message role="status" aria-live="polite"></p>
    <div class="teamCatalogTools orangeReviewFooter"><button type="button" data-refresh class="btnSecondary">Atualizar comparação</button><button type="button" data-save class="btnPrimary" disabled>Salvar campos selecionados no Firebase</button></div>`;
  document.body.append(dialog);
  const $ = selector => dialog.querySelector(selector);
  let teamKey = '', review = null, editors = new Map(), busy = false, generation = 0;
  const text = value => window.teamCatalogData.display(value) || 'Não informado';
  function date(value) {
    if (!value) return 'horário não informado';
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' });
  }
  function status(message) { $('[data-message]').textContent = message; }
  function lock(value) {
    busy = value;
    $('[data-save]').disabled = busy || !review;
    $('[data-refresh]').disabled = busy;
    $('[data-close]').disabled = busy;
    $('[data-use-received]').disabled = busy || !review;
    $('tbody').querySelectorAll('input, button').forEach(control => { control.disabled = busy || !review || control.dataset.sourceUnavailable === 'true'; });
  }
  function formatPeople(value) {
    return (Array.isArray(value) ? value : []).map(p => `${p.fullName || 'Nome não informado'}${p.registration ? ' · matrícula ' + p.registration : ''}`).join('\n') || 'Não informado';
  }
  function updateRows() {
    let differences = 0, selected = 0;
    for (const editor of editors.values()) {
      if (editor.different) differences++;
      if (editor.checkbox.checked) selected++;
      editor.row.hidden = $('[data-differences]').checked && !editor.different && !editor.checkbox.checked;
      editor.row.classList.toggle('orangeSelected', editor.checkbox.checked);
    }
    $('[data-count]').textContent = `${differences} diferença(s) recebida(s) · ${selected} campo(s) selecionado(s)`;
  }
  function render() {
    editors = new Map(); $('tbody').replaceChildren();
    const observation = review.observation;
    $('#orangeReviewTitle').textContent = `Atualizar equipe ${teamKey}`;
    $('[data-origin]').textContent = `Equipe ${teamKey} · Identidade ${observation.teamId} · ${observation.source === 'orangepi' ? 'Índice lido do Orange Pi' : 'Índice do coletor publicado no Firebase Storage'} · Data operacional ${observation.operationalDate} · Atualização do índice: ${date(observation.observedAt)}. Cada campo indica a data de sua própria observação.`;
    for (const [key, label] of Object.entries(review.labels)) {
      const tr = document.createElement('tr'), heading = document.createElement('td');
      const selectLabel = document.createElement('label'), checkbox = document.createElement('input');
      checkbox.type = 'checkbox'; checkbox.setAttribute('aria-label', 'Aplicar ' + label);
      selectLabel.append(checkbox, document.createTextNode(label)); heading.append(selectLabel);
      checkbox.addEventListener('change', updateRows);
      const different = Boolean(observation.available[key]) && !window.teamCatalogData.sameValue(key, review.current[key], observation.values[key]);
      tr.classList.toggle('orangeDifferent', different);
      const badge = document.createElement('span'); badge.className = 'orangeDifferenceBadge';
      badge.textContent = different ? 'Diferença recebida' : observation.available[key] ? 'Sem diferença' : 'Preenchimento manual';
      heading.append(badge);
      const current = document.createElement('td'); current.className = 'orangeCurrentValue';
      current.textContent = key === 'electricians' ? formatPeople(review.current[key]) : text(review.current[key]);
      const received = document.createElement('td'); received.className = 'orangeReceivedValue';
      const observedValue = document.createElement('div');
      observedValue.textContent = key === 'electricians' ? formatPeople(observation.values[key]) : text(observation.values[key]);
      received.append(observedValue);
      const proposed = document.createElement('td'); proposed.className = 'orangeFinalValue';
      const source = document.createElement('p'), provenance = observation.provenance[key] || {};
      source.className = 'orangeFieldSource';
      const reference = provenance.reference || '';
      const sourceLabel = reference.includes('/quilometragem/') ? 'Resumo diário de equipes' : reference.includes('team-registry') ? 'Histórico de atribuições' : reference.includes('/eletricistas/') ? 'Índice diário de eletricistas' : 'Coleta operacional';
      source.title = reference;
      source.textContent = observation.values[key] && (key !== 'electricians' || observation.values[key].length)
        ? `${sourceLabel} · ${provenance.operationalDate || 'data desconhecida'} · ${provenance.observedAt ? date(provenance.observedAt) : 'sem horário informado'}`
        : 'Não recebido do Orange Pi. Mantenha o cadastro ou preencha uma correção manual.';
      const controls = document.createElement('div');
      let read, write;
      function input(labelText, initial, maxLength = 200) {
        const wrap = document.createElement('label'), field = document.createElement('input');
        const span = document.createElement('span'); span.textContent = labelText;
        field.type = 'text'; field.value = initial || ''; field.maxLength = maxLength;
        field.placeholder = 'Digite o valor final';
        field.addEventListener('input', () => { checkbox.checked = true; updateRows(); });
        wrap.append(span, field); controls.append(wrap); return field;
      }
      if (key === 'electricians') {
        const people = Array.isArray(review.current[key]) ? review.current[key] : [];
        const pairs = [];
        for (let i = 0; i < Math.max(2, people.length, (observation.values[key] || []).length); i++) {
          pairs.push([input('Eletricista ' + (i + 1), people[i]?.fullName), input('Matrícula ' + (i + 1), people[i]?.registration, 40)]);
        }
        read = () => pairs.map(([name, registration]) => ({ fullName: name.value.trim(), registration: registration.value.trim() })).filter(p => p.fullName || p.registration);
        write = values => pairs.forEach(([name, registration], index) => { name.value = values?.[index]?.fullName || ''; registration.value = values?.[index]?.registration || ''; });
      } else {
        const field = input(label, window.teamCatalogData.display(review.current[key]), key === 'workSchedule' ? 1000 : 200);
        read = () => field.value.trim();
        write = value => { field.value = window.teamCatalogData.display(value); };
      }
      if (!observation.available[key]) {
        const notice = document.createElement('p'); notice.className = 'orangeFieldWarning';
        notice.textContent = key === 'electricians' ? 'Dados insuficientes: confira os dois nomes e matrículas antes de aplicar.' : 'Sem valor confirmado nesta coleta.';
        received.append(notice);
      }
      const buttons = document.createElement('div'); buttons.className = 'orangeValueActions';
      const keep = document.createElement('button'), use = document.createElement('button');
      keep.type = use.type = 'button'; keep.className = use.className = 'btnSecondary';
      keep.textContent = 'Manter atual'; use.textContent = 'Usar Orange Pi';
      use.dataset.sourceUnavailable = String(!observation.available[key]);
      use.disabled = !observation.available[key];
      keep.addEventListener('click', () => { write(review.current[key]); checkbox.checked = false; updateRows(); });
      use.addEventListener('click', () => { if (!observation.available[key]) return; write(observation.values[key]); checkbox.checked = different; updateRows(); });
      buttons.append(keep, use);
      received.append(source); proposed.append(buttons, controls); tr.append(heading, current, received, proposed); $('tbody').append(tr);
      editors.set(key, { checkbox, read, write, row: tr, different, available: observation.available[key], received: observation.values[key] });
    }
    const warnings = observation.warnings || [];
    const shift = observation.shift || {};
    status(`Nenhuma alteração foi gravada. ${warnings.join(' ')}${shift.inicio ? ' Turno operacional observado: ' + shift.status + ', início ' + date(shift.inicio) + '. Esse horário não altera a escala prevista.' : ''}`);
    if (![...editors.values()].some(editor => editor.different)) $('[data-differences]').checked = false;
    updateRows();
  }
  function selected() {
    return Object.fromEntries([...editors].filter(([, editor]) => editor.checkbox.checked).map(([key, editor]) => [key, editor.read()]));
  }
  async function load() {
    if (busy) return;
    const request = ++generation;
    review = null; editors.clear(); $('tbody').replaceChildren(); $('[data-origin]').textContent = '';
    lock(true); status('Lendo cadastro atual e observações publicadas pelo Orange Pi…');
    try {
      const empresa = window.monitorState?.getEmpresa?.() || '';
      const response = await fetch(`/api/teams/${encodeURIComponent(teamKey)}/orange-review?empresa=${encodeURIComponent(empresa)}`, { cache: 'no-store' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Falha ao carregar comparação.');
      if (request !== generation) return;
      review = data; render();
    } catch (error) { status(error.message + ' Nenhum dado do Firebase foi alterado.'); }
    finally { lock(false); }
  }
  async function save() {
    if (busy || !review) return;
    const changes = selected(), count = Object.keys(changes).length;
    if (!count) { status('Marque ao menos um campo para atualizar.'); return; }
    if (!confirm(`Salvar ${count} campo(s) da equipe ${teamKey} no Firebase? Os campos não selecionados serão preservados.`)) return;
    lock(true); status('Salvando alterações no Firebase…');
    try {
      const response = await fetch('/api/teams/orange-review', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reviewToken: review.reviewToken, changes }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Não foi possível salvar.');
      review = null;
      window.dispatchEvent(new Event('team-catalog-saved'));
      status('Alterações salvas no cadastro do Firebase e registradas no histórico. A coleta original do Orange Pi foi preservada.');
      $('tbody').querySelectorAll('input').forEach(input => { input.disabled = true; });
    } catch (error) { status(error.message + ' Confira a mensagem antes de tentar novamente.'); }
    finally { lock(false); }
  }
  $('[data-close]').addEventListener('click', () => {
    if (Object.keys(selected()).length && review && !confirm('Fechar sem salvar os campos selecionados?')) return;
    dialog.close();
  });
  dialog.addEventListener('cancel', event => {
    if (busy || (review && Object.keys(selected()).length && !confirm('Fechar sem salvar os campos selecionados?'))) event.preventDefault();
  });
  dialog.addEventListener('close', () => { window.teamCatalog?.open(teamKey); });
  $('[data-refresh]').addEventListener('click', () => {
    if (review && Object.keys(selected()).length && !confirm('Recarregar a comparação e descartar os campos selecionados?')) return;
    load();
  });
  $('[data-differences]').addEventListener('change', updateRows);
  $('[data-use-received]').addEventListener('click', () => {
    for (const editor of editors.values()) {
      if (editor.available && editor.different) { editor.write(editor.received); editor.checkbox.checked = true; }
    }
    updateRows();
  });
  $('[data-maximize]').addEventListener('click', () => {
    const expanded = dialog.classList.toggle('isMaximized');
    $('[data-maximize]').textContent = expanded ? 'Restaurar tamanho' : 'Maximizar';
    $('[data-maximize]').setAttribute('aria-pressed', String(expanded));
  });
  $('[data-save]').addEventListener('click', save);
  window.teamOrangeReview = { open(key) { if (busy) return; teamKey = key; dialog.showModal(); load(); } };
})();
