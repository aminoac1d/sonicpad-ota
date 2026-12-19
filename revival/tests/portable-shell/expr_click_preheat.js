(() => {
  const els = Array.from(document.querySelectorAll('.operate-btn')).filter(e => (e.innerText || '').trim() === 'Preheating');
  if (!els.length) return JSON.stringify({clicked: false});
  els[0].click();
  return JSON.stringify({clicked: true, count: els.length});
})()
