(() => {
  const app = document.querySelector('#app');
  const txt = document.body.innerText;
  return JSON.stringify({
    href: location.href,
    text: txt,
    appChildren: app ? app.children.length : -1,
    loaders: document.querySelectorAll('.van-loading, .cx-loading, .system-reading').length,
    buttons: Array.from(document.querySelectorAll('button')).map(b => b.innerText.trim()).slice(0,20),
    imgs: Array.from(document.querySelectorAll('img')).map(i => i.getAttribute('src')).slice(0,10),
    html: app ? app.innerHTML.slice(0, 1500) : ''
  });
})()
