/**
 * AI Smart Surveillance Dashboard Frontend Controller
 */

(() => {
    let refreshTimer = null;
    let currentRefreshSeconds = 5;
    let monitoringEnabled = true;

    function escapeHtml(value) {
        const div = document.createElement("div");
        div.textContent = value ?? "";
        return div.innerHTML;
    }

    function showToast(message) {
        const toastEl = document.getElementById("appToast");
        const bodyEl = document.getElementById("appToastBody");
        if (!toastEl || !bodyEl) return;
        bodyEl.textContent = message;
        bootstrap.Toast.getOrCreateInstance(toastEl, { delay: 3000 }).show();
    }

    function applyStatusPill(el, status) {
        if (!el) return;
        el.classList.remove("status-online", "status-offline", "status-unconfigured");
        if (status === "ONLINE") {
            el.classList.add("status-online");
            el.innerHTML = '<span class="status-dot"></span><span>ONLINE</span>';
        } else if (status === "OFFLINE") {
            el.classList.add("status-offline");
            el.innerHTML = '<span class="status-dot"></span><span>OFFLINE</span>';
        } else {
            el.classList.add("status-unconfigured");
            el.innerHTML = '<span class="status-dot"></span><span>NOT CONFIGURED</span>';
        }
    }

    function updateLastSync() {
        const el = document.getElementById("sidebarLastSync");
        if (el) {
            const now = new Date();
            el.textContent = `Last sync: ${now.toLocaleTimeString()}`;
        }
    }

    function getAdminKey() {
        return document.getElementById("adminKeyInput")?.value.trim() || "";
    }

    async function fetchJson(url, options = {}) {
        const adminKey = getAdminKey();
        const headers = {
            "Content-Type": "application/json",
            ...(adminKey ? { "X-Admin-Key": adminKey } : {}),
            ...(options.headers || {}),
        };
        const res = await fetch(url, {
            ...options,
            headers,
        });
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.message || data.error || `Request failed (${res.status})`);
        }
        return data;
    }

    // ------------------------------------------------------------------
    // Sidebar Mobile Toggle
    // ------------------------------------------------------------------
    function initSidebar() {
        const sidebar = document.getElementById("sidebar");
        const backdrop = document.getElementById("sidebarBackdrop");
        const toggle = document.getElementById("sidebarToggle");
        if (!sidebar || !backdrop || !toggle) return;

        const close = () => {
            sidebar.classList.remove("show");
            backdrop.classList.remove("show");
        };

        toggle.addEventListener("click", () => {
            sidebar.classList.toggle("show");
            backdrop.classList.toggle("show");
        });
        backdrop.addEventListener("click", close);
    }

    // ------------------------------------------------------------------
    // Global Status & Auto-Refresh
    // ------------------------------------------------------------------
    async function refreshGlobalStatus() {
        try {
            const data = await fetchJson("/api/cameras");
            const summary = data.summary || {};
            applyStatusPill(
                document.getElementById("globalCameraStatus"),
                summary.primary_status || "NOT_CONFIGURED"
            );
            updateLastSync();
        } catch (err) {
            console.error("Status check error:", err);
        }
    }

    function configureAutoRefresh(settings) {
        if (settings) {
            const parsed = parseInt(settings.refresh_interval, 10);
            if (!Number.isNaN(parsed) && parsed >= 1) {
                currentRefreshSeconds = parsed;
            }
            monitoringEnabled = settings.monitoring_enabled !== "false";
        }
        if (refreshTimer) {
            clearInterval(refreshTimer);
            refreshTimer = null;
        }
        if (monitoringEnabled) {
            refreshTimer = setInterval(() => {
                loadActivePageData(false);
            }, currentRefreshSeconds * 1000);
        }
    }

    // ------------------------------------------------------------------
    // Page 1: Overview
    // ------------------------------------------------------------------
    async function loadOverview() {
        if (!document.getElementById("kpiTotalCameras")) return;
        const data = await fetchJson("/api/overview");
        const cam = data.cameras || {};
        const det = data.detections || {};
        const alr = data.alerts || {};

        document.getElementById("kpiTotalCameras").textContent = cam.total_cameras ?? 0;
        document.getElementById("kpiOnlineCameras").textContent = cam.online_cameras ?? 0;
        document.getElementById("kpiOfflineCameras").textContent = cam.offline_cameras ?? 0;
        document.getElementById("kpiTotalDetections").textContent = det.total ?? 0;
        document.getElementById("kpiSecurityAlerts").textContent = alr.unacknowledged ?? 0;

        applyStatusPill(document.getElementById("globalCameraStatus"), cam.primary_status);
        applyStatusPill(document.getElementById("overviewCameraBadge"), cam.primary_status);

        const primary = cam.primary_camera;
        const nameEl = document.getElementById("overviewCameraName");
        const noteEl = document.getElementById("overviewCameraNote");
        const iconEl = document.getElementById("overviewBannerIcon");
        const ipEl = document.getElementById("overviewCameraIp");
        const gwStatusEl = document.getElementById("overviewGatewayStatus");
        const liveAvailEl = document.getElementById("overviewLiveAvailability");
        const aiStatusEl = document.getElementById("overviewAiStatus");

        if (gwStatusEl && data.gateway) {
            const gws = data.gateway.gateway_status || "NOT_PAIRED";
            gwStatusEl.textContent = gws;
            gwStatusEl.className =
                gws === "ONLINE" ? "font-mono text-success" : gws === "OFFLINE" ? "font-mono text-danger" : "font-mono text-secondary";
        }

        if (aiStatusEl && data.ai_status) {
            aiStatusEl.textContent = data.ai_status.status_label || "AI Detection Not Configured";
            aiStatusEl.className = data.ai_status.model_loaded ? "font-mono text-success" : "font-mono text-warning";
        }

        if (primary) {
            nameEl.textContent = `${primary.name} (${primary.camera_id})`;
            if (ipEl) ipEl.textContent = primary.ip_address || "Not set";

            if (primary.status === "ONLINE") {
                noteEl.textContent = `Connected via Wi-Fi at ${primary.stream_url || primary.ip_address}`;
                iconEl.className = "kpi-icon kpi-icon-green";
                iconEl.innerHTML = '<i class="bi bi-check-circle"></i>';
                if (liveAvailEl) {
                    liveAvailEl.textContent = "Available";
                    liveAvailEl.className = "font-mono text-success";
                }
            } else if (primary.status === "OFFLINE") {
                noteEl.textContent = "Camera configured but currently DISCONNECTED or unreachable.";
                iconEl.className = "kpi-icon kpi-icon-red";
                iconEl.innerHTML = '<i class="bi bi-wifi-off"></i>';
                if (liveAvailEl) {
                    liveAvailEl.textContent = primary.stream_url ? "Configured (Offline)" : "Unavailable";
                    liveAvailEl.className = "font-mono text-danger";
                }
            } else {
                noteEl.textContent = "Camera status: NOT CONFIGURED. Configure Wi-Fi stream URL in System Settings when hardware is ready.";
                iconEl.className = "kpi-icon kpi-icon-amber";
                iconEl.innerHTML = '<i class="bi bi-exclamation-circle"></i>';
                if (liveAvailEl) {
                    liveAvailEl.textContent = "Not Configured";
                    liveAvailEl.className = "font-mono text-warning";
                }
            }
        }

        const daily = det.daily || [];
        window.SurveillanceCharts.renderLineChart(
            "overviewDetectionChart",
            "overviewChartEmpty",
            daily.map((d) => d.day),
            daily.map((d) => d.count),
            "Detections"
        );

        const recentContainer = document.getElementById("recentActivityContainer");
        const activity = data.recent_activity || [];
        if (activity.length === 0) {
            recentContainer.innerHTML = `
                <div class="empty-state">
                    <i class="bi bi-clock-history"></i>
                    <div class="fw-medium">No recent activity</div>
                    <div class="small text-muted">Events from your camera and AI pipeline will be listed here.</div>
                </div>`;
        } else {
            recentContainer.innerHTML = `
                <div class="vstack gap-2">
                    ${activity
                        .map(
                            (ev) => `
                        <div class="d-flex justify-content-between align-items-start p-2 rounded border border-secondary-subtle bg-dark bg-opacity-25">
                            <div>
                                <div class="small fw-semibold">${escapeHtml(ev.event_category)} &bull; ${escapeHtml(ev.camera_id)}</div>
                                <div class="small text-secondary">${escapeHtml(ev.details || ev.object_detected)}</div>
                            </div>
                            <span class="font-mono text-muted" style="font-size: 0.72rem;">${escapeHtml(ev.created_at)}</span>
                        </div>`
                        )
                        .join("")}
                </div>`;
        }

        configureAutoRefresh(data.settings);
        updateLastSync();
    }

    // ------------------------------------------------------------------
    // Page 2: Live Monitoring
    // ------------------------------------------------------------------
    let gatewayFrameTimer = null;

    function stopGatewayFramePolling() {
        if (gatewayFrameTimer) {
            clearInterval(gatewayFrameTimer);
            gatewayFrameTimer = null;
        }
    }

    async function loadLiveMonitoring(probe = false) {
        const viewport = document.getElementById("cameraViewport");
        if (!viewport) return;

        const [listData, ovData] = await Promise.all([
            fetchJson("/api/cameras"),
            fetchJson("/api/overview").catch(() => ({ gateway: { paired_count: 0, gateway_status: "NOT_PAIRED" } })),
        ]);
        const cameras = listData.cameras || [];
        const primary = cameras[0];
        if (!primary) return;

        const gwSummary = ovData.gateway || {};
        const gwStatusEl = document.getElementById("infoGatewayStatus");
        const lastFrameEl = document.getElementById("infoLastFrameAt");
        if (gwStatusEl) gwStatusEl.textContent = gwSummary.gateway_status || "NOT_PAIRED";
        if (lastFrameEl) lastFrameEl.textContent = gwSummary.last_frame_at || "Never";

        let cam = primary;
        // Render camera details immediately; only run blocking probe when user clicks Refresh Stream
        if (probe && primary.is_configured && document.activeElement?.id === "liveRefreshBtn" && !gwSummary.paired_count) {
            const probed = await fetchJson(`/api/cameras/${encodeURIComponent(primary.camera_id)}/status?probe=1`);
            cam = probed.camera || primary;
        }

        document.getElementById("liveCameraTitle").textContent = cam.name;
        document.getElementById("hudCameraId").textContent = cam.camera_id;
        document.getElementById("infoCameraId").textContent = cam.camera_id;
        document.getElementById("infoCameraName").textContent = cam.name;
        document.getElementById("infoCameraStatus").textContent =
            cam.status === "ONLINE" ? "Connected" : cam.status === "OFFLINE" ? "Disconnected" : "Not Configured";
        document.getElementById("infoCameraIp").textContent = cam.ip_address || "Not set";
        const hpLink = document.getElementById("infoHomepageUrl");
        if (hpLink) {
            if (cam.homepage_url) {
                hpLink.textContent = cam.homepage_url;
                hpLink.href = cam.homepage_url;
                hpLink.classList.remove("text-muted");
            } else {
                hpLink.textContent = "Not set";
                hpLink.removeAttribute("href");
                hpLink.classList.add("text-muted");
            }
        }
        document.getElementById("infoStreamUrl").textContent = cam.stream_url || "Not set";
        document.getElementById("infoLastSeen").textContent = cam.last_seen || "Never";

        applyStatusPill(document.getElementById("liveStatusPill"), cam.status);
        applyStatusPill(document.getElementById("globalCameraStatus"), cam.status);

        const img = document.getElementById("liveStreamImg");
        const placeholder = document.getElementById("cameraPlaceholder");
        const hudState = document.getElementById("hudStreamState");
        const pTitle = document.getElementById("placeholderTitle");
        const pSub = document.getElementById("placeholderSubtitle");

        if (gwSummary.paired_count > 0) {
            const frameUrlBase = `/api/cameras/${encodeURIComponent(cam.camera_id)}/latest.jpg`;
            const refreshRelayFrame = () => {
                img.src = `${frameUrlBase}?t=${Date.now()}`;
            };

            img.onerror = () => {
                img.classList.add("d-none");
                placeholder.classList.remove("d-none");
                hudState.textContent = "ESP32-CAM: OFFLINE";
                pTitle.textContent = "Waiting for ESP32-CAM uploads...";
                pSub.textContent = "Power on your ESP32-CAM with Wi-Fi and direct cloud firmware configured to upload frames over HTTPS.";
                applyStatusPill(document.getElementById("liveStatusPill"), "OFFLINE");
                applyStatusPill(document.getElementById("globalCameraStatus"), "OFFLINE");
                const infoStatus = document.getElementById("infoCameraStatus");
                if (infoStatus) infoStatus.textContent = "Disconnected";
            };
            img.onload = () => {
                placeholder.classList.add("d-none");
                img.classList.remove("d-none");
                hudState.textContent = "CLOUD RELAY: LIVE";
                applyStatusPill(document.getElementById("liveStatusPill"), "ONLINE");
                applyStatusPill(document.getElementById("globalCameraStatus"), "ONLINE");
                const infoStatus = document.getElementById("infoCameraStatus");
                if (infoStatus) infoStatus.textContent = "Connected (Direct Cloud)";
                if (lastFrameEl) lastFrameEl.textContent = new Date().toISOString();
            };

            hudState.textContent = "CLOUD RELAY: CONNECTING";
            pTitle.textContent = "Waiting for ESP32-CAM uploads...";
            pSub.textContent = "Checking latest JPEG frame uploaded directly to the cloud.";
            refreshRelayFrame();
            stopGatewayFramePolling();
            gatewayFrameTimer = setInterval(refreshRelayFrame, 1000);
        } else if (!cam.is_configured) {
            img.classList.add("d-none");
            img.removeAttribute("src");
            placeholder.classList.remove("d-none");
            hudState.textContent = "STREAM: NOT CONFIGURED";
            pTitle.textContent = "Camera not configured. Connect your ESP32-CAM to begin monitoring.";
            pSub.textContent = "No Wi-Fi stream URL is currently set. Once your ESP32-CAM is configured on your network, add its stream URL in System Settings.";
        } else if (!cam.stream_url) {
            img.classList.add("d-none");
            img.removeAttribute("src");
            placeholder.classList.remove("d-none");
            hudState.textContent = "STREAM: URL MISSING";
            pTitle.textContent = "Stream URL not configured.";
            pSub.textContent = "Camera IP is saved, but no stream URL is set. Add the ESP32-CAM stream URL in System Settings.";
        } else {
            hudState.textContent = "STREAM: CONNECTING";
            pTitle.textContent = "Connecting to ESP32-CAM stream...";
            pSub.textContent = `Attempting to load ${cam.stream_url}`;
            img.onerror = () => {
                img.classList.add("d-none");
                placeholder.classList.remove("d-none");
                hudState.textContent = "STREAM: OFFLINE";
                pTitle.textContent = "ESP32-CAM stream is currently unreachable.";
                pSub.textContent = `Configured URL (${cam.stream_url}) did not respond. Verify the camera is powered and connected to Wi-Fi.`;
                applyStatusPill(document.getElementById("liveStatusPill"), "OFFLINE");
                applyStatusPill(document.getElementById("globalCameraStatus"), "OFFLINE");
                const infoStatus = document.getElementById("infoCameraStatus");
                if (infoStatus) infoStatus.textContent = "Disconnected";
            };
            img.onload = () => {
                placeholder.classList.add("d-none");
                img.classList.remove("d-none");
                hudState.textContent = "STREAM: LIVE";
                applyStatusPill(document.getElementById("liveStatusPill"), "ONLINE");
                applyStatusPill(document.getElementById("globalCameraStatus"), "ONLINE");
                const infoStatus = document.getElementById("infoCameraStatus");
                if (infoStatus) infoStatus.textContent = "Connected";
            };
            const proxyStreamUrl = `/api/cameras/${encodeURIComponent(cam.camera_id)}/stream`;
            if (probe || img.getAttribute("src") !== proxyStreamUrl) {
                img.src = proxyStreamUrl;
            }
        }
        updateLastSync();
    }

    function initLiveMonitoringControls() {
        const refreshBtn = document.getElementById("liveRefreshBtn");
        const fsBtn = document.getElementById("liveFullscreenBtn");
        const viewport = document.getElementById("cameraViewport");

        if (refreshBtn) {
            refreshBtn.addEventListener("click", () => loadLiveMonitoring(true));
        }
        if (fsBtn && viewport) {
            fsBtn.addEventListener("click", () => {
                if (!document.fullscreenElement) {
                    viewport.requestFullscreen?.();
                } else {
                    document.exitFullscreen?.();
                }
            });
        }
    }

    // ------------------------------------------------------------------
    // Page 3: AI Detections
    // ------------------------------------------------------------------
    async function loadDetections() {
        const tbody = document.getElementById("detectionsTableBody");
        if (!tbody) return;

        const cam = document.getElementById("filterDetectionCamera")?.value.trim() || "";
        const cls = document.getElementById("filterDetectionClass")?.value.trim() || "";
        const params = new URLSearchParams();
        if (cam) params.set("camera_id", cam);
        if (cls) params.set("object_class", cls);

        const data = await fetchJson(`/api/detections?${params.toString()}`);
        const items = data.detections || [];
        document.getElementById("detectionCountBadge").textContent = `${items.length} records`;

        if (data.ai_status) {
            const aiTitle = document.getElementById("aiStatusTitle");
            const aiMsg = document.getElementById("aiStatusMessage");
            const aiBadge = document.getElementById("aiStatusBadge");
            if (aiTitle) aiTitle.textContent = `${data.ai_status.status_label}.`;
            if (aiMsg) aiMsg.textContent = data.ai_status.message || "";
            if (aiBadge) {
                if (data.ai_status.model_loaded && data.ai_status.stream_connected) {
                    aiBadge.textContent = "ACTIVE";
                    aiBadge.className = "badge font-mono text-bg-success";
                } else if (data.ai_status.model_error) {
                    aiBadge.textContent = "ERROR";
                    aiBadge.className = "badge font-mono text-bg-danger";
                } else if (data.ai_status.configured) {
                    aiBadge.textContent = "INITIALIZING";
                    aiBadge.className = "badge font-mono text-bg-info";
                } else {
                    aiBadge.textContent = "NOT CONFIGURED";
                    aiBadge.className = "badge font-mono text-bg-warning";
                }
            }
        }

        if (items.length === 0) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="5">
                        <div class="empty-state">
                            <i class="bi bi-cpu"></i>
                            <div class="fw-medium">No AI Detections Recorded</div>
                            <div class="small text-muted">Detections will appear here once your ESP32-CAM or AI pipeline posts events to <span class="font-mono">/api/detections</span>.</div>
                        </div>
                    </td>
                </tr>`;
        } else {
            tbody.innerHTML = items
                .map((d) => {
                    const conf = d.confidence !== null && d.confidence !== undefined
                        ? `${(d.confidence * 100).toFixed(1)}%`
                        : "N/A";
                    return `
                        <tr>
                            <td class="fw-semibold">${escapeHtml(d.object_class)}</td>
                            <td class="font-mono text-info">${escapeHtml(conf)}</td>
                            <td class="font-mono small">${escapeHtml(d.detected_at)}</td>
                            <td class="font-mono">${escapeHtml(d.camera_id)}</td>
                            <td><span class="badge text-bg-primary">${escapeHtml(d.status)}</span></td>
                        </tr>`;
                })
                .join("");
        }
        await refreshGlobalStatus();
    }

    // ------------------------------------------------------------------
    // Page 4: Security Alerts
    // ------------------------------------------------------------------
    async function loadAlerts() {
        const tbody = document.getElementById("alertsTableBody");
        if (!tbody) return;

        const sev = document.getElementById("filterAlertSeverity")?.value || "";
        const ack = document.getElementById("filterAlertAck")?.value || "";
        const params = new URLSearchParams();
        if (sev) params.set("severity", sev);
        if (ack !== "") params.set("acknowledged", ack);

        const data = await fetchJson(`/api/alerts?${params.toString()}`);
        const items = data.alerts || [];
        document.getElementById("alertCountBadge").textContent = `${items.length} alerts`;

        if (items.length === 0) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="6">
                        <div class="empty-state">
                            <i class="bi bi-shield-check"></i>
                            <div class="fw-medium">No Security Alerts</div>
                            <div class="small text-muted">Security alerts will appear here when real events arrive at <span class="font-mono">/api/alerts</span>.</div>
                        </div>
                    </td>
                </tr>`;
        } else {
            tbody.innerHTML = items
                .map((a) => {
                    const sevClass =
                        a.severity === "CRITICAL"
                            ? "text-bg-danger"
                            : a.severity === "HIGH"
                            ? "text-bg-warning"
                            : "text-bg-secondary";
                    const ackBadge = a.acknowledged
                        ? '<span class="badge text-bg-success">Acknowledged</span>'
                        : '<span class="badge text-bg-danger">Unacknowledged</span>';
                    const actionBtn = a.acknowledged
                        ? '<span class="small text-muted">Done</span>'
                        : `<button class="btn btn-sm btn-outline-success ack-alert-btn" data-id="${a.id}">Acknowledge</button>`;
                    return `
                        <tr>
                            <td>
                                <div class="fw-semibold">${escapeHtml(a.alert_type)}</div>
                                <div class="small text-secondary">${escapeHtml(a.message)}</div>
                            </td>
                            <td><span class="badge ${sevClass}">${escapeHtml(a.severity)}</span></td>
                            <td class="font-mono small">${escapeHtml(a.created_at)}</td>
                            <td class="font-mono">${escapeHtml(a.camera_id)}</td>
                            <td>${ackBadge}</td>
                            <td class="text-end">${actionBtn}</td>
                        </tr>`;
                })
                .join("");

            tbody.querySelectorAll(".ack-alert-btn").forEach((btn) => {
                btn.addEventListener("click", async () => {
                    try {
                        await fetchJson(`/api/alerts/${btn.dataset.id}/acknowledge`, { method: "POST" });
                        showToast("Alert acknowledged.");
                        loadAlerts();
                    } catch (err) {
                        showToast(err.message);
                    }
                });
            });
        }
        await refreshGlobalStatus();
    }

    // ------------------------------------------------------------------
    // Page 5: Event History
    // ------------------------------------------------------------------
    async function loadHistory() {
        const tbody = document.getElementById("historyTableBody");
        if (!tbody) return;

        const search = document.getElementById("historySearchInput")?.value.trim() || "";
        const category = document.getElementById("historyCategorySelect")?.value || "ALL";
        const camera = document.getElementById("historyCameraInput")?.value.trim() || "";

        const params = new URLSearchParams();
        if (search) params.set("search", search);
        if (category) params.set("category", category);
        if (camera) params.set("camera_id", camera);

        const data = await fetchJson(`/api/history?${params.toString()}`);
        const items = data.history || [];
        document.getElementById("historyCountBadge").textContent = `${items.length} events`;

        if (items.length === 0) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="6">
                        <div class="empty-state">
                            <i class="bi bi-journal-text"></i>
                            <div class="fw-medium">No Event History Found</div>
                            <div class="small text-muted">Only actual database records are displayed here.</div>
                        </div>
                    </td>
                </tr>`;
        } else {
            tbody.innerHTML = items
                .map((h) => {
                    const evidence = h.evidence_image
                        ? `<a href="${escapeHtml(h.evidence_image)}" target="_blank" class="btn btn-sm btn-outline-info">View</a>`
                        : '<span class="text-muted small">None</span>';
                    return `
                        <tr>
                            <td class="font-mono small">${escapeHtml(h.created_at)}</td>
                            <td><span class="badge text-bg-secondary">${escapeHtml(h.event_category)}</span></td>
                            <td>${escapeHtml(h.object_detected || "--")}</td>
                            <td class="font-mono">${escapeHtml(h.camera_id)}</td>
                            <td class="small text-secondary">${escapeHtml(h.details)}</td>
                            <td>${evidence}</td>
                        </tr>`;
                })
                .join("");
        }
        await refreshGlobalStatus();
    }

    // ------------------------------------------------------------------
    // Page 6: Analytics
    // ------------------------------------------------------------------
    async function loadAnalytics() {
        if (!document.getElementById("analyticsDailyChart")) return;
        const data = await fetchJson("/api/analytics");

        const daily = data.daily_detections || [];
        const dist = data.object_distribution || [];
        const alerts = data.alert_trends || [];
        const camAct = data.camera_activity || [];

        window.SurveillanceCharts.renderLineChart(
            "analyticsDailyChart",
            "analyticsDailyEmpty",
            daily.map((d) => d.day),
            daily.map((d) => d.count),
            "Daily Detections",
            "#3b82f6"
        );
        window.SurveillanceCharts.renderDoughnutChart(
            "analyticsDistributionChart",
            "analyticsDistributionEmpty",
            dist.map((d) => d.object_class),
            dist.map((d) => d.count)
        );
        window.SurveillanceCharts.renderBarChart(
            "analyticsAlertsChart",
            "analyticsAlertsEmpty",
            alerts.map((d) => d.day),
            alerts.map((d) => d.count),
            "Security Alerts",
            "#ef4444"
        );
        window.SurveillanceCharts.renderBarChart(
            "analyticsCameraChart",
            "analyticsCameraEmpty",
            camAct.map((d) => d.camera_id),
            camAct.map((d) => d.count),
            "Detections",
            "#10b981",
            true
        );

        await refreshGlobalStatus();
    }

    // ------------------------------------------------------------------
    // Page 7: Settings
    // ------------------------------------------------------------------
    async function loadSettings() {
        const camForm = document.getElementById("cameraConfigForm");
        if (!camForm) return;

        const data = await fetchJson("/api/settings");
        const cam = (data.cameras && data.cameras[0]) || null;
        const cfg = data.settings || {};

        if (cam) {
            document.getElementById("cfgCameraId").value = cam.camera_id;
            document.getElementById("cfgCameraName").value = cam.name;
            document.getElementById("cfgCameraIp").value = cam.ip_address || "";
            const hpInput = document.getElementById("cfgHomepageUrl");
            if (hpInput) hpInput.value = cam.homepage_url || "";
            document.getElementById("cfgStreamUrl").value = cam.stream_url || "";

            applyStatusPill(document.getElementById("cfgConnectionStatusPill"), cam.status);
            const bannerText = document.getElementById("settingsBannerText");
            if (bannerText) {
                if (cam.status === "ONLINE") {
                    bannerText.innerHTML = `<strong>Hardware Connected:</strong> ${escapeHtml(cam.camera_id)} is reachable at <span class="font-mono">${escapeHtml(cam.ip_address)}</span>.`;
                } else if (cam.is_configured) {
                    bannerText.innerHTML = `<strong>Hardware Configured:</strong> ${escapeHtml(cam.camera_id)} (<span class="font-mono">${escapeHtml(cam.ip_address)}</span>) is currently offline or not yet tested.`;
                } else {
                    bannerText.innerHTML = `<strong>Hardware Integration:</strong> Camera is not configured yet.`;
                }
            }
        }

        if (cfg.refresh_interval) {
            document.getElementById("cfgRefreshInterval").value = cfg.refresh_interval;
        }
        if (cfg.detection_threshold) {
            document.getElementById("cfgDetectionThreshold").value = cfg.detection_threshold;
            document.getElementById("thresholdValueLabel").textContent = cfg.detection_threshold;
        }
        document.getElementById("cfgMonitoringEnabled").checked = cfg.monitoring_enabled !== "false";
        document.getElementById("cfgRestrictedAreaAlerts").checked = cfg.restricted_area_alerts === "true";
        document.getElementById("cfgAlertNotifications").checked = cfg.alert_notifications !== "false";

        if (getAdminKey()) {
            await loadGatewaysTable();
        }
        await refreshGlobalStatus();
    }

    async function loadGatewaysTable() {
        const tbody = document.getElementById("pairedGatewaysBody");
        if (!tbody) return;
        try {
            const data = await fetchJson("/api/gateways");
            const items = data.gateways || [];
            if (items.length === 0) {
                tbody.innerHTML = '<tr><td colspan="6" class="text-center text-secondary small py-3">No remote gateways paired yet.</td></tr>';
                return;
            }
            tbody.innerHTML = items
                .map((g) => {
                    const statusBadge =
                        g.revoked
                            ? '<span class="badge text-bg-secondary">REVOKED</span>'
                            : g.status === "ONLINE"
                            ? '<span class="badge text-bg-success">ONLINE</span>'
                            : '<span class="badge text-bg-danger">OFFLINE</span>';
                    const actionBtn = g.revoked
                        ? '<span class="small text-muted">Revoked</span>'
                        : `<button class="btn btn-sm btn-outline-danger revoke-gw-btn" data-id="${escapeHtml(g.device_id)}">Revoke</button>`;
                    return `
                        <tr>
                            <td class="font-mono">${escapeHtml(g.device_id)}</td>
                            <td>${escapeHtml(g.name)}</td>
                            <td>${statusBadge}</td>
                            <td class="small">${escapeHtml(g.ai_status || "AI Detection Not Configured")}</td>
                            <td class="font-mono small">${escapeHtml(g.last_frame_at || "Never")}</td>
                            <td class="text-end">${actionBtn}</td>
                        </tr>`;
                })
                .join("");

            tbody.querySelectorAll(".revoke-gw-btn").forEach((btn) => {
                btn.addEventListener("click", async () => {
                    try {
                        const res = await fetchJson(`/api/gateways/${encodeURIComponent(btn.dataset.id)}/revoke`, {
                            method: "POST",
                        });
                        showToast(res.message);
                        await loadGatewaysTable();
                    } catch (err) {
                        showToast(err.message);
                    }
                });
            });
        } catch (err) {
            console.error("Failed to load gateways:", err);
        }
    }

    function initSettingsForms() {
        const thresholdSlider = document.getElementById("cfgDetectionThreshold");
        const thresholdLabel = document.getElementById("thresholdValueLabel");
        if (thresholdSlider && thresholdLabel) {
            thresholdSlider.addEventListener("input", () => {
                thresholdLabel.textContent = parseFloat(thresholdSlider.value).toFixed(2);
            });
        }

        const camForm = document.getElementById("cameraConfigForm");
        if (camForm) {
            camForm.addEventListener("submit", async (e) => {
                e.preventDefault();
                try {
                    const res = await fetchJson("/api/cameras/config", {
                        method: "POST",
                        body: JSON.stringify({
                            camera_id: document.getElementById("cfgCameraId").value,
                            name: document.getElementById("cfgCameraName").value,
                            ip_address: document.getElementById("cfgCameraIp").value,
                            homepage_url: document.getElementById("cfgHomepageUrl")?.value || "",
                            stream_url: document.getElementById("cfgStreamUrl").value,
                        }),
                    });
                    showToast(res.message);
                    if (res.camera) {
                        applyStatusPill(document.getElementById("cfgConnectionStatusPill"), res.camera.status);
                    }
                    await refreshGlobalStatus();
                } catch (err) {
                    showToast(err.message);
                }
            });
        }

        const testBtn = document.getElementById("testCameraConnectionBtn");
        if (testBtn) {
            testBtn.addEventListener("click", async () => {
                const resultBox = document.getElementById("cameraTestResultBox");
                testBtn.disabled = true;
                testBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Testing...';
                if (resultBox) {
                    resultBox.classList.remove("d-none");
                    resultBox.innerHTML = '<span class="text-secondary">Probing ESP32-CAM homepage and MJPEG stream endpoints...</span>';
                }

                try {
                    const res = await fetchJson("/api/cameras/test", {
                        method: "POST",
                        body: JSON.stringify({
                            camera_id: document.getElementById("cfgCameraId").value,
                            homepage_url: document.getElementById("cfgHomepageUrl")?.value || "",
                            stream_url: document.getElementById("cfgStreamUrl").value,
                        }),
                    });

                    const badgeCls = res.connected ? "text-success" : "text-danger";
                    if (resultBox) {
                        resultBox.innerHTML = `
                            <div class="fw-semibold ${badgeCls} mb-1">Result: ${escapeHtml(res.overall_status)}</div>
                            <div class="text-secondary">Homepage: <span class="font-mono">${escapeHtml(res.homepage?.status)}</span> (${escapeHtml(res.homepage?.detail)})</div>
                            <div class="text-secondary">MJPEG Stream: <span class="font-mono">${escapeHtml(res.stream?.status)}</span> (${escapeHtml(res.stream?.detail)})</div>`;
                    }

                    if (res.camera) {
                        applyStatusPill(document.getElementById("cfgConnectionStatusPill"), res.camera.status);
                    }
                    await refreshGlobalStatus();
                    showToast(`Connection test: ${res.overall_status}`);
                } catch (err) {
                    if (resultBox) {
                        resultBox.innerHTML = `<div class="text-danger">Test error: ${escapeHtml(err.message)}</div>`;
                    }
                    showToast(err.message);
                } finally {
                    testBtn.disabled = false;
                    testBtn.innerHTML = '<i class="bi bi-plug me-1"></i>Test Connection';
                }
            });
        }

        document.getElementById("unlockAdminBtn")?.addEventListener("click", async () => {
            if (!getAdminKey()) {
                showToast("Enter your SURVEILLANCE_ADMIN_KEY first.");
                return;
            }
            await loadGatewaysTable();
            showToast("Paired devices loaded.");
        });

        const regGwBtn = document.getElementById("registerGatewayBtn");
        if (regGwBtn) {
            regGwBtn.addEventListener("click", async () => {
                const name = document.getElementById("gwNameInput")?.value.trim() || "ESP32-CAM Direct";
                const cameraId = document.getElementById("gwCameraIdInput")?.value.trim() || "ESP32-CAM-01";
                const box = document.getElementById("gwTokenResultBox");
                try {
                    const res = await fetchJson("/api/gateways/register", {
                        method: "POST",
                        body: JSON.stringify({ name, camera_id: cameraId }),
                    });
                    const gw = res.gateway || {};
                    if (box) {
                        box.classList.remove("d-none");
                        box.innerHTML = `
                            <div class="fw-semibold text-info mb-1">Device Paired: ${escapeHtml(gw.device_id)}</div>
                            <div class="mb-2">Set <code>CLOUD_UPLOAD_URL</code> and <code>DEVICE_TOKEN</code> in <code>firmware/esp32_cam_cloud_uploader/secrets.h</code> (shown once, never stored in browser):</div>
                            <pre class="p-2 rounded bg-dark text-light font-mono mb-0" style="white-space: pre-wrap;">#define CAMERA_ID "${escapeHtml(gw.camera_id)}"
#define CLOUD_UPLOAD_URL "${escapeHtml(window.location.origin)}/api/esp32/frame"
#define DEVICE_TOKEN "${escapeHtml(gw.token)}"</pre>`;
                    }
                    showToast("Device pairing token generated.");
                    await loadGatewaysTable();
                } catch (err) {
                    showToast(err.message);
                }
            });
        }

        const monForm = document.getElementById("monitoringSettingsForm");
        if (monForm) {
            monForm.addEventListener("submit", async (e) => {
                e.preventDefault();
                try {
                    const res = await fetchJson("/api/settings", {
                        method: "POST",
                        body: JSON.stringify({
                            refresh_interval: parseInt(document.getElementById("cfgRefreshInterval").value, 10),
                            detection_threshold: parseFloat(document.getElementById("cfgDetectionThreshold").value),
                            monitoring_enabled: document.getElementById("cfgMonitoringEnabled").checked,
                            restricted_area_alerts: document.getElementById("cfgRestrictedAreaAlerts").checked,
                            alert_notifications: document.getElementById("cfgAlertNotifications").checked,
                        }),
                    });
                    showToast(res.message);
                    configureAutoRefresh(res.settings);
                } catch (err) {
                    showToast(err.message);
                }
            });
        }
    }

    function initFilterButtons() {
        document.getElementById("applyDetectionFilterBtn")?.addEventListener("click", loadDetections);
        document.getElementById("clearDetectionFilterBtn")?.addEventListener("click", () => {
            document.getElementById("filterDetectionCamera").value = "";
            document.getElementById("filterDetectionClass").value = "";
            loadDetections();
        });

        document.getElementById("applyAlertFilterBtn")?.addEventListener("click", loadAlerts);
        document.getElementById("clearAlertFilterBtn")?.addEventListener("click", () => {
            document.getElementById("filterAlertSeverity").value = "";
            document.getElementById("filterAlertAck").value = "";
            loadAlerts();
        });

        document.getElementById("applyHistoryFilterBtn")?.addEventListener("click", loadHistory);
        document.getElementById("historySearchInput")?.addEventListener("keydown", (e) => {
            if (e.key === "Enter") loadHistory();
        });
    }

    async function loadActivePageData(isInitial = false) {
        try {
            if (document.getElementById("kpiTotalCameras")) {
                await loadOverview();
            } else if (document.getElementById("cameraViewport")) {
                await loadLiveMonitoring(isInitial);
            } else if (document.getElementById("detectionsTableBody")) {
                await loadDetections();
            } else if (document.getElementById("alertsTableBody")) {
                await loadAlerts();
            } else if (document.getElementById("historyTableBody")) {
                await loadHistory();
            } else if (document.getElementById("analyticsDailyChart")) {
                await loadAnalytics();
            } else if (document.getElementById("cameraConfigForm")) {
                if (isInitial) await loadSettings();
                else await refreshGlobalStatus();
            }
        } catch (err) {
            console.error("Dashboard load error:", err);
        }
    }

    document.addEventListener("DOMContentLoaded", () => {
        initSidebar();
        initLiveMonitoringControls();
        initFilterButtons();
        initSettingsForms();

        document.getElementById("globalRefreshBtn")?.addEventListener("click", () => {
            loadActivePageData(true);
            showToast("Dashboard refreshed.");
        });

        loadActivePageData(true);
    });
})();
