(() => {
  const vm = document.querySelector('#app').__vue__;
  const s = vm.$store.state;
  return JSON.stringify({
    href: location.href,
    socket: s.socket,
    klippyReady: vm.klippyReady,
    klippyConnectStatus: vm.klipperConnectStatus,
    socketConnected: vm.socketConnected,
    apiConnected: vm.apiConnected,
    printerState: s.printer.printer && s.printer.printer.print_stats && s.printer.printer.print_stats.state,
    infoState: s.printer.printer && s.printer.printer.info && s.printer.printer.info.state
  });
})()
