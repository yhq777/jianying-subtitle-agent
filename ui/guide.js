for (const b of document.querySelectorAll('.prompt button'))
  b.onclick = async () => {
    const s = b.nextElementSibling;
    try {
      await navigator.clipboard.writeText(s.innerText);
      b.textContent = '已复制';
    } catch {
      let r = document.createRange();
      r.selectNodeContents(s);
      let selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(r);
      b.textContent = '已选中，请复制';
    }
    setTimeout(() => (b.textContent = '复制话术'), 2400);
  };

const links = [...document.querySelectorAll('nav a')];
function highlight() {
  const last = window.scrollY + innerHeight >= document.documentElement.scrollHeight - 3;
  let active = links[0];
  for (const a of links)
    if (last || document.querySelector(a.hash).getBoundingClientRect().top <= 95) active = a;
  for (const a of links)
    if (a === active) a.setAttribute('aria-current', 'location');
    else a.removeAttribute('aria-current');
}
window.addEventListener('scroll', highlight, { passive: true });
window.addEventListener('resize', highlight);
highlight();
