(() => {
  const vm = document.querySelector('#app').__vue__;
  const c = vm.$store.state.config || {};
  return JSON.stringify({
    apiConfig: c.apiConfig,
    apiUrl: c.apiUrl,
    socketUrl: c.socketUrl,
    hostEndpoints: c.hostConfig && c.hostConfig.endpoints,
    socket: { url: vm.$socket && vm.$socket.url, connected: vm.$socket && vm.$socket.connection && vm.$socket.connection.readyState },
    auth: vm.$store.state.auth,
    socketState: vm.$store.state.socket,
    serverInfo: vm.$store.state.server && vm.$store.state.server.info,
    printer: vm.$store.state.printer && vm.$store.state.printer
  }).slice(0, 3000);
})()
