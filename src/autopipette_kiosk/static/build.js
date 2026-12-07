// Build marker and the Settings branch switch (issue #329).
//
// `GET /build` (tapd's `build.status`) says which build the rig runs: the
// pinned one, or a branch run by cb1-autopipette's `tap-branch`. While a
// branch runs, <html> gets `dev-build`: a magenta frame round the screen
// and a bar along the bottom naming the branch, with "Back to pinned".
// That shows on every tab, whatever else is going on.
//
// The Settings "Build" card shows the same line, the `dev/` branches the
// kiosk may switch to (`GET /build/branches`, fetched live each time the
// page opens; the backend leaves out every other branch), and Switch, which
// asks first. A switch runs in the background on the rig and restarts tapd
// and this app: the screen goes blank, then the kiosk comes back on the new
// build. A switch that fails (no such branch, or the branch doesn't start
// and the rig goes back to pinned) is reported in `last_result`. It shows in
// the notice line once per outcome (the last one seen is remembered in
// localStorage, guarded), and in the card, with the log.
//
// The marker is re-checked whenever the connection to tapd comes back, so a
// browser that isn't the kiosk's own (an SSH tunnel) follows a switch too.
//
// Developer mode (issue #330): the branch list and Switch sit in a
// "Developer" card, hidden entirely while the mode is off. Tapping the
// About card's build line seven times, each within 2 s of the last, turns it
// on (from the 3rd tap the notice line counts down); the card's switch turns
// it off. tapd keeps the mode (`developer_mode` in `GET /build`), so it
// survives reloads and restarts; nothing is kept in the browser. The marker
// and Back to pinned show whatever the mode.
const BuildSwitch = (() => {
  const SEEN_KEY = 'buildResultSeen';
  const TAPS_TO_UNLOCK = 7;
  const TAP_GAP_MS = 2000;
  let taps = 0;
  let lastTap = 0;
  let status = null; // the last GET /build data
  let switching = null; // {before} while waiting on a switch we started

  function storageGet(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }

  function storageSet(key, value) {
    try { localStorage.setItem(key, value); } catch (e) { /* no storage */ }
  }

  async function fetchJSON(url, options) {
    const res = await fetch(url, options);
    return res.json();
  }

  function locked() {
    const s = App.getStatus();
    return !!(s && s.config_locked);
  }

  // A control the Build card manages itself: kept disabled through
  // settings.js's lock pass (`data-keep-disabled`) until it has something
  // to act on.
  function setUsable(el, usable) {
    if (usable) delete el.dataset.keepDisabled;
    else el.dataset.keepDisabled = '';
    el.disabled = !usable || locked();
  }

  function feedback(text, isError) {
    const el = document.getElementById('buildFeedback');
    el.textContent = text;
    el.classList.toggle('error', !!isError);
  }

  function resultText(result) {
    if (result.data && result.data.reason === 'run_active') {
      return 'Locked while a protocol is running.';
    }
    return result.message || result.detail || 'Failed';
  }

  // ── status: marker, About line, last result ─────────────────────────
  async function refreshStatus() {
    let result;
    try {
      result = await fetchJSON('/build');
    } catch (e) {
      return;
    }
    if (!result.ok || !result.data) return;
    const before = status;
    status = result.data;
    if (switching && changed(switching.before, status)) {
      // The build changed under a page that was already open (not the
      // kiosk's own Chromium, which restarts): load the new build's pages.
      location.reload();
      return;
    }
    render(result.message);
    reportLastResult(before);
  }

  function changed(a, b) {
    return !a || a.branch !== b.branch || a.branch_rev !== b.branch_rev;
  }

  function render(summary) {
    const onBranch = !!status.branch;
    document.documentElement.classList.toggle('dev-build', onBranch);
    document.getElementById('devBuildBar').hidden = !onBranch;
    document.getElementById('devBuildLabel').textContent =
      `Dev build: ${status.branch} @ ${status.branch_rev || '?'}`;
    document.getElementById('buildAbout').textContent = `Build: ${summary}`;
    document.getElementById('buildPinnedRow').hidden = !onBranch;
    document.getElementById('buildControls').hidden = !status.available;
    document.getElementById('settingsDeveloper').hidden = !status.developer_mode;
    document.getElementById('developerModeSwitch').checked = true;
    if (!status.available) {
      document.getElementById('buildAbout').textContent +=
        ' · Switching branches is not available on this machine.';
    }
    renderLast(status.last_result);
  }

  function renderLast(last) {
    const box = document.getElementById('buildLast');
    box.hidden = !last;
    if (!last) return;
    const outcome = last.ok ? 'ok' : 'failed';
    document.getElementById('buildLastSummary').textContent =
      `Last switch (${last.finished}): ${outcome}. ${last.message}`;
    const log = document.getElementById('buildLastLog');
    log.textContent = last.log || '';
    log.hidden = !last.log;
  }

  // A failed switch shows in the notice line once: on the kiosk that
  // restarted after it, or on a page that started it and is still open.
  function reportLastResult(before) {
    const last = status.last_result;
    if (!last || last.ok || storageGet(SEEN_KEY) === last.finished) return;
    const fresh = !before || !before.last_result
      || before.last_result.finished !== last.finished;
    if (!fresh && !switching) return;
    storageSet(SEEN_KEY, last.finished);
    switching = null;
    App.notice(last.message, { error: true });
    feedback(last.message, true);
  }

  // ── branches ────────────────────────────────────────────────────────
  async function refreshBranches() {
    const select = document.getElementById('buildBranchSelect');
    const btn = document.getElementById('buildSwitchBtn');
    select.innerHTML = '';
    setUsable(select, false);
    setUsable(btn, false);
    feedback('Loading branches…');
    let result;
    try {
      result = await fetchJSON('/build/branches');
    } catch (e) {
      feedback(e.message, true);
      return;
    }
    if (!result.ok) {
      feedback(resultText(result), true);
      refreshStatus(); // developer mode may have gone off (a 403)
      return;
    }
    const branches = result.data.branches;
    branches.forEach(b => {
      const opt = document.createElement('option');
      opt.value = b.name;
      opt.dataset.rev = b.rev.slice(0, 7);
      opt.textContent = `${b.name} (${opt.dataset.rev})`;
      select.appendChild(opt);
    });
    const any = branches.length > 0;
    setUsable(select, any);
    setUsable(btn, any);
    feedback(any ? '' : 'No dev/ branches to switch to.');
  }

  function selectedBranch() {
    const select = document.getElementById('buildBranchSelect');
    const opt = select.selectedOptions[0];
    return opt ? { name: opt.value, rev: opt.dataset.rev } : null;
  }

  // ── switching ───────────────────────────────────────────────────────
  async function start(url, body, label) {
    feedback('');
    let result;
    try {
      result = await fetchJSON(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body || {}),
      });
    } catch (e) {
      feedback(e.message, true);
      return;
    }
    if (!result.ok) {
      feedback(resultText(result), true);
      App.notice(resultText(result), { error: true });
      refreshStatus(); // developer mode may have gone off (a 403)
      return;
    }
    switching = { before: status };
    const text = `Switching to ${label}… The screen goes blank for about 20 s.`;
    feedback(text);
    App.notice(text);
    // A switch that fails before restarting anything (a missing branch)
    // only shows in last_result: look for it until the page restarts.
    const until = Date.now() + 120000;
    const poll = async () => {
      if (!switching || Date.now() > until) return;
      await refreshStatus();
      setTimeout(poll, 2000);
    };
    setTimeout(poll, 2000);
  }

  function switchToSelected() {
    const branch = selectedBranch();
    if (branch) start('/build/switch', { branch: branch.name }, branch.name);
  }

  function backToPinned() {
    start('/build/pinned', {}, 'the pinned build');
  }

  // ── developer mode (issue #330) ─────────────────────────────────────
  async function post(url) {
    return fetchJSON(url, { method: 'POST' });
  }

  async function onAboutTap() {
    const now = Date.now();
    taps = now - lastTap <= TAP_GAP_MS ? taps + 1 : 1;
    lastTap = now;
    if (status && status.developer_mode) {
      taps = 0;
      App.notice('Already in developer mode');
      return;
    }
    const left = TAPS_TO_UNLOCK - taps;
    if (left > 0) {
      if (taps >= 3) App.notice(`${left} ${left === 1 ? 'tap' : 'taps'} from developer mode`);
      return;
    }
    taps = 0;
    let result;
    try {
      result = await post('/build/developer_on');
    } catch (e) {
      App.notice(e.message, { error: true });
      return;
    }
    App.notice(resultText(result), { error: !result.ok });
    if (!result.ok) return;
    await refreshStatus();
    refreshBranches();
  }

  async function turnDeveloperModeOff() {
    const toggle = document.getElementById('developerModeSwitch');
    let result;
    try {
      result = await post('/build/developer_off');
    } catch (e) {
      result = { ok: false, message: e.message };
    }
    App.notice(resultText(result), { error: !result.ok });
    if (!result.ok) {
      toggle.checked = true;
      return;
    }
    refreshStatus();
  }

  function init() {
    App.confirmTap(document.getElementById('buildSwitchBtn'), {
      question: () => {
        const b = selectedBranch();
        return `Switch to ${b ? `${b.name} (${b.rev})` : '?'}? Blank for about 20 s.`;
      },
      yes: 'Switch', no: 'Cancel', onYes: switchToSelected,
    });
    for (const id of ['buildPinnedBtn', 'devBuildPinnedBtn']) {
      App.confirmTap(document.getElementById(id), {
        question: 'Back to pinned? Blank for about 20 s.',
        yes: 'Back to pinned', no: 'Cancel', onYes: backToPinned,
      });
    }
    document.getElementById('buildRefreshBtn').addEventListener('click', refreshBranches);
    document.getElementById('buildAbout').addEventListener('click', onAboutTap);
    document.getElementById('developerModeSwitch').addEventListener('change', e => {
      if (!e.target.checked) turnDeveloperModeOff();
    });
    // tapd restarts on a switch: re-check when the kiosk's link to it is
    // back (`html.disconnected` cleared, issue #273).
    const root = document.documentElement;
    let wasDown = root.classList.contains('disconnected');
    new MutationObserver(() => {
      const down = root.classList.contains('disconnected');
      if (wasDown && !down) refreshStatus();
      wasDown = down;
    }).observe(root, { attributes: true, attributeFilter: ['class'] });
    refreshStatus();
  }

  document.addEventListener('DOMContentLoaded', init);

  // Called by settings.js when the Settings page opens.
  async function onSettingsShow() {
    await refreshStatus();
    if (status && status.developer_mode) refreshBranches();
  }

  return { onSettingsShow, refreshStatus };
})();
