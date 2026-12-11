/* Read-only timeline. RTL evidence never becomes an approved assignment here. */
(() => {
  const dialog = document.createElement('dialog');
  dialog.className = 'teamCatalog teamHistory isMaximized';
  dialog.setAttribute('aria-labelledby', 'teamHistoryTitle');
  dialog.innerHTML = `<header class="teamCatalogHeader historyHero"><div><h2 id="teamHistoryTitle">Histórico da equipe</h2><p data-team-summary></p><p class="historyMeta" data-vehicle-summary></p></div><button type="button" class="btnSecondary" data-close>Fechar</button></header>
    <nav class="historyTabs" role="tablist" aria-label="Fontes do histórico"><button id="historyOverviewTab" type="button" role="tab" aria-controls="historyOverview" aria-selected="true" data-tab="overview">Visão geral</button><button id="historyAuditTab" type="button" role="tab" aria-controls="historyAudit" aria-selected="false" data-tab="audit">Atualizações</button><button id="historyMonthsTab" type="button" role="tab" aria-controls="historyMonths" aria-selected="false" data-tab="months">Competências</button><button id="historyRtlTab" type="button" role="tab" aria-controls="historyRtl" aria-selected="false" data-tab="rtl">Observações do RTL</button></nav>
    <div class="historyFilters" data-history-filters hidden><label>Buscar no histórico carregado<input type="search" data-search placeholder="Campo, valor ou responsável"></label><label>Competência / mês observado<input type="month" data-month></label><button type="button" class="btnSecondary" data-clear>Limpar filtros</button></div>
    <p data-message role="status" aria-live="polite"></p>
    <div class="historyScroll"><section id="historyOverview" role="tabpanel" aria-labelledby="historyOverviewTab">
      <div class="historyOverviewCards">
        <button type="button" class="historyOverviewCard" data-open-history="months"><strong>Competências</strong><span>Confira vínculos por mês e datas de vigência.</span><span class="historyCardAction">Ver competências <span aria-hidden="true">→</span></span></button>
        <button type="button" class="historyOverviewCard" data-open-history="audit"><strong>Atualizações</strong><span>Compare o antes e o depois das alterações registradas.</span><span class="historyCardAction">Ver atualizações <span aria-hidden="true">→</span></span></button>
        <button type="button" class="historyOverviewCard" data-open-history="rtl"><strong>Observações do RTL</strong><span>Consulte a composição e os prefixos observados por período.</span><span class="historyCardAction">Consultar RTL <span aria-hidden="true">→</span></span></button>
      </div>
      <details class="historyCurrent"><summary>Dados atuais da equipe</summary><div data-current></div></details>
    </section><section id="historyAudit" role="tabpanel" aria-labelledby="historyAuditTab" hidden><p class="historyScope" data-scope></p><div class="historyTimeline" data-audit></div><button type="button" class="btnSecondary" data-more hidden>Carregar atualizações anteriores</button></section>
    <section id="historyMonths" role="tabpanel" aria-labelledby="historyMonthsTab" hidden><p class="historyScope">Vínculos salvos para cada competência. A atribuição mensal e a formação ao final do mês podem ser diferentes quando houve movimentações.</p><div class="historyTimeline" data-months></div></section>
    <section id="historyRtl" role="tabpanel" aria-labelledby="historyRtlTab" hidden><div class="historyRtlNotice">Observações do coletor. Estes registros não confirmam transferências nem alteram os vínculos salvos.</div><div class="historyFilters"><label>Desde<input type="date" data-start required></label><label>Até<input type="date" data-end required></label><button type="button" class="btnSecondary" data-load-rtl>Consultar RTL</button></div><p class="historyScope" data-rtl-scope></p><div data-rtl></div></section></div>`;
  document.body.append(dialog);
  const $ = selector => dialog.querySelector(selector);
  let key = '', data = null, audit = [], rtl = null, generation = 0, auditBusy = false, rtlBusy = false;
  const node = (tag, value, cls) => { const n = document.createElement(tag); if (value != null) n.textContent = value; if (cls) n.className = cls; return n; };
  const day = value => /^\d{4}-\d{2}-\d{2}$/.test(value || '') ? value.split('-').reverse().join('/') : value || 'Não registrada';
  const time = value => { const parsed = new Date(value); return value && !Number.isNaN(parsed.getTime()) ? parsed.toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' }) : 'Data não registrada'; };
  const normalize = value => String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('pt-BR');
  function format(value) {
    if (value == null || value === '') return 'Não informado';
    if (Array.isArray(value) && value.every(p => typeof p === 'object' && p?.fullName)) return value.map(p => `${p.fullName}${p.registration ? ' · matrícula ' + p.registration : ''}`).join('\n') || 'Não informado';
    if (Array.isArray(value)) return value.join(' / ') || 'Não informado';
    if (typeof value === 'object') return window.teamCatalogData?.display(value) || JSON.stringify(value, null, 2);
    return String(value);
  }
  function matches(value, month, filterMonth = true) {
    return (!filterMonth || !$('[data-month]').value || month === $('[data-month]').value) && normalize(JSON.stringify(value)).includes(normalize($('[data-search]').value));
  }
  function card(title, badge) {
    const article = node('article', null, 'historyEntry'), heading = node('header');
    heading.append(node('h3', title), node('span', badge, 'historyBadge')); article.append(heading); return article;
  }
  function facts(container, values) {
    values = { ...(values || {}) };
    if (!Object.hasOwn(values, 'licensePlate') && Object.hasOwn(values, 'plate')) values.licensePlate = values.plate;
    const labels = { city: 'Cidade/base', cityBase: 'Cidade/base', contract: 'Contrato', agency: 'Agência', vehicleCode: 'Veículo/código', licensePlate: 'Placa', tracker: 'Rastreador', insurance: 'Seguro', vehicleBlock: 'Bloqueio', teamType: 'Tipo', workScheduleNote: 'Turno / observação', workSchedule: 'Turno / escala', tablet: 'Tablet', tabletPhone: 'Nº do tablet', electricians: 'Eletricistas', members: 'Integrantes' };
    const historicalFields = new Set(['licensePlate', 'tracker', 'insurance', 'vehicleBlock']);
    const grid = node('dl', null, 'historyFacts');
    Object.entries(labels).forEach(([field, label]) => {
      if ((!Object.hasOwn(values, field) && !historicalFields.has(field)) || (field === 'cityBase' && values.city) || (field === 'members' && values.electricians?.length) || (field === 'workSchedule' && values.workScheduleNote)) return;
      const item = node('div'); item.append(node('dt', label), node('dd', Object.hasOwn(values, field) ? format(values[field]) : 'Não registrado neste período')); grid.append(item);
    }); container.append(grid);
  }
  function drawAudit() {
    const list = $('[data-audit]'); list.replaceChildren();
    const items = audit.filter(item => matches(item, item.monthKey || null));
    for (const item of items) {
      const title = { confirmed: 'Competência confirmada', pending: 'Pendência registrada', accepted: 'Cadastro atualizado' }[item.decision] || 'Decisão registrada';
      const entry = card(title, item.monthKey || 'Cadastro atual');
      entry.append(node('p', `${time(item.recordedAt)} · ${item.actor || 'Responsável não registrado'}`, 'historyMeta'));
      if (item.effectiveFrom) entry.append(node('p', `Vigência informada: ${day(item.effectiveFrom)}`, 'historyMeta'));
      if (item.fileName) entry.append(node('p', 'Arquivo: ' + item.fileName, 'historyMeta'));
      if (item.note) entry.append(node('p', item.note));
      if (!item.changes.length) entry.append(node('p', 'Decisão registrada sem alteração dos campos cadastrais.', 'historyScope'));
      else {
        for (const change of item.changes) {
          const block = node('div', null, 'historyChange'); block.append(node('h4', change.label));
          const grid = node('div', null, 'historyBeforeAfter');
          const before = node('div'), after = node('div'); before.append(node('span', 'Antes'), node('p', format(change.before))); after.append(node('span', 'Depois'), node('p', format(change.after))); grid.append(before, after); block.append(grid); entry.append(block);
        }
      } list.append(entry);
    }
    if (!items.length) list.append(node('p', audit.length ? 'Nenhum registro carregado corresponde aos filtros. Use Carregar atualizações anteriores para ampliar a busca.' : 'Nenhuma decisão registrada nesta fonte para a equipe.', 'historyEmpty'));
  }
  function drawMonths() {
    const list = $('[data-months]'); list.replaceChildren();
    const items = (data?.months || []).filter(item => matches(item, item.monthKey));
    for (const item of items) {
      const label = item.status === 'pending' ? 'Pendente' : item.frozenByImport ? 'Herdado e salvo pela importação' : 'Confirmado';
      const entry = card(item.monthKey, label);
      entry.append(node('p', `${time(item.recordedAt)} · ${item.actor || 'Responsável não registrado'}`, 'historyMeta'));
      if (item.inheritedFrom) entry.append(node('p', 'Ponto de partida herdado de ' + item.inheritedFrom, 'historyMeta'));
      facts(entry, item.values);
      if (item.note) entry.append(node('p', item.note));
      if (item.periods?.length) {
        const details = node('details'); details.append(node('summary', 'Períodos registrados no mês'));
        for (const period of item.periods) { const block = node('div', null, 'historyPeriod'); block.append(node('h4', `Desde ${day(period.from)}${period.untilExclusive ? ' até antes de ' + day(period.untilExclusive) : ' até o fim do mês'}`)); facts(block, period.values); details.append(block); }
        entry.append(details);
      }
      if (item.closingValues && JSON.stringify(item.closingValues) !== JSON.stringify(item.values)) { const details = node('details'); details.append(node('summary', 'Formação ao final do mês')); facts(details, item.closingValues); entry.append(details); }
      list.append(entry);
    }
    if (!items.length) list.append(node('p', 'Nenhum vínculo mensal salvo corresponde aos filtros.', 'historyEmpty'));
    if (data?.monthsTruncated) list.append(node('p', 'Exibidas as 120 competências mais recentes.', 'historyScope'));
  }
  function drawRtl() {
    const list = $('[data-rtl]'); list.replaceChildren(); if (!rtl) return;
    const month = $('[data-month]').value;
    const items = rtl.segments.filter(item => matches(item, null, false) && (!month || item.observedMonths.includes(month)));
    for (const item of items) {
      const entry = card(item.codes.join(' / '), item.sameDayMultipleCodes ? 'Mais de um código no mesmo dia' : 'Observado no RTL');
      entry.append(node('p', `Primeira observação: ${day(item.firstObserved)} · Última: ${day(item.lastObserved)} · ${item.observedDays} dia(s) com registro.`, 'historyMeta'));
      entry.append(node('p', format(item.members), 'historyCrew'));
      if (item.sameDayMultipleCodes) entry.append(node('p', 'Confira os turnos antes de determinar a data de transferência.', 'historyScope'));
      const codes = node('div', null, 'historyRelated');
      item.codes.filter(code => code !== key).forEach(code => { const button = node('button', 'Histórico de ' + code, 'btnSecondary'); button.type = 'button'; button.addEventListener('click', () => open(code)); codes.append(button); }); entry.append(codes);
      if (item.references.length) { const details = node('details'); details.append(node('summary', 'Referências de turno (amostra)')); item.references.forEach(ref => details.append(node('p', ref, 'historyMeta'))); entry.append(details); }
      list.append(entry);
    }
    if (!items.length) list.append(node('p', 'Nenhuma formação com duas matrículas identificadas foi encontrada para este código no período e nos filtros escolhidos.', 'historyEmpty'));
    if (rtl.truncated) list.append(node('p', 'Exibidos os 300 grupos mais recentes. Reduza o período para consultar os demais.', 'historyScope'));
  }
  function redraw() { drawAudit(); drawMonths(); drawRtl(); }
  async function loadHistory(more = false) {
    if (auditBusy || !key) return; auditBusy = true;
    const request = generation, team = key; $('[data-more]').disabled = true; $('[data-message]').textContent = 'Carregando decisões e competências…';
    try {
      const query = new URLSearchParams(); if (more && data?.nextCursor) query.set('cursor', data.nextCursor);
      const response = await fetch(`/api/teams/${encodeURIComponent(team)}/history?${query}`, { cache: 'no-store' }); const body = await response.json();
      if (request !== generation) return;
      if (!response.ok) throw new Error(body.detail || 'Não foi possível ler o histórico.');
      data = body; audit = more ? [...new Map([...audit, ...body.decisions].map(entry => [entry.id, entry])).values()] : body.decisions;
      $('#teamHistoryTitle').textContent = 'Histórico da equipe ' + body.team.teamKey;
      $('[data-team-summary]').textContent = `Cadastro atual: ${body.team.city || 'cidade não informada'} · contrato ${body.team.contract || 'não informado'}`;
      $('[data-vehicle-summary]').textContent = `Placa: ${format(body.team.licensePlate)} · Rastreador: ${format(body.team.tracker)} · Seguro: ${format(body.team.insurance)}`;
      $('[data-current]').replaceChildren(); facts($('[data-current]'), body.team);
      $('[data-scope]').textContent = body.scope; $('[data-more]').hidden = !body.nextCursor; redraw();
      $('[data-message]').textContent = `${audit.length} atualização(ões) carregada(s) · ${body.months.length} competência(s).`;
    } catch (error) { if (request === generation) $('[data-message]').textContent = error.message; }
    finally { if (request === generation) { auditBusy = false; $('[data-more]').disabled = false; } }
  }
  async function loadRtl() {
    if (rtlBusy || !key) return;
    const first = $('[data-start]'), last = $('[data-end]'); if (!first.reportValidity() || !last.reportValidity()) return;
    rtlBusy = true; const request = generation; $('[data-load-rtl]').disabled = true; $('[data-rtl-scope]').textContent = 'Consultando o histórico publicado pelo RTL…';
    try {
      const query = new URLSearchParams({ start: first.value, end: last.value });
      const response = await fetch(`/api/teams/${encodeURIComponent(key)}/history/rotalog?${query}`, { cache: 'no-store' }); const body = await response.json();
      if (request !== generation) return;
      if (!response.ok) throw new Error(body.detail || 'Não foi possível consultar o RTL.');
      rtl = body; $('[data-rtl-scope]').textContent = `${body.source}. Cobertura publicada: ${day(body.sourceFirstDay)} a ${day(body.sourceLastDay)}. ${body.scope}`; drawRtl();
    } catch (error) { if (request === generation) { rtl = null; $('[data-rtl]').replaceChildren(); $('[data-rtl-scope]').textContent = error.message; } }
    finally { if (request === generation) { rtlBusy = false; $('[data-load-rtl]').disabled = false; } }
  }
  function switchTab(name) {
    const ids = { overview: 'historyOverview', audit: 'historyAudit', months: 'historyMonths', rtl: 'historyRtl' };
    dialog.querySelectorAll('[data-tab]').forEach(button => {
      const selected = button.dataset.tab === name;
      button.setAttribute('aria-selected', String(selected));
      button.tabIndex = selected ? 0 : -1;
    });
    $('[data-history-filters]').hidden = name === 'overview';
    Object.entries(ids).forEach(([which, id]) => { $('#' + id).hidden = which !== name; });
    $('.historyScroll').scrollTop = 0;
    if (name === 'rtl' && !rtl) loadRtl();
  }
  function open(team) {
    ++generation; key = team; audit = []; data = null; rtl = null; auditBusy = false; rtlBusy = false;
    $('[data-search]').value = ''; $('[data-month]').value = ''; $('[data-audit]').replaceChildren(); $('[data-months]').replaceChildren(); $('[data-rtl]').replaceChildren();
    $('[data-more]').hidden = true; $('[data-load-rtl]').disabled = false; $('[data-rtl-scope]').textContent = ''; $('[data-scope]').textContent = '';
    const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'America/Sao_Paulo' }); const year = Number(today.slice(0, 4)) - (today.slice(5, 7) < '06' ? 1 : 0);
    $('[data-start]').value = year + '-06-01'; $('[data-end]').value = today;
    $('#teamHistoryTitle').textContent = 'Histórico da equipe ' + team; $('[data-team-summary]').textContent = ''; $('[data-vehicle-summary]').textContent = ''; $('[data-current]').replaceChildren();
    $('.historyCurrent').open = false;
    switchTab('overview'); if (!dialog.open) dialog.showModal(); loadHistory();
  }
  $('[data-close]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => { ++generation; window.teamCatalog?.open(key); });
  $('[data-more]').addEventListener('click', () => loadHistory(true)); $('[data-load-rtl]').addEventListener('click', loadRtl);
  $('[data-search]').addEventListener('input', redraw); $('[data-month]').addEventListener('change', redraw);
  $('[data-clear]').addEventListener('click', () => { $('[data-search]').value = ''; $('[data-month]').value = ''; redraw(); });
  dialog.querySelectorAll('[data-tab]').forEach(button => button.addEventListener('click', () => switchTab(button.dataset.tab)));
  dialog.querySelectorAll('[data-open-history]').forEach(button => button.addEventListener('click', () => {
    const tab = $('[data-tab="' + button.dataset.openHistory + '"]');
    switchTab(tab.dataset.tab); tab.focus();
  }));
  dialog.querySelector('[role="tablist"]').addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    const buttons = [...dialog.querySelectorAll('[data-tab]')], index = buttons.indexOf(document.activeElement);
    if (index < 0) return;
    event.preventDefault(); const next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + buttons.length) % buttons.length;
    switchTab(buttons[next].dataset.tab); buttons[next].focus();
  });
  window.teamHistory = { open };
})();
