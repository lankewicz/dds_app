/* Conversão da tabela copiada do Excel; não executa gravações. */
(function (root) {
  function parse(text) {
    const rows = [];
    const seen = new Set();
    String(text).replace(/^\uFEFF/, '').split(/\r?\n/).forEach((line, index) => {
      if (!line.trim()) return;
      const c = line.split('\t').map(value => {
        const text = value.trim();
        const normalized = text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toUpperCase();
        return ['NAO IDENTIFICADO', 'NAO INFORMADO', 'N/A', '-'].includes(normalized) ? '' : text;
      });
      if (/^VE[IÍ]CULO$/i.test(c[0])) return;
      if (c.length !== 14) throw new Error(`Linha ${index + 1}: esperadas 14 colunas, recebidas ${c.length}.`);
      const vehicle = c[0].toUpperCase();
      if (!/^[A-Z0-9-]{2,30}$/.test(vehicle)) throw new Error(`Linha ${index + 1}: veículo inválido.`);
      if (seen.has(vehicle)) throw new Error(`Linha ${index + 1}: veículo ${vehicle} repetido.`);
      seen.add(vehicle);
      rows.push({ vehicle, contract: c[1], agency: c[2], city: c[3], workSchedule: c[4],
        tablet: c[5].replace(/\s+/g, '').toUpperCase(), teamType: c[6].toUpperCase(),
        tabletPhone: c[7], members: c.slice(8, 10).filter(Boolean), tracker: c[10],
        vehicleBlock: c[11], licensePlate: c[12].toUpperCase(), insurance: c[13] });
    });
    if (!rows.length) throw new Error('Cole pelo menos uma linha da planilha.');
    return rows;
  }
  function display(value) {
    if (value === null || value === undefined || value === '') return '';
    if (typeof value !== 'object') return String(value);
    if (Array.isArray(value)) return value.map(display).filter(Boolean).join(' / ');
    if (Array.isArray(value.days)) {
      const names = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'];
      const groups = new Map();
      value.days.forEach(day => {
        if (!day || !Number.isInteger(day.dayOfWeek) || day.dayOfWeek < 1 || day.dayOfWeek > 7) return;
        const hours = day.isRestDay ? 'folga' : [[day.entry1, day.exit1], [day.entry2, day.exit2]]
          .map(pair => pair.filter(v => typeof v === 'string' && v.trim()).join('–')).filter(Boolean).join(' / ');
        if (!hours) return;
        if (!groups.has(hours)) groups.set(hours, []);
        groups.get(hours).push(names[day.dayOfWeek - 1]);
      });
      return [...groups].map(([hours, days]) => days.join('/') + ': ' + hours).join(' · ');
    }
    const start = value.start || value.inicio || value.horaEntrada || value.entrada;
    const end = value.end || value.fim || value.horaSaida || value.saida;
    return [start, end].filter(v => typeof v === 'string' && v.trim()).join(' às ');
  }
  function sameValue(field, left, right) {
    if (typeof window !== 'undefined' && window.teamFieldControls) {
      if (['insurance', 'vehicleBlock'].includes(field)) { left = window.teamFieldControls.yesNo(field, left); right = window.teamFieldControls.yesNo(field, right); }
      if (field === 'licensePlate') { left = window.teamFieldControls.plate(left); right = window.teamFieldControls.plate(right); }
    }
    const normalize = value => String(value ?? '').trim().replace(/\s+/g, ' ').toUpperCase();
    if (field === 'electricians') {
      const signature = value => (Array.isArray(value) ? value : [])
        .map(person => [normalize(person.registration), normalize(person.fullName)].join('|')).sort();
      return JSON.stringify(signature(left)) === JSON.stringify(signature(right));
    }
    return normalize(display(left)) === normalize(display(right));
  }
  const api = { parse, display, sameValue };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.teamCatalogData = api;
})(typeof window !== 'undefined' ? window : globalThis);
