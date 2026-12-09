// Run in the page by capture_screenshot.py: measures what is on screen
// rather than judging it by eye. Returns plain JSON.
(limits) => {
  const shown = (el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const name = (el) => {
    const id = el.id ? `#${el.id}` : '';
    const cls = !id && typeof el.className === 'string' && el.className
      ? `.${el.className.trim().split(/\s+/)[0]}` : '';
    return `${el.tagName.toLowerCase()}${id}${cls}`;
  };
  const round = (n) => Math.round(n * 10) / 10;

  // Group identical findings: 192 tip cells are one finding, not 192.
  const tally = (items) => {
    const groups = new Map();
    items.forEach((item) => {
      const key = JSON.stringify(item);
      groups.set(key, (groups.get(key) || 0) + 1);
    });
    return [...groups].map(([key, count]) => ({ ...JSON.parse(key), count }));
  };

  const clickable = [...document.querySelectorAll(
    'button, select, input, a, summary, .tip-cell, .deck-tile, .deck-slot-content')]
    .filter((el) => shown(el) && !el.closest('.tips-legend'));
  const smallTargets = tally(clickable.map((el) => {
    const r = el.getBoundingClientRect();
    return { el: name(el), w: round(r.width), h: round(r.height) };
  }).filter((t) => t.w < limits.target || t.h < limits.target));

  // ── text: size, contrast, clipping ──────────────────────────────────
  const canvas = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const rgba = (value) => {
    canvas.clearRect(0, 0, 1, 1);
    canvas.fillStyle = value;
    canvas.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data;
    return [r, g, b, a / 255];
  };
  const over = (top, under) => under.map((v, i) => top[i] * top[3] + v * (1 - top[3]));
  const background = (el) => {
    const layers = [];
    for (let n = el; n; n = n.parentElement) layers.push(rgba(getComputedStyle(n).backgroundColor));
    return layers.reverse().reduce((under, layer) => over(layer, under), [0, 0, 0]);
  };
  const luminance = (rgb) => {
    const [r, g, b] = rgb.map((v) => {
      const s = v / 255;
      return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const contrast = (a, b) => {
    const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  };
  const opacity = (el) => {
    let o = 1;
    for (let n = el; n; n = n.parentElement) o *= Number(getComputedStyle(n).opacity);
    return o;
  };

  const textEls = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const el = walker.currentNode.parentElement;
    if (walker.currentNode.textContent.trim() && !['SCRIPT', 'STYLE', 'OPTION'].includes(el.tagName)
      && shown(el)) textEls.add(el);
  }
  const small = [];
  const faint = [];
  const clipped = [];
  textEls.forEach((el) => {
    const s = getComputedStyle(el);
    const px = parseFloat(s.fontSize);
    if (px < limits.text) small.push({ el: name(el), px: round(px) });
    // Disabled and locked controls too, though WCAG exempts them: a page
    // locked during a run must stay readable (#278).
    const bg = background(el);
    const color = rgba(s.color);
    const fg = over([color[0], color[1], color[2], color[3] * opacity(el)], bg);
    const ratio = contrast(fg, bg);
    const large = px >= 24 || (px >= 18.66 && Number(s.fontWeight) >= 700);
    if (ratio < (large ? 3 : 4.5)) faint.push({ el: name(el), ratio: round(ratio) });
    if (el.scrollWidth > el.clientWidth + 1 && s.overflowX !== 'visible' && el.clientWidth > 0) {
      clipped.push({ el: name(el), text: el.textContent.trim().slice(0, 40) });
    }
  });

  const page = document.querySelector('.page.active');
  const bottom = page.getBoundingClientRect().bottom;
  const belowFold = tally(clickable
    .filter((el) => page.contains(el) && el.getBoundingClientRect().top >= bottom)
    .map((el) => ({ el: name(el) })));
  return {
    devicePixelRatio,
    page: page.id,
    contentHeight: page.scrollHeight,
    viewHeight: page.clientHeight,
    horizontalOverflow: document.documentElement.scrollWidth > innerWidth
      || page.scrollWidth > page.clientWidth + 1,
    smallTargets,
    smallText: tally(small),
    lowContrast: tally(faint),
    clippedText: tally(clipped),
    belowFold,
  };
}
