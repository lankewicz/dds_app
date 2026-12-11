// Daily operation is a historical view; never turn daily values into current state.
(() => {
  const cache = new Map();
  const pending = new Map();
  const dailyFolder = 'rotalog/quilometragem/diario';
  const canonical = value => String(value || '').trim().normalize('NFKD').replace(/[\u0300-\u036f]/g, '')
    .toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const teamKey = value => String(value || '').trim().toUpperCase().replace(/\(\d+\)$/, '');
  const dateKey = date => new Intl.DateTimeFormat('en-CA', {timeZone: 'America/Sao_Paulo',
    year: 'numeric', month: '2-digit', day: '2-digit'}).formatToParts(date)
    .reduce((parts, part) => ({...parts, [part.type]: part.value}), {});
  function todayKey() {
    const parts = dateKey(new Date());
    return `${parts.year}-${parts.month}-${parts.day}`;
  }
  function numeric(value) {
    if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) throw new Error('Métrica diária inválida');
    return value;
  }
  function normalize(document, company, date) {
    const collected = Date.parse(document?.collectedAt);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(Date.parse(`${date}T00:00:00Z`))
        || new Date(`${date}T00:00:00Z`).toISOString().slice(0, 10) !== date
        || !document || canonical(document.empresaKey || document.empresa) !== canonical(company)
        || document.data !== date || !Number.isFinite(collected) || collected > Date.now() + 30000)
      throw new Error('Diário inválido ou de outra empresa');
    const totals = new Map();
    const official = document.resumoEquipes?.registros;
    if (Array.isArray(official)) {
      for (const record of official) {
        const key = teamKey(record.equipe);
        if (!key) throw new Error('Equipe diária inválida');
        const row = totals.get(key) || {services: 0};
        const services = numeric(record.servicosExecutados);
        if (!Number.isInteger(services)) throw new Error('Quantidade de serviços inválida');
        row.services += services;
        totals.set(key, row);
      }
    } else {
      if (!document.totaisPorEquipe || typeof document.totaisPorEquipe !== 'object'
          || Array.isArray(document.totaisPorEquipe)) throw new Error('Resumo diário ausente');
      const services = document.servicos || Object.values(document.protocolos || {});
      if (!Array.isArray(services)) throw new Error('Serviços diários inválidos');
      for (const key of Object.keys(document.totaisPorEquipe)) {
        totals.set(teamKey(key), {services: services.filter(service => teamKey(service.equipe) === teamKey(key)).length});
      }
    }
    return {date, collectedAt: document.collectedAt, totals};
  }
  async function decode(blob) {
    let bytes = new Uint8Array(await blob.arrayBuffer());
    if (bytes[0] === 31 && bytes[1] === 139) bytes = new Uint8Array(await new Response(
      new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
    return JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(bytes));
  }
  async function listDates(company) {
    const listing = await window.orangeTorre.listData(dailyFolder, company);
    const today = todayKey();
    return [...new Set(listing.entries.filter(entry => entry.kind === 'file'
      && /^\d{4}-\d{2}-\d{2}\.json\.gz$/.test(entry.name))
      .map(entry => entry.name.slice(0, 10)).filter(date => date < today))].sort().reverse();
  }
  async function downloadDay(company, date) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new Error('Data inválida');
    const {blob, source} = await window.orangeTorre.downloadData(`${dailyFolder}/${date}.json.gz`, company);
    const document = await decode(blob);
    return {document, source, value: normalize(document, company, date)};
  }
  async function readServiceHistory(company, date, vehicleCode) {
    const {document, value} = await downloadDay(company, date);
    const key = teamKey(vehicleCode);
    const rows = document.servicos ?? (document.protocolos ? Object.values(document.protocolos) : null);
    const completed = new Map();
    for (const row of Array.isArray(rows) ? rows : []) {
      if (teamKey(row?.equipe) !== key || !row.protocolo || !row.fimExecucao) continue;
      const protocol = String(row.protocolo);
      const start = String(row.inicioExecucao || '');
      const end = String(row.fimExecucao);
      completed.set(JSON.stringify([protocol, start, end]), {protocol, start, end});
    }
    const services = [...completed.values()].sort((left, right) => {
      const sortKey = stamp => stamp.replace(/^(\d{2})\/(\d{2})\/(\d{2,4})/, '$3-$2-$1');
      return sortKey(right.end).localeCompare(sortKey(left.end));
    });
    return {services, total: value.totals.get(key)?.services ?? null, hasDetails: Array.isArray(rows)};
  }
  async function readDaily(company, force = false) {
    const key = canonical(company), cached = cache.get(key);
    if (!force && cached && Date.now() - cached.at < (cached.value ? 300000 : 30000)) return cached;
    if (!pending.has(key)) pending.set(key, (async () => {
      let warning = null;
      try {
        for (const date of await listDates(company)) {
          try {
            const {value, source} = await downloadDay(company, date);
            if (cached?.value && (value.date < cached.value.date || value.date === cached.value.date
                && Date.parse(value.collectedAt) < Date.parse(cached.value.collectedAt))) {
              const retained = {...cached, at: Date.now(), warning: 'Mantida a última coleta diária válida; arquivo recebido é anterior.'};
              cache.set(key, retained);
              return retained;
            }
            const result = {at: Date.now(), value, source: source || 'orangepi', warning};
            cache.set(key, result);
            return result;
          } catch (error) { warning = 'O diário mais recente não pôde ser validado.'; }
        }
        warning = warning || 'Nenhuma coleta diária disponível.';
      } catch (error) { warning = 'Não foi possível consultar a coleta diária.'; }
      const result = {at: Date.now(), value: cached?.value || null, source: cached?.source,
        warning: cached?.value ? `${warning} Mantida a última coleta diária válida.` : warning};
      cache.set(key, result);
      return result;
    })().finally(() => pending.delete(key)));
    return pending.get(key);
  }
  function realtimeValid(data) {
    const source = data?.sources?.rotalog;
    const stamp = Date.parse(source?.updatedAt || data?.collectedAt || data?.serverTime);
    return Boolean(!(source ? source.stale : data?.stale) && !data?.collectionFailed && Number.isFinite(stamp)
      && Date.now() - stamp >= -30000 && Date.now() - stamp <= 1200000);
  }
  function applyActivity(items, daily) {
    const now = Date.now();
    const today = todayKey();
    const cutoff = Date.parse(`${today}T00:00:00-03:00`) - 7 * 86400000;
    const dailyDate = Date.parse(`${daily?.date}T00:00:00-03:00`);
    const recent = stamp => stamp >= cutoff && stamp <= now;
    return (items || []).map(item => {
      if (item.active !== false) return item;
      const key = teamKey(item.operacional?.veiculo || item.teamKey);
      const dds = item.ddsDays?.some((day, index) =>
        item.ddsHistory?.[index] === 'ok' && recent(Date.parse(`${day}T00:00:00-03:00`)));
      const opening = recent(Date.parse(item.turnoInicio)) || recent(Number(item.openedAtClientMs));
      const completed = recent(dailyDate) && daily.totals.get(key)?.services > 0;
      const orders = item.rotalogSnapshot?.ordensServico;
      const recentOrder = order => order?.statusAtual === 'CONCLUSAO' && recent(Date.parse(order.fimExecucao));
      const execution = recentOrder(orders?.atual) ||
        (Array.isArray(orders?.historico) && orders.historico.some(recentOrder));
      return dds || opening || completed || execution ? {...item, active: true} : item;
    });
  }
  async function adapt(data, company, force = false) {
    const realtime = realtimeValid(data);
    if (realtime && !data.items?.some(item => item.active === false))
      return {...data, monitorMode: 'realtime'};
    const daily = await readDaily(company, force);
    let items = applyActivity(data.items, daily.value);
    if (realtime) return {...data, items, monitorMode: 'realtime'};
    if (!daily.value) return {...data, items, monitorMode: 'stale', stale: true, dailyWarning: daily.warning};
    const {date, collectedAt, totals} = daily.value;
    if (!items.length) {
      items = [...totals.keys()].map(key => ({
        teamKey: key, equipe: key, setor: 'TODOS', active: totals.get(key).services > 0,
        ddsHistory: [], ddsDays: [], ddsTimes: {}, updatedAt: collectedAt,
      }));
    }
    const outdated = (Date.parse(`${todayKey()}T00:00:00Z`) - Date.parse(`${date}T00:00:00Z`)) > 86400000;
    return {...data, empresa: data.empresa || company, serverTime: data.serverTime || collectedAt,
      monitorMode: 'daily', stale: true, dailyReferenceDate: date,
      dailyCollectedAt: collectedAt, dailyOutdated: outdated, dailyWarning: daily.warning,
      dailyDataSource: daily.source, items: items.map(item => {
        const key = teamKey(item.operacional?.veiculo || item.teamKey);
        return {...item, estado: 'HISTORICO_DIARIO', atividadeStatus: null, monitorStatus: null,
          alerta: null, critico: false, rotalogSnapshot: null, operacional: {},
          lastContact: null, turnStatus: null, turnoInicio: null, turnoFim: null,
          ss: null, motivo: null, fila: null, dailySummary: {referenceDate: date, collectedAt, vehicleCode: key,
            ...(totals.get(key) || {services: null})}};
      })};
  }
  function dateLabel(date) { return String(date || '').split('-').reverse().join('/'); }
  function bindServiceHistory(company, vehicleCode) {
    const panel = document.getElementById('rtlServiceHistory');
    if (!panel) return;
    const select = panel.querySelector('[data-rtl-history-date]');
    const status = panel.querySelector('[data-rtl-history-status]');
    const results = panel.querySelector('[data-rtl-history-results]');
    panel.open = false;
    select.replaceChildren();
    select.disabled = true;
    results.replaceChildren();
    results.hidden = true;
    status.textContent = '';
    let request = 0;
    let listing = false;
    let loadedDate;
    const isCurrent = id => panel.ontoggle === openHistory && request === id;
    async function loadDate() {
      const date = select.value;
      const id = ++request;
      loadedDate = null;
      results.replaceChildren();
      results.hidden = true;
      status.textContent = 'Carregando serviços…';
      try {
        const {services, total, hasDetails} = await readServiceHistory(company, date, vehicleCode);
        if (!isCurrent(id)) return;
        loadedDate = date;
        status.textContent = services.length
          ? `${services.length} ${services.length === 1 ? 'registro concluído' : 'registros concluídos'} com protocolo.`
          : hasDetails && !total ? 'Nenhum serviço concluído encontrado nesta data.' : 'Detalhamento indisponível para esta data.';
        if (total !== null && services.length !== total) status.textContent += ` Total do resumo diário: ${total}.`;
        for (const service of services) {
          const entry = document.createElement('li');
          entry.textContent = `Protocolo ${service.protocol} · ${service.start ? `Início ${service.start} · ` : ''}Conclusão ${service.end}`;
          results.appendChild(entry);
        }
        results.hidden = services.length === 0;
      } catch (error) {
        if (isCurrent(id)) status.textContent = 'Não foi possível carregar o diário. Reabra o histórico para tentar novamente.';
      }
    }
    async function openHistory() {
      if (!panel.open || listing) return;
      if (select.options.length) {
        if (loadedDate !== select.value) await loadDate();
        return;
      }
      listing = true;
      const id = ++request;
      status.textContent = 'Consultando datas disponíveis…';
      try {
        const dates = await listDates(company);
        if (!isCurrent(id)) return;
        if (!dates.length) {
          status.textContent = 'Nenhum diário disponível.';
          return;
        }
        for (const date of dates) {
          const option = document.createElement('option');
          option.value = date;
          option.textContent = dateLabel(date);
          select.appendChild(option);
        }
        select.disabled = false;
        await loadDate();
      } catch (error) {
        if (isCurrent(id)) status.textContent = 'Não foi possível consultar as datas. Reabra o histórico para tentar novamente.';
      } finally {
        listing = false;
      }
    }
    panel.ontoggle = openHistory;
    select.onchange = loadDate;
  }
  function syncLabel(meta, fmtTime) {
    if (meta.monitorMode === 'daily') {
      const stamp = new Intl.DateTimeFormat('pt-BR', {timeZone: 'America/Sao_Paulo', dateStyle: 'short', timeStyle: 'medium'})
        .format(new Date(meta.dailyCollectedAt));
      return `Modo diário · ROTALOG de ${dateLabel(meta.dailyReferenceDate)} · Coletado em ${stamp}`
        + (meta.dailyOutdated ? ' · Atualização diária atrasada' : '') + (meta.dailyWarning ? ` · ${meta.dailyWarning}` : '');
    }
    return `Atualizado: ${fmtTime(meta.serverTime)}`
      + (meta.dataSource ? ` · ${meta.dataSource === 'firebase' ? 'Firebase (backup)' : 'Orange Pi'}` : '')
      + (meta.stale ? ' · Fonte desatualizada' : '') + (meta.dailyWarning ? ` · ${meta.dailyWarning}` : '');
  }
  window.monitorDaily = {adapt, normalize, realtimeValid, syncLabel, dateLabel, listDates, readServiceHistory, bindServiceHistory};
})();
