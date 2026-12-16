// A identidade do operador é verificada no servidor. Cada aba tem sua reserva.
const fiscalSession = crypto.randomUUID();
const reservationState = { key: null, expires: 0, busy: false, version: 0, locks: {} };

function reservationPayload(row) {
    return { id: row.id, row_key: row.row_key, session_id: fiscalSession };
}

function hasReservation(notify = true) {
    const row = ROWS.find(r => r.id === currentId);
    const valid = !!row && reservationState.key === row.row_key && reservationState.expires > Date.now() && !reservationState.busy;
    if (!valid && notify) showToast('Selecione uma linha livre para começar.', 'warning');
    return valid;
}

function updateReservationControls() {
    const valid = hasReservation(false);
    document.querySelectorAll('.btn-copy-field, #btn-copied, #btn-pending, #btn-emitir-nfse, #btn-confirm-nfse, #btn-save-aliq, #btn-cancel-aliq').forEach(el => { el.disabled = !valid; });
    const input = document.getElementById('det-aliq');
    if (input) input.disabled = !valid;
    let status = document.getElementById('reservation-status');
    const preview = document.getElementById('det-preview');
    if (!status && preview) {
        status = document.createElement('div');
        status.id = 'reservation-status';
        status.style.cssText = 'font-size:0.85rem;padding:8px 0;color:var(--text-muted)';
        preview.parentNode.insertBefore(status, preview);
    }
    if (status) status.textContent = reservationState.busy ? 'Reservando linha…' : valid ? 'Linha reservada para você. Ao trocar de linha, esta será liberada.' : 'Selecione uma linha livre para começar.';
}

async function reserveRow(row, renew = false) {
    const version = reservationState.version;
    const previousKey = reservationState.key;
    const response = await fetch('/boletim-cidades/api/reservas', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({...reservationPayload(row), previous_key: previousKey, renew})
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Não foi possível reservar esta linha.');
    if (renew && version !== reservationState.version) return;
    if (previousKey && previousKey !== row.row_key) {
        delete reservationState.locks[previousKey];
    }
    reservationState.key = row.row_key;
    // Margem evita continuar operando até o último segundo da reserva.
    reservationState.expires = Date.parse(data.expires_at) - 5000;
    reservationState.version++;
    reservationState.locks[row.row_key] = {nome: 'você', minha: true};
}

function loseReservation(message) {
    reservationState.key = null;
    reservationState.expires = 0;
    reservationState.version++;
    currentId = null;
    if (typeof clearDetailFields === 'function') {
        clearDetailFields();
    } else {
        const preview = document.getElementById('det-preview');
        if (preview) preview.textContent = '';
    }
    closeNfseModal();
    renderTable();
    updateReservationControls();
    showToast(message, 'warning');
}

async function refreshReservations() {
    const version = reservationState.version;
    try {
        const response = await fetch('/boletim-cidades/api/reservas', {headers: {'X-Fiscal-Session': fiscalSession}, cache: 'no-store'});
        if (!response.ok) return;
        const data = await response.json();
        if (version !== reservationState.version || reservationState.busy) return;
        reservationState.locks = data.reservas;
        // Atualiza o andamento dos outros operadores sem perder edição de alíquota.
        if (data.rows) {
            const remote = new Map(data.rows.map(row => [row.row_key, row]));
            for (const row of ROWS) {
                const updated = remote.get(row.row_key);
                if (updated) for (const field of ['copiado', 'nf_emitida', 'nf_numero', 'nf_pdf_url', 'nf_status']) row[field] = updated[field];
            }
            if (reservationState.key && !remote.has(reservationState.key)) {
                loseReservation('A lista de pedidos mudou. Atualize a página.');
                return;
            }
        }
        if (reservationState.key && !data.reservas[reservationState.key]?.minha) {
            loseReservation('Sua reserva expirou. Selecione uma linha livre novamente.');
            return;
        }
        renderTable();
    } catch (error) {
        // Sem confirmação, a reserva local expira e os controles são bloqueados.
    }
}

let reservationRenewing = false;
async function reservationTick() {
    if (reservationRenewing || reservationState.busy) return;
    reservationRenewing = true;
    try {
        if (reservationState.key && reservationState.expires <= Date.now()) {
            loseReservation('Reserva expirada por falta de conexão. Selecione novamente.');
        } else if (reservationState.key && reservationState.expires - Date.now() < 65000) {
            const row = ROWS.find(r => r.row_key === reservationState.key);
            const version = reservationState.version;
            try { if (row) await reserveRow(row, true); }
            catch (error) { if (version === reservationState.version) loseReservation(error.message); }
        }
        await refreshReservations();
    } finally {
        reservationRenewing = false;
        updateReservationControls();
    }
}

window.addEventListener('pagehide', () => {
    if (reservationState.key) {
        navigator.sendBeacon('/boletim-cidades/api/reservas/liberar', new Blob([
            JSON.stringify({row_key: reservationState.key, session_id: fiscalSession})
        ], {type: 'application/json'}));
        reservationState.key = null;
        reservationState.expires = 0;
    }
});
document.addEventListener('DOMContentLoaded', () => {
    updateReservationControls();
    refreshReservations();
    setInterval(reservationTick, 5000);
});
document.addEventListener('visibilitychange', () => { if (!document.hidden) reservationTick(); });
