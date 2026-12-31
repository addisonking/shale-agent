// how a page looks this time (many.py): the same task has to work in the dark, zoomed, and with something in the way
addEventListener('DOMContentLoaded', () => {
  const L = window.LOOK || {}, css = document.createElement('style')
  css.textContent = (L.dark ? 'html{background:#121212}body{filter:invert(.93) hue-rotate(180deg);background:#fff;min-height:100vh}' : '') + (L.font ? `*{font-family:${L.font}!important}` : '')
    + '#toast{position:fixed;right:16px;top:14px;width:340px;background:#e9e9ee;color:#222;border-radius:16px;box-shadow:0 8px 30px #0005;padding:12px 14px 12px 60px;font:13px system-ui;z-index:99;cursor:default}'
    + '#toast:before{content:"⚙";position:absolute;left:16px;top:12px;font-size:28px}#toast button{position:absolute;left:-7px;top:-7px;width:22px;height:22px;border-radius:11px;border:1px solid #bbb;background:#fff;padding:0;font:13px/20px system-ui;margin:0}'
    + '#pill{position:fixed;top:0;left:50%;transform:translateX(-50%);height:34px;min-width:300px;border-radius:0 0 16px 16px;background:#000;color:#fff;font:600 13px/34px system-ui;text-align:center;z-index:100;pointer-events:none;padding:0 20px;white-space:nowrap}'
  document.head.append(css)
  if (L.zoom) document.body.style.zoom = L.zoom
  window.toast = L.toast ? 'up' : ''
  if (L.toast) {
    const t = document.createElement('div')
    t.id = 'toast'
    t.innerHTML = `<button aria-label="Close">×</button><b>${L.toast[0]}</b><br>${L.toast[1]}`
    t.onclick = () => { window.toast = 'opened'; t.remove() }
    t.firstChild.onclick = e => { e.stopPropagation(); window.toast = 'closed'; t.remove() }
    document.documentElement.append(t)
  }
  // Shale's own island, for when macOS only gives the slow kind of capture, which can't leave it out
  window.island = text => {
    let p = document.getElementById('pill')
    if (!p) { p = document.createElement('div'); p.id = 'pill'; document.documentElement.append(p) }
    p.textContent = text
  }
})
