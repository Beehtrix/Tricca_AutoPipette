// Protocols page + Run page (Scott's 5" redesign).
//
// Protocols (page-protocols): the protocol list, Check (pre-flight
// findings, issue #88), and Load, which dry-runs the protocol and opens the
// Run page with its description and tip needs. Run (page-run): the loaded
// protocol, the detailed status card, progress, and one Run button that
// becomes Pause and Resume during a run, plus Cancel. Beside the protocol's
// description sits the deck camera (issue #242), streamed only while the
// Run page is showing: the kiosk's Chromium shares the CB1's CPU.
//
// Subscribes to App.onStatus rather than owning any WebSocket connection or
// run-status state itself (app.js owns both, since the header's compact
// status pill and paused-run banner need the same data regardless of which
// tab is active -- see issue #25).
(() => {
  let selected = null; // highlighted on the Protocols page
  let loaded = null;   // on the Run page, what Run starts
  let loadedErrors = 0; // error findings in `loaded`: Run warns (issue #285)
  // Loaded since the last run started: the Run page names that instead of
  // the run tapd reports (issue #275).
  let loadedSinceRun = false;
  let protocols = [];
  let folder = '';

  // Load waits for the run to end and for Klipper to be ready (issue #272).
  const blocked = data => App.isRunActive(data.status) || !App.isKlippyReady(data);

  // ── protocol list ──────────────────────────────────────────────────────
  async function loadProtocols() {
    try {
      const res = await fetch('/protocols');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      protocols = await res.json();
      renderList();
    } catch (e) {
      document.getElementById('protocolList').innerHTML =
        '<div class="empty-state">Failed to load protocols</div>';
    }
  }

  function renderList() {
    const list = document.getElementById('protocolList');
    list.replaceChildren();
    if (!protocols.length) {
      list.innerHTML = '<div class="empty-state">No .pipette files found</div>';
      return;
    }
    if (folder) {
      const back = document.createElement('button');
      back.className = 'btn btn-secondary protocol-folder';
      back.append(App.icon('back'), 'Back');
      back.addEventListener('click', () => {
        folder = folder.split('/').slice(0, -1).join('/');
        renderList();
      });
      list.appendChild(back);
      const current = document.createElement('div');
      current.className = 'protocol-current-folder';
      current.textContent = folder;
      list.appendChild(current);
    }

    const prefix = folder ? `${folder}/` : '';
    const folders = new Set();
    const files = [];
    protocols.forEach(protocol => {
      if (!protocol.filename.startsWith(prefix)) return;
      const remainder = protocol.filename.slice(prefix.length);
      if (remainder.includes('/')) folders.add(remainder.split('/')[0]);
      else files.push(protocol);
    });
    [...folders].sort().forEach(name => {
      const button = document.createElement('button');
      button.className = 'btn btn-secondary protocol-folder';
      button.textContent = `${name} /`;
      button.addEventListener('click', () => {
        folder = prefix + name;
        renderList();
      });
      list.appendChild(button);
    });
    files.forEach(protocol => {
      const item = document.createElement('button');
      item.className = 'protocol-item';
      item.dataset.filename = protocol.filename;
      item.classList.toggle('selected', selected === protocol.filename);
      const name = document.createElement('span');
      name.className = 'protocol-name';
      name.textContent = protocol.name;
      item.append(name);
      item.addEventListener('click', () => selectProtocol(item, protocol.filename));
      list.appendChild(item);
    });
  }

  const stem = filename => filename.slice(0, -'.pipette'.length);

  function selectProtocol(el, filename) {
    document.querySelectorAll('.protocol-item').forEach(i => i.classList.remove('selected'));
    el.classList.add('selected');
    selected = filename;

    const nameEl = document.getElementById('selectionName');
    nameEl.textContent = stem(filename);
    nameEl.classList.remove('placeholder');
    document.getElementById('checkBtn').disabled = false;
    document.getElementById('loadBtn').disabled = blocked(App.getStatus());
  }

  // Check results replace the list rather than squeeze it (issue #285).
  function showCheckPanel(show) {
    document.getElementById('protocolPanel').hidden = show;
    document.getElementById('checkPanel').hidden = !show;
  }
  document.getElementById('checkBackBtn').addEventListener('click', () => showCheckPanel(false));

  async function validate(filename) {
    const res = await fetch('/validate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filename }),
    });
    const body = await res.json();
    if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
    return body.data || {};
  }

  // ── load: dry-run, then show what the protocol does and needs ─────────
  // A tip shortfall is a warning, not a block: Check never disables Run
  // (issue #88), and an empty tipbox pauses the run for a reload anyway.
  let loadSeq = 0; // a slow answer for an earlier Load must not win

  document.getElementById('loadBtn').addEventListener('click', async () => {
    if (!selected || blocked(App.getStatus())) return;
    loaded = selected;
    loadedSinceRun = true;
    const seq = ++loadSeq;
    const card = document.getElementById('protocolInfoCard');
    const desc = document.getElementById('protocolInfoDescription');
    const tipsEl = document.getElementById('protocolInfoTips');
    const error = document.getElementById('protocolInfoError');
    card.hidden = true;
    error.hidden = true;
    loadedErrors = 0;
    renderStatusCard(App.getStatus());
    App.switchTo('run');
    try {
      const data = await validate(loaded);
      if (seq !== loadSeq) return;
      desc.textContent = data.description || '';
      desc.hidden = !data.description;
      const tips = Object.entries(data.tips || {});
      tipsEl.replaceChildren(...tips.map(([box, t]) => {
        const row = document.createElement('div');
        const short = t.needed > t.left;
        row.className = `protocol-info-tip-row ${short ? 'short' : 'ok'}`;
        row.append(App.icon(short ? 'x' : 'check'), `${box}: needs ${t.needed}, has ${t.left}`);
        return row;
      }));
      // Errors and warnings only: info findings (a break line) aren't news.
      const serious = (data.findings || []).filter(f => f.severity !== 'info');
      tipsEl.append(...findingItems(serious));
      loadedErrors = serious.filter(f => f.severity === 'error').length;
      renderStatusCard(App.getStatus());
      card.hidden = !data.description && !tips.length && !serious.length;
      if (tips.some(([, t]) => t.needed > t.left)) {
        error.textContent = 'Not enough tips: reload the tipbox and reset it on the Tips tab.';
        error.hidden = false;
      }
    } catch (e) {
      if (seq !== loadSeq) return;
      error.textContent = `Could not check the protocol: ${e.message}`;
      error.hidden = false;
    }
  });

  // ── run, pause/resume, cancel ──────────────────────────────────────────
  // A refused request is shown under the buttons; the status card keeps
  // showing what the daemon last reported.
  async function post(path, body) {
    const feedback = document.getElementById('runFeedback');
    feedback.textContent = '';
    try {
      const res = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      if (!res.ok) feedback.textContent = (await res.json()).detail || `HTTP ${res.status}`;
    } catch (e) {
      feedback.textContent = e.message;
    }
  }

  document.getElementById('runBtn').addEventListener('click', () => {
    const data = App.getStatus();
    if (!App.isRunActive(data.status)) {
      if (loaded) post('/run', { filename: loaded });
      return;
    }
    post(data.paused ? '/run/resume' : '/run/pause');
  });

  document.getElementById('runFindingsBtn').addEventListener('click', () => {
    document.querySelector('#protocolInfoCard .finding-item.error')?.scrollIntoView({ block: 'center' });
  });

  App.confirmTap(document.getElementById('cancelBtn'), {
    question: 'Cancel run?', yes: 'Yes, cancel', no: 'Keep running',
    onYes: () => post('/run/cancel'),
  });

  // ── check (pre-flight validation, issue #88) ──────────────────────────
  // Explicit trigger only (no auto-validate on selection, no bulk
  // pre-validation of the list) and warn-only: findings are advisory
  // display, never disable/block the Run button.
  document.getElementById('checkBtn').addEventListener('click', async () => {
    if (!selected) return;
    const list = document.getElementById('findingsList');
    list.innerHTML = '<div class="empty-state">Checking…</div>';
    showCheckPanel(true);
    try {
      const data = await validate(selected);
      renderFindings(data.findings || []);
      renderTips(data.tips || {});
    } catch (e) {
      list.innerHTML = '';
      const item = document.createElement('div');
      item.className = 'finding-item error';
      item.textContent = e.message;
      list.appendChild(item);
    }
  });

  // Built with textContent: a finding's message can quote the protocol
  // file (a location name), so it must never be parsed as HTML.
  function findingItem(severity, parts) {
    const item = document.createElement('div');
    item.className = `finding-item ${severity}`;
    parts.forEach(([cls, text]) => {
      const span = document.createElement('span');
      span.className = cls;
      span.textContent = text;
      item.appendChild(span);
    });
    return item;
  }

  const findingItems = findings => findings.map(f => findingItem(f.severity, [
    ['finding-severity', f.severity],
    ['finding-line', `line ${f.line_number}`],
    ['finding-message', f.message],
  ]));

  function renderFindings(findings) {
    const list = document.getElementById('findingsList');
    if (!findings.length) {
      list.innerHTML = '<div class="empty-state">No issues found</div>';
      return;
    }
    list.replaceChildren(...findingItems(findings));
  }

  // Tips each box must supply, so an operator can top a box up before Run.
  function renderTips(tips) {
    const list = document.getElementById('findingsList');
    Object.entries(tips).forEach(([box, t]) => {
      const item = findingItem('info', [
        ['finding-severity', 'tips'],
        ['finding-message', `${box}: needs ${t.needed} of ${t.left} left`],
      ]);
      item.classList.add('tip-count');
      list.appendChild(item);
    });
  }

  // ── time left: elapsed running time over progress made, extrapolated.
  // Paused time doesn't count. Client-side only; resets with each run. ─────
  let eta = null; // { start, startProgress, pausedMs, pausedAt }

  function timeLeft(progress, paused) {
    const now = Date.now();
    if (!eta) eta = { start: now, startProgress: progress, pausedMs: 0, pausedAt: null };
    if (paused && eta.pausedAt === null) eta.pausedAt = now;
    if (!paused && eta.pausedAt !== null) {
      eta.pausedMs += now - eta.pausedAt;
      eta.pausedAt = null;
    }
    const activeMs = (eta.pausedAt ?? now) - eta.start - eta.pausedMs;
    const done = progress - eta.startProgress;
    if (done < 0.005 || activeMs < 5000) return null; // too little to go on
    return (activeMs / done) * (1 - progress);
  }

  function formatDuration(ms) {
    const s = Math.round(ms / 1000);
    if (s < 60) return `${s}s`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m}m ${s % 60}s`;
    return `${Math.floor(m / 60)}h ${m % 60}m`;
  }

  function renderProgress(data, active) {
    const bar = document.getElementById('progressBar');
    const label = document.getElementById('progressLabel');
    const p = data.progress;
    const known = active && typeof p === 'number';
    document.getElementById('runProgress').hidden = !active;
    if (known) bar.value = Math.floor(p * 100);
    else bar.removeAttribute('value'); // indeterminate
    if (!active) eta = null;
    if (!known) {
      // Say why there's no number rather than show a blank bar.
      label.textContent = !active ? '' : data.started ? 'Progress not known yet' : 'Preparing';
      return;
    }
    const left = timeLeft(p, !!data.paused);
    const percent = `${Math.floor(p * 100)}%`;
    label.textContent = left === null ? percent : `${percent} · ~${formatDuration(left)} left`;
  }

  // ── detailed status card (Run-page-specific; the compact pill + global
  // paused-run banner in the header are app.js's job) ─────────────────────
  function renderStatusCard(data) {
    const icon  = document.getElementById('statusIcon');
    const state = document.getElementById('statusState');
    const msg   = document.getElementById('statusMsg');

    const s = data.status;
    const { label, icon: iconName } = App.describeStatus(s);
    const active = App.isRunActive(s);
    const paused = active && !!data.paused;
    const ready = App.isKlippyReady(data);

    const showIcon = name => {
      icon.dataset.icon = name;
      icon.replaceChildren(App.icon(name));
    };
    icon.className  = `status-icon ${s}`;
    state.className = `status-state ${s}`;
    showIcon(iconName);
    // Klipper down: the card says why, not Idle (issue #272).
    state.textContent = !ready ? 'Stopped' : paused ? 'Paused' : label;
    msg.textContent   = !ready
      ? (data.klippy_message || `Klipper ${data.klippy_state}`)
      : (data.message || '');
    if (!ready) {
      icon.className = 'status-icon error';
      state.className = 'status-state error';
      showIcon(App.describeStatus('error').icon);
    }
    icon.classList.toggle('spinning', active && !paused);
    renderName(data, active);
    renderProgress(data, active);

    // A loaded protocol with error findings still runs (issue #88), but
    // the button says so (issue #285).
    const warn = !active && !!loaded && loadedErrors > 0;
    document.getElementById('runBtnLabel').textContent = active ? (paused ? 'Resume' : 'Pause')
      : warn ? `Run anyway: ${loadedErrors} error${loadedErrors === 1 ? '' : 's'}` : 'Run';
    document.getElementById('runBtn').classList.toggle('btn-warn', warn);
    document.getElementById('runBtn').classList.toggle('btn-primary', !warn);
    document.getElementById('runFindingsBtn').hidden = !warn;
    document.getElementById('runBtnIcon').setAttribute(
      'd', active && !paused ? 'M6 4h4v16H6zM14 4h4v16h-4z' : 'M8 5v14l11-7z');
    // Until Klipper reports the print started there's nothing to pause,
    // only to cancel (tapd stops a run it hasn't handed off yet).
    document.getElementById('runBtn').disabled = !ready || (active ? !data.started : !loaded);
    document.getElementById('cancelBtn').disabled = !active;
    // Loading another protocol mid-run would relabel the Run page.
    document.getElementById('loadBtn').disabled = blocked(data) || !selected;
  }

  // The run in progress, else the last run (its outcome is on the status
  // card) until another protocol is loaded; tapd reports its file, so this
  // survives a reload and names a run started from tap (issue #275).
  function renderName(data, active) {
    if (active) loadedSinceRun = false;
    const name = !loadedSinceRun && data.filename ? data.filename : loaded;
    const el = document.getElementById('runProtocolName');
    el.textContent = name ? stem(name) : 'Load one from the Protocols tab';
    el.classList.toggle('placeholder', !name);
    // The info cards describe what was loaded, not another run.
    ['protocolInfoCard', 'protocolInfoError'].forEach(id =>
      document.getElementById(id).classList.toggle('stale', name !== loaded));
  }

  // ── deck camera (issue #242) ───────────────────────────────────────────
  // Re-fetched on every show, so a camera registered (or lost) later shows
  // up without a reload. The MJPEG stream only runs while `src` is set.
  async function showCamera() {
    let url = null;
    try {
      const body = await (await fetch('/webcam')).json();
      if (body.ok) url = body.data.url;
    } catch (_) { /* no daemon: treat as no camera */ }
    const panel = document.getElementById('cameraPanel');
    panel.hidden = !url;
    // The operator may have left the Run page while the fetch was out.
    if (url && document.getElementById('page-run').classList.contains('active')) {
      document.getElementById('cameraImg').src = url;
    }
  }

  function hideCamera() {
    document.getElementById('cameraImg').removeAttribute('src');
    document.getElementById('cameraPanel').classList.remove('fullscreen');
  }

  document.getElementById('cameraPanel').addEventListener('click', e => {
    e.currentTarget.classList.toggle('fullscreen');
  });

  App.onStatus(renderStatusCard);
  // Refetch on every visit, so a file added since the page loaded shows up
  // (issue #314).
  App.registerPage('protocols', { onShow: loadProtocols });
  App.registerPage('run', { onShow: showCamera, onHide: hideCamera });

  loadProtocols();
})();
