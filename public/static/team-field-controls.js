/* Controles compartilhados para cadastro, edição e conferência mensal. */
(function (root) {
  const plain = value => String(value ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().toUpperCase();
  function yesNo(field, value) {
    const text = plain(value);
    if (['SIM', 'TRUE', '1', 'YES'].includes(text) || (field === 'insurance' && text === 'OK')) return 'Sim';
    if (['NAO', 'FALSE', '0', 'NO'].includes(text)) return 'Não';
    return String(value ?? '').trim();
  }
  function plate(value) {
    let raw = '';
    for (const char of String(value ?? '').toUpperCase().replace(/[^A-Z0-9]/g, '')) {
      const pattern = raw.length < 3 ? /[A-Z]/ : raw.length === 4 ? /[A-Z0-9]/ : /[0-9]/;
      if (raw.length < 7 && pattern.test(char)) raw += char;
    }
    return raw.length <= 3 || (raw.length >= 5 && /[A-Z]/.test(raw[4])) ? raw : raw.slice(0, 3) + '-' + raw.slice(3);
  }
  function setValue(control, value) {
    if (control.dataset.yesNoField) {
      const normalized = yesNo(control.dataset.yesNoField, value);
      control.querySelectorAll('[data-legacy]').forEach(option => option.remove());
      if (normalized && !['Sim', 'Não'].includes(normalized)) {
        const legacy = document.createElement('option'); legacy.value = normalized;
        legacy.textContent = 'Atual: ' + normalized; legacy.dataset.legacy = 'true'; control.append(legacy);
      }
      control.value = normalized;
    } else control.value = control.dataset.brazilPlate ? plate(value) : value ?? '';
  }
  function booleanSelect(field, value = '') {
    const control = document.createElement('select'); control.dataset.yesNoField = field;
    for (const [key, title] of [['', 'Não informado'], ['Sim', 'Sim'], ['Não', 'Não']]) {
      const option = document.createElement('option'); option.value = key; option.textContent = title; control.append(option);
    }
    setValue(control, value); return control;
  }
  function attachPlate(control) {
    control.dataset.brazilPlate = 'true'; control.maxLength = 8;
    control.pattern = '[A-Z]{3}(-[0-9]{4}|[0-9][A-Z][0-9]{2})';
    control.placeholder = 'ABC-1234 ou ABC1D23'; control.autocapitalize = 'characters';
    control.title = 'Placa brasileira: ABC-1234 (antiga) ou ABC1D23 (Mercosul).';
    control.addEventListener('input', () => {
      const caret = control.selectionStart, before = control.value;
      control.value = plate(before);
      if (caret != null && caret < before.length) { const next = plate(before.slice(0, caret)).length; control.setSelectionRange(next, next); }
    });
    control.addEventListener('blur', () => { control.value = plate(control.value); });
  }
  const api = { yesNo, plate, setValue, booleanSelect, attachPlate };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.teamFieldControls = api;
})(typeof window !== 'undefined' ? window : globalThis);
