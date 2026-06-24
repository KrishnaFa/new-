/* ============================================================
   R1 DATE PREDICTOR — DASHBOARD APPLICATION LOGIC
   Loads predictions, renders charts, table, and filters
   ============================================================ */

// ---- State ----
let allData = [];
let filteredData = [];
let analysisData = {};
let currentPage = 1;
const pageSize = 30;
let sortColumn = -1;
let sortDirection = 1; // 1 = asc, -1 = desc

// ---- Chart instances ----
let chartDates = null;
let chartConfidence = null;
let chartSkills = null;
let chartLocations = null;

// ---- Color Palette ----
const COLORS = {
    indigo: 'rgba(99, 102, 241, 1)',
    indigoLight: 'rgba(99, 102, 241, 0.2)',
    purple: 'rgba(168, 85, 247, 1)',
    purpleLight: 'rgba(168, 85, 247, 0.2)',
    cyan: 'rgba(34, 211, 238, 1)',
    cyanLight: 'rgba(34, 211, 238, 0.2)',
    emerald: 'rgba(52, 211, 153, 1)',
    emeraldLight: 'rgba(52, 211, 153, 0.2)',
    amber: 'rgba(251, 191, 36, 1)',
    amberLight: 'rgba(251, 191, 36, 0.2)',
    rose: 'rgba(244, 63, 94, 1)',
    roseLight: 'rgba(244, 63, 94, 0.2)',
    blue: 'rgba(59, 130, 246, 1)',
    blueLight: 'rgba(59, 130, 246, 0.2)',
};

const CHART_COLORS = [
    COLORS.indigo, COLORS.cyan, COLORS.emerald, COLORS.purple,
    COLORS.amber, COLORS.rose, COLORS.blue,
    'rgba(139, 92, 246, 1)', 'rgba(14, 165, 233, 1)', 'rgba(245, 158, 11, 1)',
    'rgba(236, 72, 153, 1)', 'rgba(16, 185, 129, 1)', 'rgba(99, 102, 241, 0.7)',
    'rgba(34, 211, 238, 0.7)', 'rgba(168, 85, 247, 0.7)'
];

const CHART_COLORS_LIGHT = [
    COLORS.indigoLight, COLORS.cyanLight, COLORS.emeraldLight, COLORS.purpleLight,
    COLORS.amberLight, COLORS.roseLight, COLORS.blueLight,
    'rgba(139, 92, 246, 0.2)', 'rgba(14, 165, 233, 0.2)', 'rgba(245, 158, 11, 0.2)',
    'rgba(236, 72, 153, 0.2)', 'rgba(16, 185, 129, 0.2)', 'rgba(99, 102, 241, 0.15)',
    'rgba(34, 211, 238, 0.15)', 'rgba(168, 85, 247, 0.15)'
];

// ---- Chart.js Global Config ----
Chart.defaults.color = '#8b8ba7';
Chart.defaults.font.family = "'Inter', sans-serif";
Chart.defaults.font.size = 11;
Chart.defaults.plugins.legend.display = false;

// ============================================================
// DATA LOADING
// ============================================================

async function loadData() {
    try {
        // Load analysis summary
        const analysisRes = await fetch('analysis_data.json');
        analysisData = await analysisRes.json();

        // Load full predictions
        const fullRes = await fetch('full_predictions.json');
        allData = await fullRes.json();

        // Update UI
        updateKPIs();
        populateFilters();
        applyFilters();
        renderCharts();

        console.log(`✓ Loaded ${allData.length} candidates`);
    } catch (err) {
        console.error('Error loading data:', err);
        // Show error state
        document.getElementById('val-total').textContent = 'Error';
    }
}

// ============================================================
// KPI UPDATES
// ============================================================

function updateKPIs() {
    const total = analysisData.total_candidates || 0;
    const actual = analysisData.candidates_with_r1 || 0;
    const predicted = analysisData.candidates_predicted || 0;
    const avgConf = analysisData.avg_confidence || 0;

    // Animate numbers
    animateValue('val-total', 0, total, 1200);
    animateValue('val-actual', 0, actual, 1200);
    animateValue('val-predicted', 0, predicted, 1200);

    const confEl = document.getElementById('val-confidence');
    animateFloat(confEl, 0, avgConf * 100, 1200, '%');

    // Update bars
    setTimeout(() => {
        const barActual = document.getElementById('bar-actual');
        const barPredicted = document.getElementById('bar-predicted');
        const barConfidence = document.getElementById('bar-confidence');

        if (barActual) barActual.style.width = `${(actual / total) * 100}%`;
        if (barPredicted) barPredicted.style.width = `${(predicted / total) * 100}%`;
        if (barConfidence) barConfidence.style.width = `${avgConf * 100}%`;
    }, 300);
}

function animateValue(elementId, start, end, duration) {
    const el = document.getElementById(elementId);
    if (!el) return;
    const range = end - start;
    const startTime = performance.now();

    function update(currentTime) {
        const elapsed = currentTime - startTime;
        const progress = Math.min(elapsed / duration, 1);
        const eased = 1 - Math.pow(1 - progress, 3); // ease out cubic
        const current = Math.round(start + range * eased);
        el.textContent = current.toLocaleString();
        if (progress < 1) requestAnimationFrame(update);
    }
    requestAnimationFrame(update);
}

function animateFloat(el, start, end, duration, suffix = '') {
    if (!el) return;
    const range = end - start;
    const startTime = performance.now();

    function update(currentTime) {
        const elapsed = currentTime - startTime;
        const progress = Math.min(elapsed / duration, 1);
        const eased = 1 - Math.pow(1 - progress, 3);
        const current = (start + range * eased).toFixed(1);
        el.textContent = current + suffix;
        if (progress < 1) requestAnimationFrame(update);
    }
    requestAnimationFrame(update);
}

// ============================================================
// CHARTS
// ============================================================

function renderCharts() {
    renderDateChart();
    renderConfidenceChart();
    renderSkillsChart();
    renderLocationsChart();
}

function renderDateChart() {
    const ctx = document.getElementById('canvas-dates');
    if (!ctx) return;
    if (chartDates) chartDates.destroy();

    const dist = analysisData.date_distribution || {};
    const labels = Object.keys(dist).sort();
    const values = labels.map(k => dist[k]);

    chartDates = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels.map(d => {
                const dt = new Date(d);
                return dt.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
            }),
            datasets: [{
                data: values,
                backgroundColor: values.map((_, i) => {
                    const t = i / Math.max(values.length - 1, 1);
                    return `rgba(${Math.round(99 + t * 69)}, ${Math.round(102 + t * 109)}, ${Math.round(241 - t * 3)}, 0.7)`;
                }),
                borderColor: values.map((_, i) => {
                    const t = i / Math.max(values.length - 1, 1);
                    return `rgba(${Math.round(99 + t * 69)}, ${Math.round(102 + t * 109)}, ${Math.round(241 - t * 3)}, 1)`;
                }),
                borderWidth: 1,
                borderRadius: 4,
                borderSkipped: false,
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: {
                    grid: { color: 'rgba(255,255,255,0.03)' },
                    ticks: { maxRotation: 45, font: { size: 9 } }
                },
                y: {
                    beginAtZero: true,
                    grid: { color: 'rgba(255,255,255,0.03)' },
                    ticks: { precision: 0 }
                }
            },
            plugins: {
                tooltip: {
                    backgroundColor: 'rgba(15, 15, 42, 0.95)',
                    borderColor: 'rgba(99, 102, 241, 0.3)',
                    borderWidth: 1,
                    titleFont: { weight: 600 },
                    padding: 12,
                    cornerRadius: 8,
                }
            }
        }
    });
}

function renderConfidenceChart() {
    const ctx = document.getElementById('canvas-confidence');
    if (!ctx) return;
    if (chartConfidence) chartConfidence.destroy();

    const dist = analysisData.confidence_distribution || {};
    const labels = ['Very Low (0-0.2)', 'Low (0.2-0.4)', 'Medium (0.4-0.6)', 'High (0.6-0.8)', 'Very High (0.8-1.0)'];
    const values = labels.map(l => dist[l] || 0);
    const colors = [COLORS.rose, COLORS.amber, COLORS.blue, COLORS.cyan, COLORS.emerald];
    const bgColors = [COLORS.roseLight, COLORS.amberLight, COLORS.blueLight, COLORS.cyanLight, COLORS.emeraldLight];

    chartConfidence = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: labels,
            datasets: [{
                data: values,
                backgroundColor: colors.map(c => c.replace(', 1)', ', 0.75)')),
                borderColor: colors,
                borderWidth: 2,
                hoverOffset: 8,
                spacing: 3,
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: '60%',
            plugins: {
                legend: {
                    display: true,
                    position: 'right',
                    labels: {
                        padding: 12,
                        usePointStyle: true,
                        pointStyleWidth: 8,
                        font: { size: 10 }
                    }
                },
                tooltip: {
                    backgroundColor: 'rgba(15, 15, 42, 0.95)',
                    borderColor: 'rgba(99, 102, 241, 0.3)',
                    borderWidth: 1,
                    padding: 12,
                    cornerRadius: 8,
                }
            }
        }
    });
}

function renderSkillsChart() {
    const ctx = document.getElementById('canvas-skills');
    if (!ctx) return;
    if (chartSkills) chartSkills.destroy();

    const dist = analysisData.skills_distribution || {};
    const entries = Object.entries(dist).sort((a, b) => b[1] - a[1]).slice(0, 10);
    const labels = entries.map(e => {
        const s = e[0];
        return s.length > 25 ? s.substring(0, 22) + '...' : s;
    });
    const values = entries.map(e => e[1]);

    chartSkills = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [{
                data: values,
                backgroundColor: CHART_COLORS.map(c => c.replace(', 1)', ', 0.6)')),
                borderColor: CHART_COLORS,
                borderWidth: 1,
                borderRadius: 4,
                borderSkipped: false,
            }]
        },
        options: {
            indexAxis: 'y',
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: {
                    beginAtZero: true,
                    grid: { color: 'rgba(255,255,255,0.03)' },
                    ticks: { precision: 0 }
                },
                y: {
                    grid: { display: false },
                    ticks: { font: { size: 10 } }
                }
            },
            plugins: {
                tooltip: {
                    backgroundColor: 'rgba(15, 15, 42, 0.95)',
                    borderColor: 'rgba(99, 102, 241, 0.3)',
                    borderWidth: 1,
                    padding: 12,
                    cornerRadius: 8,
                    callbacks: {
                        title: (items) => entries[items[0].dataIndex]?.[0] || ''
                    }
                }
            }
        }
    });
}

function renderLocationsChart() {
    const ctx = document.getElementById('canvas-locations');
    if (!ctx) return;
    if (chartLocations) chartLocations.destroy();

    const dist = analysisData.location_distribution || {};
    const entries = Object.entries(dist).sort((a, b) => b[1] - a[1]).slice(0, 10);
    const labels = entries.map(e => e[0]);
    const values = entries.map(e => e[1]);

    chartLocations = new Chart(ctx, {
        type: 'polarArea',
        data: {
            labels: labels,
            datasets: [{
                data: values,
                backgroundColor: CHART_COLORS.map(c => c.replace(', 1)', ', 0.5)')),
                borderColor: CHART_COLORS,
                borderWidth: 1,
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                r: {
                    beginAtZero: true,
                    grid: { color: 'rgba(255,255,255,0.05)' },
                    ticks: { display: false },
                    pointLabels: { font: { size: 10 } }
                }
            },
            plugins: {
                legend: {
                    display: true,
                    position: 'right',
                    labels: {
                        padding: 10,
                        usePointStyle: true,
                        pointStyleWidth: 8,
                        font: { size: 10 }
                    }
                },
                tooltip: {
                    backgroundColor: 'rgba(15, 15, 42, 0.95)',
                    borderColor: 'rgba(99, 102, 241, 0.3)',
                    borderWidth: 1,
                    padding: 12,
                    cornerRadius: 8,
                }
            }
        }
    });
}

// ============================================================
// FILTERS
// ============================================================

function populateFilters() {
    // Skills
    const skills = [...new Set(allData.map(d => d.Skills).filter(Boolean))].sort();
    const skillSelect = document.getElementById('filter-skill');
    skillSelect.innerHTML = '<option value="">All Skills</option>';
    skills.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s;
        opt.textContent = s.length > 40 ? s.substring(0, 37) + '...' : s;
        skillSelect.appendChild(opt);
    });

    // Locations
    const locations = [...new Set(allData.map(d => d['Current Location']).filter(Boolean))].sort();
    const locSelect = document.getElementById('filter-location');
    locSelect.innerHTML = '<option value="">All Locations</option>';
    locations.forEach(l => {
        const opt = document.createElement('option');
        opt.value = l;
        opt.textContent = l;
        locSelect.appendChild(opt);
    });

    // Final Status
    const statuses = [...new Set(allData.map(d => d['Final Status']).filter(Boolean))].sort();
    const statusSelect = document.getElementById('filter-final-status');
    statusSelect.innerHTML = '<option value="">All</option>';
    statuses.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s;
        opt.textContent = s;
        statusSelect.appendChild(opt);
    });
}

function applyFilters() {
    const nameFilter = document.getElementById('filter-name').value.toLowerCase();
    const skillFilter = document.getElementById('filter-skill').value;
    const locFilter = document.getElementById('filter-location').value;
    const confFilter = document.getElementById('filter-confidence').value;
    const statusFilter = document.getElementById('filter-status').value;
    const finalStatusFilter = document.getElementById('filter-final-status').value;

    filteredData = allData.filter(d => {
        // Name
        if (nameFilter && !(d.Name || '').toLowerCase().includes(nameFilter)) return false;

        // Skills
        if (skillFilter && d.Skills !== skillFilter) return false;

        // Location
        if (locFilter && d['Current Location'] !== locFilter) return false;

        // Confidence
        if (confFilter) {
            const conf = d.Prediction_Confidence || 0;
            if (confFilter === 'high' && conf < 0.6) return false;
            if (confFilter === 'medium' && (conf < 0.3 || conf >= 0.6)) return false;
            if (confFilter === 'low' && conf >= 0.3) return false;
        }

        // Status (actual vs predicted)
        if (statusFilter === 'actual' && !d.R1_Date_Clean) return false;
        if (statusFilter === 'predicted' && d.R1_Date_Clean) return false;

        // Final Status
        if (finalStatusFilter && d['Final Status'] !== finalStatusFilter) return false;

        return true;
    });

    currentPage = 1;
    renderTable();
}

function clearFilters() {
    document.getElementById('filter-name').value = '';
    document.getElementById('filter-skill').value = '';
    document.getElementById('filter-location').value = '';
    document.getElementById('filter-confidence').value = '';
    document.getElementById('filter-status').value = '';
    document.getElementById('filter-final-status').value = '';
    applyFilters();
}

// ============================================================
// TABLE RENDERING
// ============================================================

function renderTable() {
    const tbody = document.getElementById('table-body');
    const countEl = document.getElementById('table-count');
    const pageInfoEl = document.getElementById('page-info');

    if (!tbody) return;

    const totalPages = Math.ceil(filteredData.length / pageSize) || 1;
    currentPage = Math.max(1, Math.min(currentPage, totalPages));
    const start = (currentPage - 1) * pageSize;
    const end = Math.min(start + pageSize, filteredData.length);
    const pageData = filteredData.slice(start, end);

    countEl.textContent = `${filteredData.length.toLocaleString()} results`;
    pageInfoEl.textContent = `Page ${currentPage} of ${totalPages}`;

    // Disable/enable pagination buttons
    document.getElementById('btn-prev').disabled = currentPage <= 1;
    document.getElementById('btn-next').disabled = currentPage >= totalPages;

    tbody.innerHTML = '';

    pageData.forEach(d => {
        const tr = document.createElement('tr');
        const conf = d.Prediction_Confidence || 0;
        const confClass = conf >= 0.6 ? 'high' : conf >= 0.3 ? 'medium' : 'low';
        const isActual = !!d.R1_Date_Clean;

        const r1Display = d.R1_Date_Clean || '';
        const predictedDisplay = d.Predicted_R1_Date || '';

        let statusBadge;
        if (isActual) {
            statusBadge = '<span class="badge badge-actual">Actual</span>';
        } else if (d.Predicted_R1_Date) {
            statusBadge = '<span class="badge badge-predicted">Predicted</span>';
        } else {
            statusBadge = '<span class="badge badge-none">None</span>';
        }

        tr.innerHTML = `
            <td>${d['S.No'] || ''}</td>
            <td title="${escapeHtml(d.Name || '')}">${escapeHtml(d.Name || '')}</td>
            <td title="${escapeHtml(d.Skills || '')}">${escapeHtml(d.Skills || '')}</td>
            <td title="${escapeHtml(d['Current Designation'] || '')}">${escapeHtml(d['Current Designation'] || '')}</td>
            <td>${escapeHtml(d['Current Location'] || '')}</td>
            <td>${d['Total Exp'] || ''}</td>
            <td>${statusBadge} ${formatDate(r1Display)}</td>
            <td>${formatDate(predictedDisplay)}</td>
            <td>
                ${(!r1Display && !predictedDisplay) ? '—' : `
                <div class="confidence-bar">
                    <div class="confidence-track">
                        <div class="confidence-fill ${confClass}" style="width:${conf * 100}%"></div>
                    </div>
                    <span class="confidence-label" style="color:var(--accent-${confClass === 'high' ? 'emerald' : confClass === 'medium' ? 'amber' : 'rose'})">${(conf * 100).toFixed(0)}%</span>
                </div>
                `}
            </td>
            <td><span class="match-reason" title="${escapeHtml(d.Prediction_Factors || d.Match_Reason || '')}">${escapeHtml(d.Prediction_Factors || d.Match_Reason || '')}</span></td>
        `;

        tbody.appendChild(tr);
    });
}

function formatDate(dateStr) {
    if (!dateStr || dateStr === '—') return '—';
    try {
        const d = new Date(dateStr);
        if (isNaN(d.getTime())) return dateStr;
        return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
    } catch {
        return dateStr;
    }
}

function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// ============================================================
// SORTING
// ============================================================

function sortTable(colIndex) {
    if (sortColumn === colIndex) {
        sortDirection *= -1;
    } else {
        sortColumn = colIndex;
        sortDirection = 1;
    }

    const keys = ['S.No', 'Name', 'Skills', 'Current Designation', 'Current Location', 'Total Exp', 'R1_Date_Clean', 'Predicted_R1_Date', 'Prediction_Confidence'];

    if (colIndex < keys.length) {
        const key = keys[colIndex];
        filteredData.sort((a, b) => {
            let va = a[key] || '';
            let vb = b[key] || '';
            if (typeof va === 'number' && typeof vb === 'number') {
                return (va - vb) * sortDirection;
            }
            va = String(va).toLowerCase();
            vb = String(vb).toLowerCase();
            return va.localeCompare(vb) * sortDirection;
        });
    }

    currentPage = 1;
    renderTable();
}

// ============================================================
// PAGINATION
// ============================================================

function changePage(delta) {
    const totalPages = Math.ceil(filteredData.length / pageSize) || 1;
    currentPage = Math.max(1, Math.min(currentPage + delta, totalPages));
    renderTable();
}

// ============================================================
// EXPORT (Fixed - works in all browsers)
// ============================================================

function exportCSV() {
    if (!filteredData.length) {
        alert('No data to export. Please adjust your filters.');
        return;
    }

    const headers = [
        'S.No', 'Name', 'Skills', 'Current Designation', 'Current Location',
        'Preferred Location', 'Total Exp', 'Relevant Exp', 'C.CTC', 'E.CTC',
        'Notice Period', 'Gender', 'Education', 'Company', 'Final Status',
        'R1 Date (Actual)', 'Predicted R1 Date', 'Confidence (%)',
        'Predicted On Factor', 'Match Reason'
    ];

    const rows = filteredData.map(d => [
        d['S.No'] || '',
        d.Name || '',
        d.Skills || '',
        d['Current Designation'] || '',
        d['Current Location'] || '',
        d['Preferred Location'] || '',
        d['Total Exp'] || '',
        d['Relevant Exp'] || '',
        d['C.CTC'] || '',
        d['E.CTC'] || '',
        d['Notice Period'] || '',
        d.Gender || '',
        d.Education || '',
        d.Company || '',
        d['Final Status'] || '',
        d.R1_Date_Clean || '',
        d.Predicted_R1_Date || '',
        d.Prediction_Confidence ? (d.Prediction_Confidence * 100).toFixed(1) : '',
        d.Prediction_Factors || '',
        d.Match_Reason || ''
    ]);

    // Build CSV with BOM for proper Excel encoding
    const BOM = '\uFEFF';
    let csv = BOM + headers.map(h => `"${h}"`).join(',') + '\n';
    rows.forEach(row => {
        csv += row.map(v => `"${String(v).replace(/"/g, '""')}"`).join(',') + '\n';
    });

    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.setAttribute('href', url);
    link.setAttribute('download', `R1_Predictions_${new Date().toISOString().split('T')[0]}.csv`);
    link.style.display = 'none';
    document.body.appendChild(link);
    link.click();
    // Cleanup after a short delay
    setTimeout(() => {
        document.body.removeChild(link);
        URL.revokeObjectURL(url);
    }, 200);
}

// ============================================================
// INIT
// ============================================================

document.addEventListener('DOMContentLoaded', loadData);
