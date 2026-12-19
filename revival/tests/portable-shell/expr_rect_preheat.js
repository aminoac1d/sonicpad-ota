(() => {
  const els = Array.from(document.querySelectorAll('.operate-btn')).filter(e => (e.innerText || '').trim() === 'Preheating');
  if (!els.length) return null;
  const el = els[0];
  const r = el.getBoundingClientRect();
  return {x: r.left + r.width / 2, y: r.top + r.height / 2};
})()
