(() => {
  const el = document.querySelector('#app');
  const vm = el && el.__vue__;
  if (!vm) return JSON.stringify({vue: false});
  return JSON.stringify({
    vue: true,
    isFirstBoot: vm.$store && vm.$store.state.common.isFirstBoot,
    route: vm.$route && vm.$route.fullPath,
    language: vm.$store && vm.$store.state.common.language,
    theme: vm.$store && vm.$store.state.common.theme,
    keys: vm.$store ? Object.keys(vm.$store.state.common).slice(0, 40) : []
  });
})()
