/**
 * app_keep_awake.js — System Keep-Awake Header Toggle Controller
 *
 * Allows developers to keep their machine awake while long builds, pipelines,
 * or queued deployments run, and automatically toggles off once all active
 * work completes so the system can sleep normally.
 */

(function () {
    const keepAwakeState = {
        enabled: false,
        active: false,
        autoOff: true,
        hasActiveWork: false,
        sawActiveWork: false,
        supported: true,
        method: '',
        note: '',
        lastAutoOffAt: null,
        pendingRequest: false,
    };

    function getElements() {
        return {
            btn: document.getElementById('keepAwakeBtn'),
            text: document.getElementById('keepAwakeText'),
            icon: document.getElementById('keepAwakeIcon'),
        };
    }

    function renderKeepAwakeUI() {
        const { btn, text, icon } = getElements();
        if (!btn || !text) return;

        const isOnlineOrDemo = state.isServerOnline || state.isDemoMode;
        btn.disabled = keepAwakeState.pendingRequest || (!isOnlineOrDemo && !keepAwakeState.enabled);

        if (!keepAwakeState.supported && isOnlineOrDemo) {
            btn.setAttribute('data-variant', 'secondary');
            btn.setAttribute('aria-pressed', 'false');
            btn.classList.remove('keep-awake-active');
            text.textContent = 'Keep Awake: N/A';
            btn.title = keepAwakeState.note || 'System sleep prevention is unavailable on this host.';
            if (icon) icon.style.color = '';
            return;
        }

        if (keepAwakeState.enabled) {
            btn.setAttribute('data-variant', 'warning');
            btn.setAttribute('aria-pressed', 'true');
            btn.classList.add('keep-awake-active');

            if (keepAwakeState.hasActiveWork) {
                text.textContent = 'Keep Awake: On';
                btn.title = `System awake (${keepAwakeState.method || 'active'}) while build runs — auto-toggles off when finished. Click to turn off.`;
            } else {
                text.textContent = 'Keep Awake: Armed';
                btn.title = `System awake (${keepAwakeState.method || 'active'}) — will auto-toggle off after your next build finishes. Click to turn off.`;
            }
            if (icon) icon.style.color = '#f59e0b';
        } else {
            btn.setAttribute('data-variant', 'secondary');
            btn.setAttribute('aria-pressed', 'false');
            btn.classList.remove('keep-awake-active');
            text.textContent = 'Keep Awake: Off';
            btn.title = isOnlineOrDemo
                ? 'Keep system awake during builds (auto-toggles off when finished)'
                : 'Connect to the local server to enable system Keep Awake';
            if (icon) icon.style.color = '';
        }
    }

    function applyKeepAwakeStatus(data) {
        if (!data || typeof data !== 'object') {
            if (!state.isDemoMode) {
                keepAwakeState.enabled = false;
                keepAwakeState.active = false;
                keepAwakeState.hasActiveWork = false;
                keepAwakeState.sawActiveWork = false;
                renderKeepAwakeUI();
            }
            return;
        }

        const wasEnabled = keepAwakeState.enabled;
        const prevAutoOffAt = keepAwakeState.lastAutoOffAt;

        keepAwakeState.enabled = Boolean(data.enabled);
        keepAwakeState.active = Boolean(data.active);
        keepAwakeState.autoOff = data.autoOff !== undefined ? Boolean(data.autoOff) : true;
        keepAwakeState.hasActiveWork = Boolean(data.hasActiveWork);
        keepAwakeState.sawActiveWork = Boolean(data.sawActiveWork);
        keepAwakeState.supported = data.supported !== undefined ? Boolean(data.supported) : true;
        keepAwakeState.method = data.method || '';
        keepAwakeState.note = data.note || '';
        keepAwakeState.lastAutoOffAt = data.lastAutoOffAt || null;

        renderKeepAwakeUI();

        if (
            wasEnabled &&
            !keepAwakeState.enabled &&
            data.lastReason === 'auto_off_builds_finished' &&
            data.lastAutoOffAt &&
            data.lastAutoOffAt !== prevAutoOffAt
        ) {
            if (typeof showToast === 'function') {
                showToast('☕ Builds finished — Keep Awake auto-toggled off so system can sleep', 'info');
            }
        }
    }

    async function refreshKeepAwakeStatus() {
        if (state.isDemoMode) {
            renderKeepAwakeUI();
            return;
        }
        try {
            const res = await fetch(api('/api/deployment/server/keep-awake'), {
                headers: { 'Cache-Control': 'no-cache' },
            });
            if (!res.ok) return;
            const data = await res.json();
            if (data && data.success !== false) {
                applyKeepAwakeStatus(data);
            }
        } catch (_) {}
    }

    async function toggleKeepAwake() {
        if (keepAwakeState.pendingRequest) return;

        if (state.isDemoMode) {
            const nextEnabled = !keepAwakeState.enabled;
            applyKeepAwakeStatus({
                enabled: nextEnabled,
                active: nextEnabled,
                autoOff: true,
                hasActiveWork: Boolean(state.activeJobId || state.activePipelineRunId),
                sawActiveWork: Boolean(state.activeJobId || state.activePipelineRunId),
                supported: true,
                method: 'demo-simulator',
                lastReason: 'manual',
            });
            if (typeof showToast === 'function') {
                showToast(
                    nextEnabled
                        ? '☕ Keep Awake enabled (demo) — will auto-toggle off after build finishes'
                        : '💤 Keep Awake turned off (demo)',
                    'info'
                );
            }
            return;
        }

        if (!state.isServerOnline) {
            if (typeof showToast === 'function') {
                showToast('Start the local deployment server to use Keep Awake.', 'warning');
            }
            return;
        }

        const nextEnabled = !keepAwakeState.enabled;
        keepAwakeState.pendingRequest = true;
        renderKeepAwakeUI();

        try {
            const res = await fetch(api('/api/deployment/server/keep-awake'), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ enabled: nextEnabled, autoOff: true }),
            });
            const data = await res.json();
            if (data && data.success) {
                applyKeepAwakeStatus(data);
                if (typeof showToast === 'function') {
                    if (data.enabled) {
                        const msg = data.hasActiveWork
                            ? '☕ Keep Awake enabled — system stays awake until builds finish'
                            : '☕ Keep Awake armed — system stays awake and will auto-off after your build finishes';
                        showToast(msg, 'success');
                    } else {
                        showToast('💤 Keep Awake turned off — normal system sleep restored', 'info');
                    }
                }
            } else {
                if (data) applyKeepAwakeStatus(data);
                if (typeof showToast === 'function') {
                    showToast((data && data.error) || 'Failed to update Keep Awake state', 'warning');
                }
            }
        } catch (err) {
            if (typeof showToast === 'function') {
                showToast(`Keep Awake error: ${err.message}`, 'error');
            }
        } finally {
            keepAwakeState.pendingRequest = false;
            renderKeepAwakeUI();
        }
    }

    function notifyDemoBuildFinished() {
        if (!state.isDemoMode || !keepAwakeState.enabled) return;
        applyKeepAwakeStatus({
            enabled: false,
            active: false,
            autoOff: true,
            hasActiveWork: false,
            sawActiveWork: false,
            supported: true,
            method: 'demo-simulator',
            lastReason: 'auto_off_builds_finished',
            lastAutoOffAt: Date.now(),
        });
    }

    const { btn } = getElements();
    if (btn) {
        btn.addEventListener('click', toggleKeepAwake);
    }
    renderKeepAwakeUI();

    window.refreshKeepAwakeStatus = refreshKeepAwakeStatus;
    window.toggleKeepAwake = toggleKeepAwake;
    window.applyKeepAwakeStatus = applyKeepAwakeStatus;
    window.notifyDemoKeepAwakeFinished = notifyDemoBuildFinished;
})();
