new Promise(resolve => {
  const h = (v) => {
    window.qtModule.webMsgEvent.disconnect(h);
    resolve(JSON.stringify({
      typeof_v: typeof v,
      isString: typeof v === 'string',
      v: v,
      keys: v && typeof v === 'object' ? Object.keys(v) : null,
      code: v && v.code,
      codeType: typeof (v && v.code),
      data: v && v.data
    }));
  };
  window.qtModule.webMsgEvent.connect(h);
  window.qtModule.onJsonMsg({method: 'getStorage'});
});
