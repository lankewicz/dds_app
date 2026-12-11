/* Abas compartilham o mesmo formulário: trocar de seção preserva os valores. */
(() => {
  const modal = document.getElementById('teamFormModal');
  if (!modal) return;
  const tabs = [...modal.querySelectorAll('[data-team-form-tab]')];
  const panels = tabs.map(tab => document.getElementById(tab.getAttribute('aria-controls')));
  if (tabs.length !== 3 || panels.some(panel => !panel)) return;
  const members = modal.querySelector('#membersContainer')?.closest('.formField');
  const equipment = modal.querySelector('#equipmentCards')?.closest('.formField');
  if (members) {
    modal.querySelector('[data-team-form-members]').append(members);
    members.querySelector(':scope > .formLabel')?.setAttribute('hidden', '');
  }
  if (equipment) {
    modal.querySelector('[data-team-form-equipment]').append(equipment);
    equipment.querySelector(':scope > .formLabel')?.setAttribute('hidden', '');
  }
  const basics = modal.querySelector('[data-team-basic-fields]');
  const vehicle = modal.querySelector('[data-team-vehicle-fields]');
  for (const field of ['licensePlate', 'tracker', 'vehicleBlock', 'insurance']) {
    const label = modal.querySelector(`[data-team-metadata="${field}"]`)?.closest('.formField');
    if (label && vehicle) vehicle.append(label);
  }
  if (basics) {
    modal.querySelector('[data-team-metadata="city"]')?.closest('.formField')?.classList.add('teamCityField');
    modal.querySelector('[data-team-metadata="workSchedule"]')?.closest('.formField')?.classList.add('teamScheduleField');
  }
  const management = modal.querySelector('.teamManagementActions');
  if (management) modal.querySelector('[data-team-actions]').append(management);
  const membersContainer = modal.querySelector('#membersContainer');
  function countMembers() {
    const count = membersContainer?.querySelectorAll('.memberRow').length || 0;
    const badge = modal.querySelector('[data-team-member-count]');
    if (badge) badge.textContent = `${count} integrante${count === 1 ? '' : 's'}`;
  }
  if (membersContainer) new MutationObserver(countMembers).observe(membersContainer, { childList: true });
  countMembers();
  modal.classList.add('teamFormTabsEnabled');
  function select(name, focus = false) {
    const selected = tabs.findIndex(tab => tab.dataset.teamFormTab === name);
    if (selected < 0) return;
    tabs.forEach((tab, index) => {
      tab.setAttribute('aria-selected', String(index === selected));
      tab.tabIndex = index === selected ? 0 : -1;
      panels[index].hidden = index !== selected;
    });
    const body = modal.querySelector('.teamFormBody'); if (body) body.scrollTop = 0;
    if (focus) tabs[selected].focus();
  }
  function revealField(field) {
    const index = panels.findIndex(panel => panel.contains(field));
    if (index < 0) return;
    select(tabs[index].dataset.teamFormTab);
    let parent = field.parentElement;
    while (parent && parent !== panels[index]) { if (parent.tagName === 'DETAILS') parent.open = true; parent = parent.parentElement; }
  }
  tabs.forEach(tab => tab.addEventListener('click', () => select(tab.dataset.teamFormTab)));
  modal.querySelector('[role="tablist"]').addEventListener('keydown', event => {
    const index = tabs.indexOf(document.activeElement);
    if (index < 0 || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    select(tabs[next].dataset.teamFormTab, true);
  });
  modal.querySelector('#teamForm')?.addEventListener('invalid', event => revealField(event.target), true);
  window.teamFormTabs = { reset: () => select('cadastro'), revealField };
  select('cadastro');
})();
