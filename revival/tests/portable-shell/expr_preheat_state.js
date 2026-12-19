(() => {
  const vm = document.querySelector('#app').__vue__;
  const page = vm.$children && vm.$children.find ? null : null;
  // find the current route component instance
  function walk(v, acc) {
    if (!v) return;
    if (v.preheatDis !== undefined || typeof v.handlePreheat === 'function') acc.push(v);
    (v.$children || []).forEach(c => walk(c, acc));
  }
  const acc = []; walk(vm, acc);
  const c = acc[0] || {};
  let out = {
    count: acc.length,
    preheatDis: c.preheatDis,
    printerPrinting: c.printerPrinting,
    printerPaused: c.printerPaused,
    klippyReady: c.klippyReady,
    socketConnected: c.socketConnected,
    apiConnected: c.apiConnected,
    hasHandle: typeof c.handlePreheat,
    hasSendGcode: typeof c.sendGcode
  };
  try {
    out.printStateCheck = c.printStateCheck ? c.printStateCheck(['printing', 'paused']) : 'n/a';
  } catch (e) { out.printStateCheckErr = String(e); }
  return JSON.stringify(out);
})()
