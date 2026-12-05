// Move page (issue #86): D-pad jog, absolute-coordinate move, and
// named-location move -- three thin adapters over the daemon's
// movement.move/move_loc/move_rel RPCs (via /move, /move_loc, /move_rel),
// a plate drawer jog column beside Z (issue #215: /plate_move with --rel,
// /plates_out, /plates; hidden with no plates configured),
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
  // The jog buttons look disabled too (issue #282), so nobody taps one
  // and only then learns the move is refused.
  function renderNotHomedBanner(homedAxes, homingInvalidated) {
    const notHomed = homingInvalidated || !isHomed(homedAxes);
    document.getElementById('moveNotHomedBanner').classList.toggle('active', notHomed);
    document.querySelectorAll('#movePanelJog .dpad-btn, #movePanelJog .plate-jog-btn, #platesOutBtn')
      .forEach(btn => { btn.disabled = notHomed; });
  }

  // ── sub-views (issue #282): Jog, Go to, Location ──────────────────────
  function showView(view) {
    document.getElementById('moveColumns').dataset.view = view;
    document.querySelectorAll('.move-view-btn').forEach(btn =>
      btn.classList.toggle('active', btn.dataset.view === view));
  }

  document.getElementById('moveViews').addEventListener('click', e => {
    const btn = e.target.closest('.move-view-btn');
    if (btn) showView(btn.dataset.view);
  });
  renderNotHomedBanner('', false);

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
    document.getElementById('platePosLive').textContent =
      typeof position === 'number' ? position.toFixed(2) : '--';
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
      btn.className = 'btn btn-toggle plate-sel-btn';
      btn.classList.toggle('active', p.name === selectedPlate);
      btn.dataset.plate = p.name;
      btn.textContent = p.name;
      return btn;
    }));
    const plate = selected();
    if (plate) renderPlateReadout(plate.position, plate.homed);
  }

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
      renderWells(null);
      renderLocGo();
    } catch (e) {
      select.replaceChildren(new Option('Failed to load locations', ''));
    }
  }

  // A plate's wells are picked on a grid, the Tips page's cells, A1 by
  // default (issue #292): no typing and no zero-based row/col.
  let pickedWell = null;
  const locGoBtn = document.getElementById('moveLocGoBtn');

  // Mirrors tips.js's wellId (core/traversal.py's rc_to_well_id).
  function wellId(row, col) {
    return String.fromCharCode(65 + row) + (col + 1);
  }

  function renderLocGo() {
    const name = document.getElementById('moveLocSelect').value;
    locGoBtn.disabled = !name;
    locGoBtn.textContent = !name ? 'Go: pick a location'
      : pickedWell ? `Go to ${name} ${pickedWell}` : `Go to ${name}`;
  }

  function renderWells(loc) {
    const grid = document.getElementById('moveLocWells');
    const isPlate = !!loc && Number.isInteger(loc.num_row) && Number.isInteger(loc.num_col);
    grid.hidden = !isPlate;
    pickedWell = isPlate ? 'A1' : null;
    grid.replaceChildren();
    if (!isPlate) return;
    grid.style.gridTemplateColumns = `repeat(${loc.num_col}, 28px)`;
    grid.style.gridTemplateRows = `repeat(${loc.num_row}, 28px)`;
    for (let row = 0; row < loc.num_row; row++) {
      for (let col = 0; col < loc.num_col; col++) {
        const cell = document.createElement('div');
        cell.className = 'tip-cell';
        cell.title = wellId(row, col);
        cell.classList.toggle('selected', cell.title === pickedWell);
        cell.addEventListener('click', () => {
          pickedWell = cell.title;
          grid.querySelectorAll('.tip-cell').forEach(c =>
            c.classList.toggle('selected', c === cell));
          renderLocGo();
        });
        grid.appendChild(cell);
      }
    }
  }

  document.getElementById('moveLocSelect').addEventListener('change', e => {
    renderWells(locationsByName[e.target.value]);
    renderLocGo();
  });
  renderLocGo();

  locGoBtn.addEventListener('click', () => {
    if (running) return;
    const name = document.getElementById('moveLocSelect').value;
    if (!name) return;
    const body = { name_loc: name };
    if (pickedWell) body.well = pickedWell;
    postMove('/move_loc', body, document.getElementById('moveLocFeedback'));
  });

  // The tab always opens at the top, on Jog (issue #282).
  App.registerPage('move', {
    onShow: () => {
      showView('jog');
      document.getElementById('page-move').scrollTop = 0;
      loadLocations();
      loadPlates();
    },
  });
})();
