// Display preferences, per panel, in Settings -> Display (issue #293):
//   - Layout: touch (default) or desktop, as `html.desktop-mode`, which
//     style-desktop.css keys on.
//   - Theme: light (default: glare and blue shift on nick's panel, #295)
//     or dark, as `html.theme-dark`, which style.css's tokens key on.
// Each is saved to localStorage so it survives reloads.
//
// Loaded in <head>, so the classes are on <html> before first paint: no
// flash on load. Storage can be unavailable (private window, blocked site
// data); the defaults then apply every load.
(() => {
  const root = document.documentElement;
  const PREFS = [
    // [storage key, html class, saved value that sets it, button, label,
    //  label text when off, label text when on]
    ['ap-layout', 'desktop-mode', 'desktop', 'layoutToggleBtn', 'layoutToggleLabel', 'Desktop', 'Touch'],
    ['ap-theme', 'theme-dark', 'dark', 'themeToggleBtn', 'themeToggleLabel', 'dark', 'light'],
  ];

  function load(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }

  function save(key, value) {
    try { localStorage.setItem(key, value); } catch (e) { /* not remembered */ }
  }

  // Apply saved preferences immediately (before paint).
  PREFS.forEach(([key, cls, on]) => root.classList.toggle(cls, load(key) === on));

  // Wire up the Settings buttons once the DOM is ready. Each label names
  // the setting a tap switches to.
  document.addEventListener('DOMContentLoaded', () => {
    PREFS.forEach(([key, cls, on, btnId, labelId, offText, onText]) => {
      const btn = document.getElementById(btnId);
      const label = document.getElementById(labelId);
      if (!btn || !label) return;
      const sync = () => { label.textContent = root.classList.contains(cls) ? onText : offText; };
      sync();
      btn.addEventListener('click', () => {
        const enabled = root.classList.toggle(cls);
        save(key, enabled ? on : 'off');
        sync();
      });
    });
  });
})();
