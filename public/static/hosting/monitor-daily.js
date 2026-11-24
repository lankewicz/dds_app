// Daily operation is a historical view; never turn daily values into current state.
(() => {
  const cache = new Map();
  const pending = new Map();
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
        const row = totals.get(key) || {services: 0, kmInformed: 0, kmAuthorized: 0};
        const services = numeric(record.servicosExecutados);
        if (!Number.isInteger(services)) throw new Error('Quantidade de serviços inválida');
        row.services += services;
        row.kmInformed += numeric(record.kmInformado);
        row.kmAuthorized += numeric(record.kmAutorizadoFinal);
        totals.set(key, row);
      }
    } else {
      if (!document.totaisPorEquipe || typeof document.totaisPorEquipe !== 'object'
          || Array.isArray(document.totaisPorEquipe)) throw new Error('Resumo diário ausente');
      const services = document.servicos || Object.values(document.protocolos || {});
      if (!Array.isArray(services)) throw new Error('Serviços diários inválidos');
      for (const [key, row] of Object.entries(document.totaisPorEquipe)) {
        totals.set(teamKey(key), {services: services.filter(service => teamKey(service.equipe) === teamKey(key)).length,
          kmInformed: numeric(row.kmInformado), kmAuthorized: numeric(row.kmAutorizadoFinal)});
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
  async function readDaily(company, force = false) {
    const key = canonical(company), cached = cache.get(key);
    if (!force && cached && Date.now() - cached.at < (cached.value ? 300000 : 30000)) return cached;
    if (!pending.has(key)) pending.set(key, (async () => {
      let warning = null;
      try {
        const folder = 'rotalog/quilometragem/diario';
        const listing = await window.orangeTorre.listData(folder, company);
        const today = todayKey();
        const candidates = (listing.entries || []).filter(entry => entry.kind === 'file'
          && /^\d{4}-\d{2}-\d{2}\.json\.gz$/.test(entry.name) && entry.name.slice(0, 10) < today)
          .sort((left, right) => right.name.localeCompare(left.name));
        for (const candidate of candidates) {
          try {
            const {blob, source} = await window.orangeTorre.downloadData(`${folder}/${candidate.name}`, company);
            const value = normalize(await decode(blob), company, candidate.name.slice(0, 10));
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
  async function adapt(data, company, force = false) {
    if (realtimeValid(data)) return {...data, monitorMode: 'realtime'};
    const daily = await readDaily(company, force);
    if (!daily.value) return {...data, monitorMode: 'stale', stale: true, dailyWarning: daily.warning};
    const {date, collectedAt, totals} = daily.value;
    const outdated = (Date.parse(`${todayKey()}T00:00:00Z`) - Date.parse(`${date}T00:00:00Z`)) > 86400000;
    return {...data, monitorMode: 'daily', stale: true, dailyReferenceDate: date,
      dailyCollectedAt: collectedAt, dailyOutdated: outdated, dailyWarning: daily.warning,
      dailyDataSource: daily.source, items: (data.items || []).map(item => {
        const key = teamKey(item.operacional?.veiculo || item.teamKey);
        return {...item, estado: 'HISTORICO_DIARIO', atividadeStatus: null, monitorStatus: null,
          alerta: null, critico: false, rotalogSnapshot: null, operacional: {},
          lastContact: null, turnStatus: null, turnoInicio: null, turnoFim: null,
          ss: null, motivo: null, fila: null, dailySummary: {referenceDate: date, collectedAt, vehicleCode: key,
            ...(totals.get(key) || {services: null, kmInformed: null, kmAuthorized: null})}};
      })};
  }
  function dateLabel(date) { return String(date || '').split('-').reverse().join('/'); }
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
  window.monitorDaily = {adapt, normalize, realtimeValid, syncLabel, dateLabel};
})();
