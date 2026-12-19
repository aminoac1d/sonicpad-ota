(() => {
  const out = Array.from(document.querySelectorAll('[class*=btn],button,[class*=Preheat],[class*=preheat]'))
    .map(e => ({tag: e.tagName, cls: String(e.className), txt: (e.innerText || '').slice(0, 50)}));
  return JSON.stringify({href: location.href, elements: out.slice(0, 40)});
})()
