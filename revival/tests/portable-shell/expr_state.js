(() => {
  const vm = document.querySelector('#app').__vue__;
  const s = vm && vm.$store ? vm.$store.state : {};
  const out = { route: vm && vm.$route.fullPath };
  try { out.socket = JSON.parse(JSON.stringify(s.socket || {})); } catch(e) { out.socket = String(e); }
  try { out.server = JSON.parse(JSON.stringify(s.server || {})); } catch(e) {}
  try { out.printer = { klippy: s.printer && s.printer.info && s.printer.info.state, state: s.printer && s.printer.printer_state }; } catch(e) {}
  try { out.apiConfig = s.config && s.config.apiConfig; out.hostConfig = s.config && s.config.hostConfig; } catch(e) {}
  try { out.hasSocket = !!(vm && vm.$socket); out.socketUrl = vm && vm.$socket && vm.$socket.url; } catch(e) {}
  return JSON.stringify(out).slice(0, 4000);
})()
