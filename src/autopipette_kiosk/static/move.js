// Move page (issue #86): D-pad jog, absolute-coordinate move, and
// named-location move -- three thin adapters over the daemon's
// movement.move/move_loc/move_rel RPCs (via /move, /move_loc, /move_rel),
// a plate drawer jog column beside Z (issue #215: /plate_move with --rel,
// /plates_out, /plates; hidden with no plates configured), and an absolute
// drawer move panel for the selected plate (a named stop or a typed mm,
// /plate_move without rel),
// plus the live position/homed banner relayed over the shared /ws/status
// stream app.js already owns (App.onStatus).
//
// All three sections act immediately on tap -- no confirmation dialogs
// (jog/goto aren't destructive; a stray tap is correctable with another
// tap, see CLAUDE.md/issue #86).
(() => {
  let stepSize = 1;
  let running = false;
  // {name -> {type, x, y, z, details}}, loaded once per onShow -- the
  // dropdown doesn't need to react to the deck changing live.
  let locationsByName = {};
  // From GET /plates: [{name, letter, homed, position, stop, ...}].
  let plates = [];
  let selectedPlate = null;
  // Remembered across reloads; guarded, since storage can be unavailable.
  const PLATE_KEY = 'move.plate';
  function rememberedPlate() {
    try { return localStorage.getItem(PLATE_KEY); } catch (e) { return null; }
  }

  // ── homed-axes check: mirrors daemon/moonraker_state.py's
  // REQUIRED_HOMED_AXES (x/y/z all reported homed) -- client-side only for
  // display; the daemon's own require_homed decorator is still the real
  // gate, this banner is just so an operator sees it before tapping Go and
  // getting a 409 back. ──────────────────────────────────────────────────
  function isHomed(homedAxes) {
    return !!homedAxes && ['x', 'y', 'z'].every(axis => homedAxes.includes(axis));
  }

  // A config change (pipette/gantry/system swap) also makes tapd refuse
  // moves until a full home, though Klipper still reports xyz homed.
  function renderNotHomedBanner(homedAxes, homingInvalidated) {
    document.getElementById('moveNotHomedBanner').classList.toggle(
      'active', homingInvalidated || !isHomed(homedAxes));
  }

  // ── live position: shown beside each field and as its grey placeholder;
  // a push never writes into a field, so it can't swap the target Go sends
  // (issue #268). ──────────────────────────────────────────────────────────
  function renderLivePosition(position) {
    const axes = [
      ['moveXInput', 'moveXLive'],
      ['moveYInput', 'moveYLive'],
      ['moveZInput', 'moveZLive'],
    ];
    axes.forEach(([inputId, liveId], i) => {
      const value = position ? position[i] : null;
      const text = value === null || value === undefined ? '--' : value.toFixed(3);
      document.getElementById(liveId).textContent = text;
      document.getElementById(inputId).placeholder = text;
    });
  }

  // ── run-active graying (mirrors tips.js's applyRunningState) ──────────
  function applyRunningState() {
    document.querySelectorAll('.move-panel').forEach(panel => {
      panel.classList.toggle('disabled', running);
    });
  }

  App.onStatus(data => {
    // Klipper not ready greys the page out too (issue #272).
    running = data.status === 'running' || !App.isKlippyReady(data);
    applyRunningState();
    const toolhead = data.toolhead || {};
    renderNotHomedBanner(toolhead.homed_axes, !!data.homing_invalidated);
    renderLivePosition(toolhead.position);
    renderPlateLive(data.plate_axes);
  });

  // ── shared POST-and-report helper (mirrors app.js's home()) ───────────
  async function postMove(url, body, feedbackEl) {
    feedbackEl.classList.remove('error');
    feedbackEl.textContent = 'Moving…';
    try {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) {
        feedbackEl.classList.add('error');
        feedbackEl.textContent = data.detail || 'Move failed';
      } else {
        feedbackEl.textContent = data.message || 'Done';
      }
      return res.ok;
    } catch (e) {
      feedbackEl.classList.add('error');
      feedbackEl.textContent = e.message;
    } finally {
      setTimeout(() => { feedbackEl.textContent = ''; }, 6000);
    }
  }

  // ── step-size selector ─────────────────────────────────────────────────
  document.getElementById('stepSelector').addEventListener('click', e => {
    const btn = e.target.closest('.step-btn');
    if (!btn) return;
    document.querySelectorAll('.step-btn').forEach(b => b.classList.toggle('active', b === btn));
    stepSize = parseFloat(btn.dataset.step);
    document.getElementById('dpadStepLabel').textContent = `${btn.dataset.step} mm`;
  });

  // ── D-pad (move_rel) ────────────────────────────────────────────────────
  document.querySelector('.dpad').addEventListener('click', e => {
    const btn = e.target.closest('.dpad-btn');
    if (!btn || running) return;
    const axis = btn.dataset.axis;
    const offset = parseFloat(btn.dataset.dir) * stepSize;
    // jog: the gantry's slower jog speeds, not the protocol speeds.
    const body = { x: 0, y: 0, z: 0, jog: true };
    body[axis] = offset;
    postMove('/move_rel', body, document.getElementById('moveJogFeedback'));
  });

  // ── plate drawer jog (issue #215) ──────────────────────────────────────
  // 0 is "in": the top arrow jogs in (a negative offset), the bottom out.
  function selected() {
    return plates.find(p => p.name === selectedPlate);
  }

  function renderPlateReadout(position, homed) {
    const plate = selected();
    const posText = typeof position === 'number' ? position.toFixed(2) : '--';
    document.getElementById('platePosLive').textContent = posText;
    // Grey placeholder only; a push never writes into the field (as #268).
    document.getElementById('plateAbsInput').placeholder = posText;
    document.getElementById('plateHomedLive').textContent =
      homed === undefined ? '' : (homed ? 'Homed' : 'Not homed');
    document.getElementById('plateStopLive').textContent = (plate && plate.stop) || '';
  }

  // Live position/homed from the /ws/status push (gcode_move/_PLATE_STATE).
  function renderPlateLive(axes) {
    const plate = selected();
    if (!plate || !axes) return;
    const position = (axes.positions || {})[plate.letter];
    const homed = (axes.homed || {})[plate.name];
    if (position === undefined && homed === undefined) return;
    renderPlateReadout(
      position === undefined ? plate.position : position,
      homed === undefined ? plate.homed : homed);
  }

  function renderPlateSelector() {
    const selector = document.getElementById('plateSelector');
    selector.replaceChildren(...plates.map(p => {
      const btn = document.createElement('button');
      btn.className = 'plate-sel-btn';
      btn.classList.toggle('active', p.name === selectedPlate);
      btn.dataset.plate = p.name;
      btn.textContent = p.name;
      return btn;
    }));
    const plate = selected();
    if (plate) renderPlateReadout(plate.position, plate.homed);
    renderPlatePanel();
  }

  // ── absolute drawer move: the selected plate to a named stop or a typed
  // position (mm). Same /plate_move the jog uses, without rel; tapd checks
  // the stop, the travel and the homed state. ──────────────────────────────
  const stopSelect = document.getElementById('plateStopSelect');
  const stopGoBtn = document.getElementById('plateStopGoBtn');
  const absInput = document.getElementById('plateAbsInput');
  const absGoBtn = document.getElementById('plateAbsGoBtn');

  function renderPlatePanel() {
    const plate = selected();
    document.getElementById('movePanelPlate').hidden = !plate;
    if (!plate) return;
    document.getElementById('plateAbsName').textContent = plate.name;
    const previous = stopSelect.value;
    const stops = Object.entries(plate.stops || {}).sort((a, b) => a[1] - b[1]);
    stopSelect.replaceChildren(new Option('Select a stop…', ''),
      ...stops.map(([name, mm]) => new Option(`${name} (${mm} mm)`, name)));
    if (stops.some(([name]) => name === previous)) stopSelect.value = previous;
    renderPlateGo();
  }

  function renderPlateGo() {
    const stop = stopSelect.value;
    stopGoBtn.disabled = !stop;
    stopGoBtn.textContent = stop ? `Go to ${stop}` : 'Go: pick a stop';
    const bad = absInput.validity.badInput;
    const value = parseFloat(absInput.value);
    absGoBtn.disabled = bad || !Number.isFinite(value);
    absGoBtn.textContent = bad ? 'Go: not a number'
      : absGoBtn.disabled ? 'Go: type a position' : `Go to ${value} mm`;
  }

  async function plateGo(target, onOk) {
    if (running || !selectedPlate) return;
    const body = { plate: selectedPlate, target: String(target) };
    const ok = await postMove('/plate_move', body, document.getElementById('plateAbsFeedback'));
    if (ok && onOk) onOk();
    loadPlates();
  }

  stopSelect.addEventListener('change', renderPlateGo);
  absInput.addEventListener('input', renderPlateGo);
  stopGoBtn.addEventListener('click', () => plateGo(stopSelect.value));
  absGoBtn.addEventListener('click', () => plateGo(absInput.value, () => {
    absInput.value = '';
    renderPlateGo();
  }));
  document.getElementById('plateAbsClearBtn').addEventListener('click', () => {
    absInput.value = '';
    renderPlateGo();
  });

  async function loadPlates() {
    const col = document.getElementById('movePlateCol');
    try {
      const res = await fetch('/plates');
      const result = await res.json();
      plates = (res.ok && result.ok && result.data && result.data.plates) || [];
    } catch (e) {
      plates = [];
    }
    col.hidden = plates.length === 0;
    if (!plates.some(p => p.name === selectedPlate)) {
      const saved = rememberedPlate();
      selectedPlate = plates.some(p => p.name === saved) ? saved
        : (plates.length ? plates[0].name : null);
    }
    renderPlateSelector();
  }

  document.getElementById('plateSelector').addEventListener('click', e => {
    const btn = e.target.closest('.plate-sel-btn');
    if (!btn) return;
    selectedPlate = btn.dataset.plate;
    try { localStorage.setItem(PLATE_KEY, selectedPlate); } catch (err) { /* no storage */ }
    renderPlateSelector();
  });

  document.querySelectorAll('.plate-jog-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      if (running || !selectedPlate) return;
      const offset = parseFloat(btn.dataset.dir) * stepSize;
      // No speed: the daemon uses the gantry's plate_jog_speed.
      const body = { plate: selectedPlate, target: String(offset), rel: true };
      await postMove('/plate_move', body, document.getElementById('moveJogFeedback'));
      loadPlates();
    });
  });

  document.getElementById('platesOutBtn').addEventListener('click', async () => {
    if (running) return;
    await postMove('/plates_out', {}, document.getElementById('moveJogFeedback'));
    loadPlates();
  });

  // ── absolute move: only the typed axes move; a blank one stays (tapd
  // leaves it out of the G-code), never a silent 0 (issue #268). ──────────
  const coordInputs = { x: 'moveXInput', y: 'moveYInput', z: 'moveZInput' };
  const goBtn = document.getElementById('moveAbsGoBtn');

  // {axis: mm} for every field holding a finite number.
  function typedTarget() {
    const target = {};
    Object.entries(coordInputs).forEach(([axis, id]) => {
      const value = parseFloat(document.getElementById(id).value);
      if (Number.isFinite(value)) target[axis] = value;
    });
    return target;
  }

  // A number field holding text it can't parse (e.g. "1e") reads as '',
  // which would otherwise look like "stay".
  function unreadableAxis() {
    return Object.keys(coordInputs).find(
      axis => document.getElementById(coordInputs[axis]).validity.badInput);
  }

  function renderGo() {
    const target = typedTarget();
    const axes = Object.keys(coordInputs);
    const bad = unreadableAxis();
    goBtn.disabled = !!bad || !axes.some(axis => axis in target);
    goBtn.textContent = bad
      ? `Go: ${bad.toUpperCase()} is not a number`
      : goBtn.disabled
      ? 'Go: type a target'
      : 'Go to ' + axes.map(axis =>
        `${axis.toUpperCase()} ${axis in target ? target[axis] : 'stay'}`).join(' · ');
  }

  function clearCoords() {
    Object.values(coordInputs).forEach(id => { document.getElementById(id).value = ''; });
    renderGo();
  }

  Object.values(coordInputs).forEach(id => {
    document.getElementById(id).addEventListener('input', renderGo);
  });
  document.getElementById('moveAbsClearBtn').addEventListener('click', clearCoords);
  renderGo();

  goBtn.addEventListener('click', async () => {
    if (running) return;
    const ok = await postMove('/move', typedTarget(), document.getElementById('moveAbsFeedback'));
    if (ok) clearCoords();
  });

  // ── named-location move ─────────────────────────────────────────────────
  async function loadLocations() {
    const select = document.getElementById('moveLocSelect');
    try {
      const res = await fetch('/locations');
      const result = await res.json();
      if (!res.ok || !result.ok) {
        select.replaceChildren(new Option(result.message || result.detail || 'Failed to load locations', ''));
        return;
      }
      const locations = (result.data && result.data.locations) || [];
      locationsByName = {};
      locations.forEach(loc => { locationsByName[loc.name] = loc; });
      select.replaceChildren(new Option('Select a location…', ''),
        ...locations.map(loc => new Option(loc.name, loc.name)));
    } catch (e) {
      select.replaceChildren(new Option('Failed to load locations', ''));
    }
  }

  document.getElementById('moveLocSelect').addEventListener('change', e => {
    const loc = locationsByName[e.target.value];
    const rowCol = document.getElementById('moveLocRowCol');
    // A plain named coordinate has no row/col to pick -- only a plate
    // location does (issue #86).
    rowCol.classList.toggle('visible', !!loc && loc.type !== 'Coordinate');
  });

  document.getElementById('moveLocGoBtn').addEventListener('click', () => {
    if (running) return;
    const name = document.getElementById('moveLocSelect').value;
    if (!name) return;
    const loc = locationsByName[name];
    const body = { name_loc: name, row: null, col: null };
    if (loc && loc.type !== 'Coordinate') {
      body.row = parseInt(document.getElementById('moveLocRow').value, 10) || 0;
      body.col = parseInt(document.getElementById('moveLocCol').value, 10) || 0;
    }
    postMove('/move_loc', body, document.getElementById('moveLocFeedback'));
  });

  App.registerPage('move', { onShow: () => { loadLocations(); loadPlates(); } });
})();
