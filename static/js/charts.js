/**
 * Chart.js helper functions for Overview and Analytics pages.
 * Renders real SQLite-backed datasets and toggles empty-state overlays.
 */

window.SurveillanceCharts = (() => {
    const instances = {};

    const palette = [
        "#3b82f6",
        "#0ea5e9",
        "#10b981",
        "#f59e0b",
        "#ef4444",
        "#8b5cf6",
        "#ec4899",
    ];

    const baseGridColor = "rgba(148, 163, 184, 0.12)";
    const baseTickColor = "#94a3b8";

    function destroyIfExists(id) {
        if (instances[id]) {
            instances[id].destroy();
            delete instances[id];
        }
    }

    function toggleEmptyOverlay(overlayId, hasData) {
        const el = document.getElementById(overlayId);
        if (!el) return;
        el.classList.toggle("d-none", Boolean(hasData));
    }

    function renderLineChart(canvasId, overlayId, labels, values, label, color = "#3b82f6") {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;

        const hasData = Array.isArray(labels) && labels.length > 0;
        toggleEmptyOverlay(overlayId, hasData);
        destroyIfExists(canvasId);

        if (!hasData) return;

        instances[canvasId] = new Chart(canvas, {
            type: "line",
            data: {
                labels,
                datasets: [
                    {
                        label,
                        data: values,
                        borderColor: color,
                        backgroundColor: `${color}26`,
                        borderWidth: 2,
                        fill: true,
                        tension: 0.35,
                        pointRadius: 3,
                    },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { labels: { color: "#e2e8f0" } },
                },
                scales: {
                    x: { ticks: { color: baseTickColor }, grid: { color: baseGridColor } },
                    y: { beginAtZero: true, ticks: { color: baseTickColor, precision: 0 }, grid: { color: baseGridColor } },
                },
            },
        });
    }

    function renderBarChart(canvasId, overlayId, labels, values, label, color = "#3b82f6", horizontal = false) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;

        const hasData = Array.isArray(labels) && labels.length > 0;
        toggleEmptyOverlay(overlayId, hasData);
        destroyIfExists(canvasId);

        if (!hasData) return;

        instances[canvasId] = new Chart(canvas, {
            type: "bar",
            data: {
                labels,
                datasets: [
                    {
                        label,
                        data: values,
                        backgroundColor: `${color}b3`,
                        borderColor: color,
                        borderWidth: 1,
                        borderRadius: 6,
                    },
                ],
            },
            options: {
                indexAxis: horizontal ? "y" : "x",
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { labels: { color: "#e2e8f0" } },
                },
                scales: {
                    x: { beginAtZero: true, ticks: { color: baseTickColor, precision: 0 }, grid: { color: baseGridColor } },
                    y: { beginAtZero: true, ticks: { color: baseTickColor, precision: 0 }, grid: { color: baseGridColor } },
                },
            },
        });
    }

    function renderDoughnutChart(canvasId, overlayId, labels, values) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;

        const hasData = Array.isArray(labels) && labels.length > 0;
        toggleEmptyOverlay(overlayId, hasData);
        destroyIfExists(canvasId);

        if (!hasData) return;

        instances[canvasId] = new Chart(canvas, {
            type: "doughnut",
            data: {
                labels,
                datasets: [
                    {
                        data: values,
                        backgroundColor: labels.map((_, idx) => palette[idx % palette.length]),
                        borderColor: "#0b1324",
                        borderWidth: 2,
                    },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        position: "bottom",
                        labels: { color: "#e2e8f0", padding: 14 },
                    },
                },
            },
        });
    }

    return {
        renderLineChart,
        renderBarChart,
        renderDoughnutChart,
    };
})();
