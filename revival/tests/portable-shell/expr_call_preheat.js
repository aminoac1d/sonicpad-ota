(() => {
  const vm = document.querySelector('#app').__vue__;
  function walk(v, acc) {
    if (!v) return;
    if (typeof v.handlePreheat === 'function') acc.push(v);
    (v.$children || []).forEach(c => walk(c, acc));
  }
  const acc = []; walk(vm, acc);
  const c = acc[0];
  if (!c || !c.preHeatList || !c.preHeatList.length) return JSON.stringify({err: 'no preHeatList', has: !!(c && c.preHeatList)});
  try {
    c.handlePreheat(c.preHeatList[0]);
    return JSON.stringify({called: true, item: c.preHeatList[0]});
  } catch (e) {
    return JSON.stringify({called: false, err: String(e)});
  }
})()
