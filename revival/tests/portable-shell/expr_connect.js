(async () => {
  const vm = document.querySelector('#app').__vue__;
  const out = {};
  out.hasQtModule = !!(vm && vm.$qtModule);
  if (vm && vm.$qtModule) {
    try {
      const r = await vm.$qtModule.connect({method: 'getStorage'});
      out.r = r;
      out.type = typeof r;
      out.keys = r && typeof r === 'object' ? Object.keys(r) : null;
      out.code = r && r.code;
      out.codeType = typeof (r && r.code);
      out.data = r && r.data;
    } catch (e) { out.err = String(e); }
  }
  return JSON.stringify(out);
})()
