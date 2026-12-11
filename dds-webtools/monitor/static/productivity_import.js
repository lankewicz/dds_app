document.addEventListener('DOMContentLoaded', () => {
    const importModal = document.getElementById('importModal');
    const openBtn = document.getElementById('openImportModalBtn');
    const closeBtn = document.getElementById('importModalClose');
    const cancelBtn = document.getElementById('importModalCancel');
    const fileInput = document.getElementById('importFileInput');
    const monthSelect = document.getElementById('importMonthSelect');
    const yearInput = document.getElementById('importYearInput');
    const executeBtn = document.getElementById('importExecuteBtn');
    const lastJobDiv = document.getElementById('importLastJob');
    const modalMeta = document.getElementById('importModalMeta');
    monthSelect.disabled = true;
    yearInput.readOnly = true;
    yearInput.setAttribute('aria-readonly', 'true');
    monthSelect.title = yearInput.title = 'Competência identificada no arquivo importado';

    // State
    let currentFile = null;
    let analysis = null, previewGeneration = 0, executing = false;
    const ignoredTeamKeys = new Set();
    const vehicleOptions = document.createElement('div');
    vehicleOptions.hidden = true;
    document.getElementById('importIssuesList').after(vehicleOptions);
    const reviewBtn = document.createElement('button');
    reviewBtn.type = 'button'; reviewBtn.className = 'btn-secondary';
    reviewBtn.textContent = 'Conferir equipes'; reviewBtn.disabled = true;
    executeBtn.before(reviewBtn);
    reviewBtn.addEventListener('click', () => {
        if (!analysis || !window.teamOrangeReview) return;
        if (!analysis.importContext) { showNotice('Analise o arquivo novamente para conferir a competência.', 'error'); return; }
        const keys = analysis.reviewTeams.map(item => item.teamKey);
        window.teamOrangeReview.openQueue(keys, analysis.detectedCompetencia.monthKey, () => runPreview(), null,
            { token: analysis.importContext, fileName: analysis.fileName, reviewTeams: analysis.reviewTeams,
                onIgnoreVehicle: key => {
                    ignoredTeamKeys.add(key);
                    renderVehicleOptions(analysis);
                } });
    });

    // Open/Close
    openBtn.addEventListener('click', () => {
        importModal.hidden = false;
        if (modalMeta) modalMeta.textContent = 'Aguardando arquivo...';
        loadLastJob();
    });

    [closeBtn, cancelBtn, document.getElementById('importModalBackdrop')].forEach(el => {
        el.addEventListener('click', () => importModal.hidden = true);
    });

    // File Selection -> Auto Preview
    fileInput.addEventListener('change', async (e) => {
        const file = e.target.files[0];
        ignoredTeamKeys.clear();
        vehicleOptions.replaceChildren();
        vehicleOptions.hidden = true;
        if (!file) {
            ++previewGeneration; currentFile = null; analysis = null;
            executeBtn.disabled = true; reviewBtn.disabled = true;
            monthSelect.value = ''; yearInput.value = '';
            document.getElementById('importDetectedSummary').textContent = 'Nenhum arquivo selecionado.';
            document.getElementById('importSummaryGrid').hidden = true;
            document.getElementById('importIssuesList').hidden = true;
            if (modalMeta) modalMeta.textContent = 'Aguardando arquivo...';
            return;
        }
        currentFile = file;
        await runPreview();
    });

    function importFormData() {
        const formData = new FormData();
        formData.append('file', currentFile);
        for (const key of ignoredTeamKeys) formData.append('ignoredTeamKeys', key);
        return formData;
    }

    function renderVehicleOptions(data) {
        vehicleOptions.replaceChildren();
        const options = [
            ...ignoredTeamKeys,
            ...data.reviewTeams.filter(team => !team.registered && !ignoredTeamKeys.has(team.teamKey)).map(team => team.teamKey)
        ];
        vehicleOptions.hidden = !options.length;
        for (const key of options) {
            const ignored = ignoredTeamKeys.has(key);
            const row = document.createElement('p');
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn-secondary';
            button.textContent = ignored ? 'Reincluir ' + key : 'Ignorar ' + key + ' neste boletim';
            if (ignored) row.append(key + ' será ignorado nesta importação. ');
            button.addEventListener('click', () => {
                if (executing) return;
                if (ignored) ignoredTeamKeys.delete(key);
                else ignoredTeamKeys.add(key);
                renderVehicleOptions(data);
                runPreview();
            });
            row.append(button);
            vehicleOptions.append(row);
        }
    }

    async function loadLastJob() {
        try {
            const res = await fetch('/api/producao/import/last');
            const data = await res.json();
            if (data.ok && data.job) {
                const job = data.job;
                const date = new Date(job.executedAt).toLocaleString();
                lastJobDiv.innerHTML = `
                    <strong>Última importação:</strong> ${job.fileName}<br>
                    Status: ${job.status} | Data: ${date}<br>
                    Documentos: ${job.documentsUpserted}
                `;
            } else {
                lastJobDiv.innerText = "Nenhuma importação recente encontrada.";
            }
        } catch (e) {
            console.error("Erro ao carregar último job", e);
        }
    }

    async function runPreview() {
        if (executing) return;
        const generation = ++previewGeneration;
        const formData = importFormData();

        showNotice('Analisando arquivo...', 'info');
        if (modalMeta) modalMeta.textContent = 'Analisando arquivo...';
        executeBtn.disabled = true;
        reviewBtn.disabled = true;
        analysis = null;
        monthSelect.value = ''; yearInput.value = '';
        document.getElementById('importDetectedSummary').textContent = 'Lendo a competência do arquivo…';
        document.getElementById('importSummaryGrid').hidden = true;
        document.getElementById('importIssuesList').hidden = true;

        try {
            const res = await fetch('/api/producao/import/preview', {
                method: 'POST',
                body: formData
            });
            const data = await res.json();
            if (generation !== previewGeneration) return;

            if (!res.ok) throw new Error(data.detail || 'Erro na análise');
            if ([...ignoredTeamKeys].some(key => !data.summary?.ignoredTeamKeys?.includes(key))) {
                throw new Error('O servidor não aplicou a exclusão. Publique a versão atual do backend ou use Reincluir para continuar.');
            }

            renderAnalysis(data);
            renderVehicleOptions(data);
            analysis = data;
            executeBtn.disabled = !data.canImport;
            reviewBtn.disabled = !data.reviewTeams?.length;
            if (modalMeta) {
                modalMeta.textContent = data.canImport ? 'Pronto para importar'
                    : data.summary.documentsToUpsert ? 'Confirme as equipes pendentes' : 'Inclua pelo menos um veículo';
            }
            hideNotice();
        } catch (e) {
            if (generation !== previewGeneration) return;
            showNotice(e.message, 'error');
            document.getElementById('importDetectedSummary').textContent = 'Análise do arquivo não concluída.';
            if (modalMeta) modalMeta.textContent = 'Erro na análise';
        }
    }

    function renderAnalysis(data) {
        const summaryDiv = document.getElementById('importDetectedSummary');
        const grid = document.getElementById('importSummaryGrid');
        const issuesDiv = document.getElementById('importIssuesList');

        // Detected competencia
        const det = data.detectedCompetencia;
        summaryDiv.innerHTML = `<strong>Detectado no arquivo:</strong> ${det.label}`;

        // Fill selects if empty
        monthSelect.value = data.detectedCompetencia.monthNumber;
        yearInput.value = data.detectedCompetencia.year;

        // Summary Grid
        grid.hidden = false;
        grid.innerHTML = `
            <div class="summary-item"><strong>${data.summary.rawDataRows}</strong><span>Linhas lidas</span></div>
            <div class="summary-item"><strong>${data.summary.documentsToUpsert}</strong><span>Equipes</span></div>
            <div class="summary-item"><strong>${data.summary.issuesCount}</strong><span>Avisos</span></div>
        `;

        // Issues
        if (data.warningsPreview && data.warningsPreview.length > 0) {
            issuesDiv.hidden = false;
            issuesDiv.replaceChildren();
            const title = document.createElement('strong'); title.textContent = 'Avisos:';
            const list = document.createElement('ul');
            data.warningsPreview.forEach(w => { const li = document.createElement('li'); li.textContent = w; list.append(li); });
            issuesDiv.append(title, list);
        } else {
            issuesDiv.hidden = true;
        }
    }

    executeBtn.addEventListener('click', async () => {
        if (executing || !analysis?.canImport) return;
        if (!confirm('Deseja confirmar a importação dos dados para o Firestore?')) return;

        const formData = importFormData();

        executeBtn.disabled = true;
        reviewBtn.disabled = true;
        executing = true;
        [fileInput, monthSelect, yearInput].forEach(el => { el.disabled = true; });
        showNotice('Importando dados...', 'info');
        if (modalMeta) modalMeta.textContent = 'Importando...';

        try {
            const res = await fetch('/api/producao/import/execute', {
                method: 'POST',
                body: formData
            });
            const data = await res.json();

            if (!res.ok) throw new Error(data.detail || 'Erro na importação');

            showNotice('Importação concluída com sucesso!', 'success');
            if (modalMeta) modalMeta.textContent = 'Concluído!';
            setTimeout(() => {
                importModal.hidden = true;
                window.location.reload(); // Refresh to show new data
            }, 2000);
        } catch (e) {
            showNotice(e.message, 'error');
            if (modalMeta) modalMeta.textContent = 'Erro na importação';
            executeBtn.disabled = false;
            reviewBtn.disabled = false;
            executing = false;
            fileInput.disabled = false;
            yearInput.disabled = false;
        }
    });

    function showNotice(msg, type) {
        const notice = document.getElementById('importNotice');
        notice.innerText = msg;
        notice.className = `form-notice notice-${type}`;
        notice.hidden = false;
    }

    function hideNotice() {
        document.getElementById('importNotice').hidden = true;
    }
});
