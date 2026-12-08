// Tips page (issue #17): per-box tip-inventory grid, reset button,
// tap-to-toggle. A second renderer of `TipBoxManager.describe`'s payload
// (the same data `cli/report_tables.py`'s `build_tipbox_map` renders as
// ASCII) -- no tip logic lives here beyond turning that payload into a grid
// and turning a tap back into a `config.set_tips` call.
// One box at a time behind a row of box tabs (issue #280); locked but
// readable during a run, refusals shown on the box's card (issue #281).
(() => {
  let running = false;
  let boxes = null; // null until the first load
  let selected = null;
  // box name -> the last refusal's message, shown on that box's card until
  // its next action succeeds (a reload re-renders the card).
  const errors = {};

  // ── well-id math (mirrors core/traversal.py's rc_to_well_id: zero-based
  // row/col in, single-letter-row "A1"-style id out) ──────────────────────
  function wellId(row, col) {
    return String.fromCharCode(65 + row) + (col + 1);
  }

  // ── data loading ─────────────────────────────────────────────────────
  async function loadTips() {
    const container = document.getElementById('tipboxList');
    try {
      const res = await fetch('/tips');
      const result = await res.json();
      if (!result.ok) {
        container.innerHTML = '<div class="tips-empty"></div>';
        container.firstChild.textContent = result.message || 'Failed to load tip boxes';
        return;
      }
      boxes = result.data.boxes || [];
      render();
    } catch (e) {
      container.innerHTML = '<div class="tips-empty">Failed to load tip boxes</div>';
    }
  }

  function render() {
    const container = document.getElementById('tipboxList');
    document.getElementById('tipsLockNote').classList.toggle('active', running);
    if (boxes === null) return;
    if (!boxes.length) {
      container.innerHTML = '<div class="tips-empty">No tipboxes are loaded.</div>';
      return;
    }
    if (!boxes.some(b => b.name === selected)) selected = boxes[0].name;
    const tabs = document.createElement('div');
    tabs.className = 'tipbox-tabs';
    tabs.setAttribute('role', 'tablist');
    boxes.forEach(box => {
      const tab = document.createElement('button');
      tab.className = 'btn btn-toggle tipbox-tab';
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-selected', String(box.name === selected));
      tab.classList.toggle('active', box.name === selected);
      const name = document.createElement('span');
      name.className = 'tipbox-tab-name';
      name.textContent = box.name;
      const left = document.createElement('span');
      left.className = 'tipbox-tab-left';
      left.textContent = box.enabled === false ? 'disabled' : `${box.remaining} left`;
      tab.append(name, left);
      tab.addEventListener('click', () => { selected = box.name; render(); });
      tabs.appendChild(tab);
    });
    container.replaceChildren(tabs, renderBox(boxes.find(b => b.name === selected)));
  }

  function renderBox(box) {
    // A disabled box (not on the deck, Scott's dd331b7) keeps its state but
    // supplies no tips, so its grid is hidden until it's enabled again.
    const enabled = box.enabled !== false;
    const card = document.createElement('div');
    card.className = 'card tipbox-card';
    card.classList.toggle('tipbox-disabled', !enabled);
    card.dataset.box = box.name;

    const header = document.createElement('div');
    header.className = 'tipbox-header';
    header.innerHTML = `
      <span class="tipbox-name"></span>
      <span class="tipbox-count"></span>
      <span class="tipbox-spacer"></span>
    `;
    header.querySelector('.tipbox-name').textContent = box.name;
    header.querySelector('.tipbox-count').textContent = enabled
      ? `${box.remaining}/${box.capacity} available`
      : 'disabled';
    if (enabled) {
      const resetBtn = document.createElement('button');
      resetBtn.className = 'btn btn-secondary tipbox-reset-btn';
      resetBtn.textContent = 'Reloaded';
      resetBtn.disabled = running;
      App.confirmTap(resetBtn, {
        question: `Mark ${box.name} full?`, yes: 'Yes', no: 'Cancel',
        onYes: () => resetBox(box.name),
      });
      header.appendChild(resetBtn);
    }
    const toggleBtn = document.createElement('button');
    toggleBtn.className = `btn btn-secondary tipbox-toggle-btn ${enabled ? 'tipbox-toggle-disable' : 'tipbox-toggle-enable'}`;
    toggleBtn.textContent = enabled ? 'Disable' : 'Enable';
    toggleBtn.disabled = running;
    toggleBtn.addEventListener('click', () => toggleBox(box.name, enabled));
    header.appendChild(toggleBtn);
    card.appendChild(header);

    const error = document.createElement('div');
    error.className = 'tipbox-error';
    error.setAttribute('role', 'alert');
    error.textContent = errors[box.name] || '';
    error.hidden = !errors[box.name];
    card.appendChild(error);
    if (!enabled) return card;

    const grid = document.createElement('div');
    grid.className = 'tipbox-grid';
    // Cells grow toward the 52 px touch target where the width allows
    // (issue #280), never past it, and never wider than the card.
    grid.style.gridTemplateColumns = `repeat(${box.num_col}, minmax(0, 52px))`;

    const eligible = new Set(box.eligible || []);
    for (let row = 0; row < box.num_row; row++) {
      for (let col = 0; col < box.num_col; col++) {
        const index = row * box.num_col + col;
        const cell = document.createElement('button');
        cell.className = 'tip-cell';
        cell.dataset.index = String(index);
        const id = wellId(row, col);
        if (!eligible.has(index)) {
          cell.classList.add('masked');
          cell.disabled = true;
          cell.setAttribute('aria-label', `${id} not usable`);
        } else {
          // Shape, not colour, carries the state (issue #290): available a
          // filled dot, used a "u" (a tip put back in its slot, #15, not
          // handed out again until tapped available), empty an outline.
          const used = box.slots && box.slots[index] === 'used';
          if (box.present[index]) cell.classList.add('present');
          if (used) { cell.classList.add('used'); cell.textContent = 'u'; }
          const state = used ? 'used' : box.present[index] ? 'available' : 'empty';
          cell.setAttribute('aria-label', `${id} ${state}`);
          if (index === box.next_index) cell.classList.add('next');
          cell.disabled = running;
          cell.addEventListener('click', () => toggleCell(box, index, cell));
        }
        grid.appendChild(cell);
      }
    }
    card.appendChild(grid);
    return card;
  }

  // ── toggle math: pure, no DOM/fetch -- given a box's current present/
  // eligible state and the toggled index, the new present array and the
  // full consumed-well-id list `set_tips` needs (issue #17's Q2: it
  // replaces a box's whole state, so every toggle resends the box's full
  // current consumed set restricted to eligible positions; masked-out
  // positions are never listed either way). ──────────────────────────────
  function computeToggle(box, index) {
    const present = box.present.slice();
    present[index] = !present[index];

    const eligible = new Set(box.eligible || []);
    const consumedRanges = [];
    for (let i = 0; i < present.length; i++) {
      if (eligible.has(i) && !present[i]) {
        const row = Math.floor(i / box.num_col);
        const col = i % box.num_col;
        consumedRanges.push(wellId(row, col));
      }
    }
    return { present, consumedRanges };
  }

  // POST `body` to `url`; record a refusal's reason for `name`'s card (or
  // clear it on success), then reload. Returns whether it was accepted.
  async function post(name, url, body) {
    let ok = false;
    try {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const result = await res.json().catch(() => ({}));
      ok = res.ok && result.ok !== false;
      if (ok) delete errors[name];
      else errors[name] = result.message || result.detail || `Refused (${res.status})`;
    } catch (e) {
      errors[name] = 'No answer from the kiosk service';
    }
    // Refetch so remaining/capacity/next_well (server-computed) and any
    // change from a concurrent client are reflected, not just this cell.
    loadTips();
    return ok;
  }

  // ── mutations: thin DOM+fetch adapter around computeToggle -- immediate
  // auto-save per tap, not a batched "Apply" (issue #17's Q2). ──────────
  async function toggleCell(box, index, cell) {
    const wasPresent = box.present[index];
    const { present, consumedRanges } = computeToggle(box, index);
    box.present = present; // optimistic update
    cell.classList.toggle('present', box.present[index]);
    cell.classList.add('pending');
    const ok = await post(box.name, '/tips/set',
      { name: box.name, ranges: consumedRanges, available: false });
    if (!ok) box.present[index] = wasPresent; // revert on failure
  }

  function toggleBox(name, enabled) {
    return post(name, enabled ? '/tips/disable' : '/tips/enable', { name });
  }

  function resetBox(name) {
    return post(name, '/tips/reset', { name });
  }

  App.onStatus(data => {
    const now = App.isRunActive(data.status);
    if (now === running) return;
    running = now;
    render();
  });

  App.registerPage('tips', { onShow: loadTips });
})();
