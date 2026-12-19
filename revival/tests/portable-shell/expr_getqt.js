(async () => {
  const vm = document.querySelector('#app').__vue__;
  try {
    if (typeof vm.getQtCatchData !== 'function') return JSON.stringify({err: 'no getQtCatchData', keys: Object.keys(vm).slice(0,50)});
    const r = await vm.getQtCatchData();
    return JSON.stringify({result: r, isFirstBoot: vm.$store.state.common.isFirstBoot});
  } catch (e) {
    return JSON.stringify({err: String(e)});
  }
})()
