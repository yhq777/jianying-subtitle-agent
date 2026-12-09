'use strict';
const $ = (id) => document.getElementById(id);
const data = JSON.parse($('versions').textContent);
const fmt = (ms) =>
  [Math.floor(ms / 3600000), Math.floor(ms / 60000) % 60, Math.floor(ms / 1000) % 60]
    .map((i) => String(i).padStart(2, '0'))
    .join(':') +
  ',' +
  String(ms % 1000).padStart(3, '0');
// Split only at real cue boundaries, without altering either input track.
function align(rows) {
  const edges = [...new Set(rows.flatMap((track) => track.flatMap((r) => [r.start, r.end])))].sort(
    (a, b) => a - b,
  );
  const pos = [0, 0],
    result = [];
  for (let i = 0; i < edges.length - 1; i++) {
    const start = edges[i],
      end = edges[i + 1];
    const pair = rows.map((track, j) => {
      while (track[pos[j]]?.end <= start) pos[j]++;
      const r = track[pos[j]];
      return r && r.start <= start ? r : null;
    });
    if (pair.some(Boolean)) result.push({ start, end, pair });
  }
  return result;
}
function add(parent, tag, content = '') {
  const n = document.createElement(tag);
  n.textContent = content;
  parent.append(n);
  return n;
}
function init(d) {
  $('empty').hidden = true;
  $('comparison').hidden = false;
  const v = $('sound'),
    list = $('pairs'),
    sections = align(d.rows),
    out = [$('oldText'), $('newText')];
  let last = null,
    stop = 0,
    active = null,
    animation;
  $('oldName').textContent = d.names[0];
  $('newName').textContent = d.names[1];
  for (const [key, n] of Object.entries(d.stats[0])) {
    const tr = add($('values'), 'tr');
    add(tr, 'th', key);
    add(tr, 'td', n);
    add(tr, 'td', d.stats[1][key]);
  }
  $('showStats').onclick = () => {
    $('stats').hidden = !$('stats').hidden;
    $('showStats').setAttribute('aria-expanded', !$('stats').hidden);
    if (!$('stats').hidden) window.scrollTo(0, 0);
  };
  v.src = URL.createObjectURL(
    new Blob([Uint8Array.from(atob(d.sound), (x) => x.charCodeAt(0))], { type: 'audio/mpeg' }),
  );
  function listen(s) {
    if (!s) return;
    last = s;
    v.currentTime = Math.max(0, s.start / 1000 - 2);
    stop = s.end / 1000 + 2;
    v.playbackRate = +$('rate').value;
    v.play().catch(() => ($('info').textContent = '请检查音频和浏览器播放权限。'));
  }
  $('again').onclick = () => listen(last || sections.find((x) => !x.el.hidden));
  $('rate').onchange = () => (v.playbackRate = +$('rate').value);
  const frag = document.createDocumentFragment();
  for (const s of sections) {
    const b = add(frag, 'button');
    b.className = 'grid';
    s.el = b;
    b.onclick = () => listen(s);
    const t = add(b, 'time');
    add(t, 'small', fmt(s.start));
    add(t, 'small', '→ ' + fmt(s.end));
    for (const r of s.pair) {
      const span = add(b, 'span');
      if (r) {
        add(span, 'small', '#' + r.id);
        span.append(document.createTextNode(r.text));
      } else {
        span.className = 'missing';
        span.textContent = '此处无字幕';
      }
    }
  }
  list.append(frag);
  const empty = add(list, 'p', '没有匹配时段。请调整搜索词或显示范围。');
  function filter() {
    const query = $('q').value.trim().toLowerCase(),
      scope = $('range').value;
    let count = 0;
    for (const s of sections) {
      const [a, b] = s.pair;
      s.el.hidden =
        (scope === 'diff' && a?.text === b?.text) ||
        (scope === 'missing' && !!a && !!b) ||
        !s.el.textContent.toLowerCase().includes(query);
      if (!s.el.hidden) count++;
    }
    $('count').textContent = count + ' / ' + sections.length + ' 个时段';
    empty.hidden = count > 0;
    if (last?.el.hidden) last = null;
    $('again').disabled = count === 0;
  }
  $('q').oninput = filter;
  $('range').onchange = filter;
  filter();
  function sync() {
    const t = v.currentTime * 1000;
    let lo = 0,
      hi = sections.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (sections[mid].end <= t) lo = mid + 1;
      else hi = mid;
    }
    const current = sections[lo]?.start <= t ? sections[lo] : null;
    if (active !== current || out[0].textContent === '') {
      active?.el.classList.remove('on');
      current?.el.classList.add('on');
      active = current;
      out.forEach((node, i) => (node.textContent = current?.pair[i]?.text || '（空档）'));
    }
    if (stop && v.currentTime >= stop) {
      stop = 0;
      v.pause();
    }
  }
  function tick() {
    sync();
    if (!v.paused) animation = requestAnimationFrame(tick);
  }
  v.onplay = () => {
    cancelAnimationFrame(animation);
    tick();
  };
  v.ontimeupdate = sync;
  v.onseeked = sync;
  sync();
}
if (data) init(data);
else $('showStats').disabled = true;
