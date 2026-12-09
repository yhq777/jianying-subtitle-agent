'use strict';
const $ = (id) => document.getElementById(id),
  set = (id, s) => ($(id).textContent = s),
  langs = ['zh', 'en'],
  labels = { zh: '中文', en: '英文', bi: '中英双语', source: '原声对照' };
let doc,
  ix = 0,
  dirty = false,
  url = '',
  stop = 0,
  visible = [],
  stats = [],
  rowButtons = [];
const row = () => doc.rows[ix],
  active = (k) => doc.tracks.includes(k) || doc.tracks.includes('bi');
const time = (t) =>
  [Math.floor(t / 3600000), Math.floor(t / 60000) % 60, Math.floor(t / 1000) % 60]
    .map((x) => String(x).padStart(2, '0'))
    .join(':') +
  ',' +
  String(t % 1000).padStart(3, '0');
let toast;
function msg(s, err = false) {
  clearTimeout(toast);
  set('msg', s);
  $('msg').hidden = !s;
  $('msg').classList.toggle('error', err);
  if (s)
    toast = setTimeout(
      () => {
        $('msg').hidden = true;
      },
      err ? 6000 : 3200,
    );
}
function cue(r, k) {
  return k === 'bi'
    ? (doc.profile.order === 'en-zh' ? ['en', 'zh'] : ['zh', 'en']).map((a) => r[a].trim()).join('\n')
    : r[k].trim();
}
const bundle = JSON.parse($('audioData').textContent);
let timeline = [],
  frame = 0;
function layout(r) {
  let problems = [];
  for (const k of langs)
    if (active(k)) {
      const lines = r[k].trim().split('\n'),
        lim = k === 'zh' ? doc.profile.maxZh : doc.profile.maxEn;
      if (lines.length > (doc.profile.maxLines || Infinity))
        problems.push(labels[k] + '超过 ' + doc.profile.maxLines + ' 行');
      if (lim && lines.some((x) => Array.from(x).length > lim))
        problems.push(labels[k] + '每行最多 ' + lim + ' 字符');
    }
  return problems;
}
function flags(r) {
  let issues = r.risk ? [r.risk] : r.plans?.length ? ['请回听后确定候选'] : [];
  for (let k of langs)
    if (active(k)) {
      let t = r[k].trim(),
        n = Array.from(t.replaceAll('\n', '')).length;
      if (!t) issues.push(labels[k] + '尚未填写');

      const norm = (s) => s.normalize('NFKC').toLowerCase().replace(/\s+/g, ' ');
      for (const term of r.terms || []) {
        const word = norm(term[k]),
          text = norm(t);
        if (term.status !== '确认' || !text.includes(word) || !t.replace(/\s+/g, ' ').includes(term[k]))
          issues.push('核对专名 ' + term.name);
        if (word.includes(' ') && text.includes(word.replaceAll(' ', '')))
          issues.push('恢复专名空格 ' + term[k]);
      }
      const numbers = (s) => norm(s).match(/\d+(?:[.,]\d+)*%?/g) || [];
      if (numbers(r.source).some((x) => !numbers(t).includes(x))) issues.push('核对数字和单位');
      if (k === 'zh' && (n * 1000) / (r.end - r.start) > 9) issues.push('中文阅读速度偏快');
      if (/待回听|待确认|待核|听不清|\[.*?\/.*?\]/.test(t)) issues.push('上屏稿含未决标记');
    }
  if (r.end - r.start > 7000) issues.push('停留超过 7 秒');
  if (r.end - r.start < 700) issues.push('停留不足 0.7 秒');
  return [...new Set([...issues, ...layout(r)])];
}
function invalid(r) {
  return langs.some(
    (k) => active(k) && (!r[k].trim() || /待回听|待确认|待核|听不清|\[.*?\/.*?\]|\n\s*\n/.test(r[k])),
  );
}
function check(d) {
  if (
    !d ||
    !Array.isArray(d.rows) ||
    !d.rows.length ||
    !d.profile ||
    !Array.isArray(d.tracks) ||
    !d.tracks.length ||
    d.tracks.some((k) => !Object.keys(labels).includes(k))
  )
    throw Error('请打开本工具的校对 JSON 或带时间码的 SRT。');
  let end = 0,
    ids = new Set();
  for (let r of d.rows) {
    if (
      ![r.start, r.end, r.id].every(Number.isSafeInteger) ||
      ids.has(r.id) ||
      r.start < end ||
      r.start >= r.end
    )
      throw Error('编号或时间异常，请先检查第 ' + r.id + ' 条。');
    end = r.end;
    ids.add(r.id);
    for (let k of ['zh', 'en', 'old', 'source', 'risk', 'why'])
      if (typeof r[k] !== 'string') throw Error('校对稿缺少字段 ' + k);
    r.done = r.done === true;
  }
  if (
    d.rows.some(
      (r) =>
        r.plans &&
        (!Array.isArray(r.plans) ||
          r.plans.some(
            (p) =>
              !p ||
              typeof p.when !== 'string' ||
              typeof p.action !== 'string' ||
              langs.some((k) => p[k] != null && typeof p[k] !== 'string'),
          )),
    )
  )
    throw Error('候选方案格式错误');
  for (const r of d.rows) {
    for (const k of ['evidence', 'terms', 'edits'])
      if (r[k] != null && !Array.isArray(r[k])) throw Error('核对依据格式不完整');
    if (r.terms?.some((x) => !x || typeof x.name !== 'string' || langs.some((k) => typeof x[k] !== 'string')))
      throw Error('专名信息不完整');
    if (
      r.edits?.some((x) => !x) ||
      r.evidence?.some(
        (x) =>
          !x ||
          !Number.isSafeInteger(x.start) ||
          (x.takes && (!Array.isArray(x.takes) || x.takes.some((t) => !t))),
      )
    )
      throw Error('核听记录格式不完整');
  }
  d.gaps ??= [];
  if (
    !Array.isArray(d.gaps) ||
    d.gaps.some(
      (g) => !Number.isSafeInteger(g.start) || !Number.isSafeInteger(g.end) || typeof g.text !== 'string',
    )
  )
    throw Error('漏句列表格式错误');
  return d;
}
function loadDoc(d, title) {
  check(d);
  doc = d;
  rowButtons = [];
  stats = d.rows.map(flags);
  ix =
    title === '虚构练习'
      ? Math.max(
          0,
          d.rows.findIndex((r) => r.id === 3),
        )
      : 0;
  dirty = false;
  $('search').value = '';
  $('filter').value = 'all';
  clearMedia();
  let t = $('track');
  t.replaceChildren();
  for (let k of d.tracks) t.add(new Option(labels[k], k));
  const method =
    d.models?.length === 2
      ? '双模型交叉识别'
      : d.models?.length === 1
        ? '单模型，未交叉复核'
        : '未附双听记录';
  projectTitle(d, title, method);
  set('mode', d.tracks.map((k) => labels[k]).join(' / '));
  $('gapBox').hidden = !d.gaps.length;
  set('gapSummary', '有 ' + d.gaps.length + ' 条原声未匹配，请交回 Agent 处理');
  $('gapRows').replaceChildren();
  for (const g of d.gaps) {
    let el = document.createElement('div'),
      b = document.createElement('button');
    b.textContent = '▶ ' + time(g.start);
    b.onclick = () => play(g);
    el.append(b, document.createTextNode(g.text));
    $('gapRows').append(el);
  }
  msg('');
  draw();
  restoreAudio();
}
const add = (parent, tag, content, cls = '') => {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = content;
  parent.append(node);
  return node;
};
function projectTitle(d, title, method) {
  const el = $('banner');
  el.replaceChildren();
  add(el, 'strong', title).title = title;
  add(el, 'span', d.phase, 'pill accent');
  for (const text of [d.mode, d.profile.style, method]) if (text) add(el, 'span', text);
  $('instructions').hidden = !d.instructions;
  set('instructions', d.instructions || '');
  const profile = d.profile;
  const limits = langs
    .filter(active)
    .map(
      (k) =>
        labels[k] +
        (profile[k === 'zh' ? 'maxZh' : 'maxEn']
          ? '每行最多 ' + profile[k === 'zh' ? 'maxZh' : 'maxEn'] + ' 字符'
          : ''),
    );
  if (profile.maxLines) limits.push('每种语言最多 ' + profile.maxLines + ' 行');
  set(
    'styleText',
    [limits.join('，'), profile.punctuation, profile.notes].filter(Boolean).join('\n') ||
      '本片未设置排版要求。',
  );
}
function refresh() {
  // Only the active row is editable. Retain other rows and their DOM nodes on long interviews.
  stats[ix] = flags(row());
  const n = doc.rows.length,
    done = doc.rows.filter((r) => r.done).length,
    risks = stats.filter((a, i) => a.length && !doc.rows[i].done).length;
  set('quantity', n);
  set('total', done + ' / ' + n + ' 已确认');
  const percent = Math.round((100 * done) / n);
  $('bar').style.width = (100 * done) / n + '%';
  $('bar').parentElement.setAttribute('aria-valuenow', percent);
  set('riskCount', risks);
  $('save').dataset.dirty = dirty ? 'yes' : 'no';
  rowButtons[ix] = null;
  const q = $('search').value.trim().toLowerCase(),
    f = $('filter').value;
  $('riskOnly').setAttribute('aria-pressed', f === 'risk');
  visible = [];
  const list = $('rows'),
    nodes = [];
  doc.rows.forEach((r, i) => {
    const issues = stats[i].join(' '),
      types = (r.evidence || []).map((e) => e.kind).join(' ');
    const named =
      r.terms?.length ||
      /专名|术语/.test(issues + types) ||
      Object.keys(doc.profile.glossary || {}).some((x) => r.source.toLowerCase().includes(x.toLowerCase()));
    const shown =
      (f === 'names' && named) ||
      (f === 'reply' && /插话|漏句|短回应/.test(issues + types)) ||
      (f === 'conflict' && /正反义|数字|now /.test(issues + types)) ||
      f === 'all' ||
      (f === 'risk' && stats[i].length && !r.done) ||
      (f === 'todo' && !r.done) ||
      (f === 'done' && r.done) ||
      (f === 'changed' && r.old && r.old !== (r.zh || r.en));
    if (
      !shown ||
      (q &&
        ![
          r.id,
          r.zh,
          r.en,
          r.old,
          r.source,
          r.alternate,
          r.risk,
          JSON.stringify(r.terms || []),
          time(r.start),
          '#' + r.id,
        ]
          .join(' ')
          .toLowerCase()
          .includes(q))
    )
      return;
    visible.push(i);
    let b = rowButtons[i];
    if (!b) {
      b = document.createElement('button');
      rowButtons[i] = b;
      const head = add(b, 'span', '', 'rowhead');
      add(head, 'b', '#' + String(r.id).padStart(2, '0'));
      add(head, 'time', time(r.start).slice(0, 8));
      add(
        head,
        'em',
        r.done ? '已确认' : stats[i].length ? '需复核' : '未确认',
        r.done ? 'ok' : stats[i].length ? 'warn' : '',
      );
      add(b, 'span', r.zh || r.en || r.source || '（未填写）', 'ellipsis');
      b.onclick = () => {
        ix = i;
        draw();
      };
    }
    if (i === ix) {
      b.className = 'active';
      b.setAttribute('aria-current', 'true');
    } else if (b.className) {
      b.className = '';
      b.removeAttribute('aria-current');
    }
    nodes.push(b);
  });
  if (!visible.length) {
    list.replaceChildren();
    add(list, 'p', '没有匹配的字幕。编辑区保留当前句，可清除筛选查看全部。', 'empty');
  } else if (
    nodes.length !== list.childElementCount ||
    nodes.some((b, i) => b !== rowButtons[ix] && b !== list.children[i])
  ) {
    list.replaceChildren(...nodes);
  } else {
    const index = visible.indexOf(ix);
    if (index !== -1 && nodes[index] !== list.children[index]) list.children[index].replaceWith(nodes[index]);
  }
  set('matched', q || f !== 'all' ? '匹配 ' + visible.length + ' / ' + n + ' 条' : '共 ' + n + ' 条字幕');
  $('clear').hidden = !q && f === 'all';
  $('prev').disabled = !visible.some((i) => i < ix);
  $('next').disabled = !visible.some((i) => i > ix);
  const sourceOnly = $('track').value === 'source';
  const reasons = [];
  if (doc.phase !== '全片') reasons.push('试排仅供确认风格');
  if (doc.gaps.length) reasons.push(doc.gaps.length + ' 处原声未匹配');
  if (doc.unmatchedOld?.length && !doc.oldGapsChecked) reasons.push('旧句映射待核对');
  if (risks) reasons.push(risks + ' 条待复核');
  if (doc.rows.some((r) => layout(r).length)) reasons.push('有字幕超长或超行');
  if (doc.rows.some(invalid)) reasons.push('有空译或未决标记');
  $('final').disabled = sourceOnly || reasons.length > 0;
  $('draft').disabled = sourceOnly;
  set('exportTrack', labels[$('track').value] + ' · UTF-8');
  set('scopeNote', q || f !== 'all' ? '筛选仅影响列表，导出包含全部 ' + n + ' 条。' : '');
  set(
    'note',
    sourceOnly
      ? '原声请使用项目中的 source.srt。'
      : reasons.length
        ? reasons.join('，') + '。可先导出建议稿。'
        : '已通过自动检查。导入剪映后请抽查同步和实际换行。',
  );
}
function showFlags() {
  const r = row(),
    issues = flags(r);
  for (const k of langs) {
    const sizes = r[k]
      .trim()
      .split('\n')
      .map((l) => Array.from(l).length);
    const lim = k === 'zh' ? doc.profile.maxZh : doc.profile.maxEn;
    const over = !!((lim && sizes.some((n) => n > lim)) || sizes.length > doc.profile.maxLines);
    set(k + 'Len', sizes.join(' / ') + ' 字符' + (lim ? ' · 每行 ≤ ' + lim : ''));
    $(k + 'Len').dataset.over = over;
    $(k).setAttribute('aria-invalid', over);
  }
  const lang = active('zh') ? 'zh' : active('en') ? 'en' : 'source';
  const seconds = (r.end - r.start) / 1000;
  const chars = Array.from(r[lang].trim().replaceAll('\n', '')).length;
  const cps = chars / seconds;
  set('duration', seconds.toFixed(2));
  add($('duration'), 'small', '秒');
  set('speedLabel', lang === 'source' ? '原声读速' : labels[lang] + '读速');
  set('speed', cps.toFixed(1));
  add($('speed'), 'small', '字符/秒');
  $('speed').style.color = lang === 'zh' && cps > 9 ? 'var(--caution)' : '';
  set('state', r.done ? '已确认' : issues.length ? '需复核' : '未确认');
  $('state').className = 'pill ' + (r.done ? 'good' : issues.length ? 'warn' : '');
  const box = $('risk');
  box.className = 'copytext ' + (r.done ? 'ok' : issues.length ? '' : 'neutral');
  box.textContent =
    (r.done ? '已人工确认。' : '') +
    (issues.length ? issues.join('\n') : r.done ? '' : '未发现自动标记的疑点，仍请核对原意。');
  set('confirmLabel', r.done ? '撤销确认' : '确认并继续');
  $('confirm').classList.toggle('primary', !r.done);
  for (const [i, b] of Array.from($('plans').querySelectorAll('button')).entries()) {
    b.setAttribute(
      'aria-pressed',
      langs.filter(active).every((k) => r[k] === r.plans[i][k]),
    );
  }
}
let rangeStart = 0,
  rangeEnd = 1;
function ruler() {
  const r = row(),
    span = Math.max(2000, r.end - r.start),
    rail = $('rail');
  rangeStart = Math.max(0, r.start - span);
  rangeEnd = Math.min(doc.rows.at(-1).end, r.end + span);
  const project = (t) => (100 * (t - rangeStart)) / (rangeEnd - rangeStart);
  rail.replaceChildren();
  for (const [i, x] of doc.rows.entries()) {
    if (x.end <= rangeStart || x.start >= rangeEnd) continue;
    const left = Math.max(0, project(x.start)),
      right = Math.min(100, project(x.end));
    const b = add(rail, 'button', right - left > 8 ? '#' + x.id : '');
    b.title = '第 ' + x.id + ' 条 · ' + time(x.start) + ' → ' + time(x.end);
    b.setAttribute('aria-label', '时间轴定位第 ' + x.id + ' 条');
    b.style.left = left + '%';
    b.style.width = right - left + '%';
    if (ix === i) b.setAttribute('aria-current', 'true');
    b.onclick = () => {
      if (!visible.includes(i)) clearFilter();
      ix = i;
      draw();
    };
  }
}
function screen(r, t) {
  set('clock', time(Math.max(0, Math.round(t))));
  set('cap', r ? cue(r, $('track').value) : '');
  $('needle').hidden = t < rangeStart || t > rangeEnd;
  $('needle').style.left = 100 * Math.max(0, Math.min(1, (t - rangeStart) / (rangeEnd - rangeStart))) + '%';
}
function evidence(r) {
  const facts = $('facts');
  facts.replaceChildren();
  function entry(label, content) {
    const block = add(facts, 'div', '', 'evidence');
    add(block, 'b', label);
    block.append(document.createTextNode(content));
  }
  for (const edit of r.edits || []) entry('原识别与重切依据', edit.original + '\n' + edit.why);
  if (r.alternate) entry('独立复核', r.alternate);
  for (const t of r.terms || [])
    entry(
      t.status + ' · ' + t.name,
      [t.zh, t.en].filter((s, i, a) => s && a.indexOf(s) === i).join(' / ') +
        (t.source ? '\n' + t.source : ''),
    );
  for (const e of r.evidence || []) {
    entry(
      time(e.start) + ' · ' + e.kind,
      '主识别　' + (e.primary || '未识别') + '\n复核　' + (e.secondary || '未识别'),
    );
    for (const [i, t] of (e.takes || []).entries()) entry('换窗 ' + (i + 1), t.text || '未识别');
  }
  $('factsBox').hidden = !facts.childElementCount;
  const plans = $('plans');
  plans.replaceChildren();
  for (const [i, p] of (r.plans || []).entries()) {
    const line = add(plans, 'div', ''),
      btn = add(line, 'button', '采用 ' + (i ? 'B' : 'A') + ' · ' + p.when);
    add(
      line,
      'p',
      langs
        .filter(active)
        .map((k) => p[k])
        .filter(Boolean)
        .join('\n'),
    );
    add(line, 'small', p.action);
    btn.onclick = () => {
      for (const k of langs)
        if (active(k) && p[k]) {
          r[k] = p[k];
          $(k).value = p[k];
        }
      $('player').pause();
      cancelAnimationFrame(frame);
      screen(r, r.start);
      r.done = false;
      dirty = true;
      showFlags();
      refresh();
      msg('已填入候选，请对照录音核实并手动确认。');
    };
  }
}
function draw() {
  const r = row();
  set('title', '第 ' + r.id + ' 条');
  set('stamp', time(r.start) + ' → ' + time(r.end));
  $('player').pause();
  cancelAnimationFrame(frame);
  stop = 0;
  ruler();
  screen(r, r.start);
  set('source', r.source);
  evidence(r);
  $('oldBox').hidden = !r.old;
  set('old', r.old);
  $('whyBox').hidden = !r.why;
  set('why', r.why);
  for (const k of langs) {
    $(k + 'Box').hidden = !active(k);
    $(k).value = r[k];
  }
  refresh();
  showFlags();
  const b = $('rows').querySelector('.active'),
    l = $('rows');
  if (b) {
    const y = b.getBoundingClientRect().top - l.getBoundingClientRect().top;
    if (y < 0 || y + b.offsetHeight > l.clientHeight) l.scrollTop += y - 30;
  }
  document.querySelector('.viewport').scrollTop = 0;
  document.querySelector('.details').scrollTop = 0;
}
function clearFilter() {
  $('search').value = '';
  $('filter').value = 'all';
}
function applyFilter() {
  refresh();
  if (visible.length && !visible.includes(ix)) {
    ix = visible[0];
    draw();
  }
}
$('riskOnly').onclick = () => {
  $('filter').value = $('filter').value === 'risk' ? 'all' : 'risk';
  applyFilter();
};
$('clear').onclick = () => {
  clearFilter();
  draw();
};
$('openHelp').onclick = () => $('manual').showModal();
document.addEventListener('keydown', (e) => {
  if (e.isComposing || e.repeat || document.querySelector('dialog[open]')) return;
  const key = e.key.toLowerCase();
  if ((e.metaKey || e.ctrlKey) && !e.shiftKey && ['s', 'enter'].includes(key)) {
    e.preventDefault();
    $(key === 's' ? 'save' : 'confirm').click();
  } else if (e.altKey && ['ArrowUp', 'ArrowDown'].includes(e.key)) {
    e.preventDefault();
    $(e.key === 'ArrowUp' ? 'prev' : 'next').click();
  }
});
function move(delta) {
  let next =
    delta > 0
      ? visible.find((i) => i > ix)
      : visible
          .slice()
          .reverse()
          .find((i) => i < ix);
  if (next !== undefined) {
    ix = next;
    draw();
  } else msg('已到当前列表边界，可以切换筛选条件。');
}
function restoreAudio() {
  if (!bundle.data || !doc.audioKey || doc.audioKey !== bundle.key) return;
  const v = $('player');
  timeline = bundle.timeline;
  set('playText', timeline.length ? '回听当前片段' : '回听前后 2 秒');
  const bytes = Uint8Array.from(atob(bundle.data), (c) => c.charCodeAt(0));
  url = URL.createObjectURL(new Blob([bytes], { type: 'audio/mpeg' }));
  v.src = url;
  v.hidden = false;
  v.className = '';
  set(
    'mediaName',
    timeline.length
      ? '已嵌入所选片段。点播放器连续听样片，字幕显示原片时间。'
      : '内置全片试听音频。点回听定位，请限制此文件的分发范围。',
  );
}
function sync() {
  const v = $('player'),
    m = v.currentTime * 1000;
  const group = timeline.find((t) => m >= t.offset && m < t.offset + t.b - t.a);
  const t = group ? group.a + m - group.offset : timeline.length ? timeline.at(-1).b : m;
  screen(
    doc.rows.find((r) => r.start <= t && r.end > t),
    t,
  );
  if (stop && m >= stop * 1000) {
    v.pause();
    stop = 0;
    return;
  }
  if (!v.paused) frame = requestAnimationFrame(sync);
}
$('player').onplay = () => {
  cancelAnimationFrame(frame);
  sync();
};
$('player').onseeked = () => {
  if ($('player').paused) sync();
};
function clearMedia() {
  timeline = [];
  set('playText', '回听前后 2 秒');
  cancelAnimationFrame(frame);
  $('player').onloadedmetadata = null;
  $('player').onerror = null;
  const v = $('player');
  v.pause();
  v.removeAttribute('src');
  v.load();
  v.hidden = true;
  stop = 0;
  if (url) URL.revokeObjectURL(url);
  url = '';
  $('media').value = '';
  set('mediaName', '未选择媒体。回听时请选择与字幕起点一致的本机音视频。');
}
function play(r) {
  const v = $('player');
  if (!url) return msg('请先选择同版音视频，文件只在本机打开。', true);
  const g = timeline.find((t) => r.start >= t.a && r.start < t.b);
  const from = g ? (g.offset + Math.max(0, r.start - g.a - 250)) / 1000 : Math.max(0, r.start / 1000 - 2);
  if (!Number.isFinite(v.duration) || from > v.duration)
    return msg('暂时不能定位。请核对媒体版本、时长和浏览器支持的格式。', true);
  v.currentTime = from;
  stop = g ? (g.offset + Math.min(g.b, r.end + 250) - g.a) / 1000 : r.end / 1000 + 2;
  v.playbackRate = +$('rate').value;
  v.play().catch(() => msg('播放失败，请尝试 WAV、MP3 或 H.264 MP4。', true));
}
$('media').onchange = (e) => {
  const f = e.target.files[0];
  if (!f) return;
  clearMedia();
  url = URL.createObjectURL(f);
  let v = $('player');
  v.src = url;
  v.hidden = false;
  v.className = f.type.startsWith('video') ? 'video' : '';
  set('mediaName', f.name);
  msg('');
  v.onloadedmetadata = () => {
    if (v.duration + 0.3 < doc.rows.at(-1).end / 1000) msg('媒体比字幕短，请确认是同一剪辑版本。', true);
  };
  v.onerror = () => {
    if (url) msg('浏览器无法播放此编码，请先转为 WAV 或 MP4。', true);
  };
};
$('player').ontimeupdate = () => {
  if (stop && $('player').currentTime >= stop) {
    $('player').pause();
    stop = 0;
  }
};
$('rate').onchange = () => ($('player').playbackRate = +$('rate').value);
$('play').onclick = () => play(row());
$('prev').onclick = () => move(-1);
$('next').onclick = () => move(1);
for (let k of langs)
  $(k).oninput = () => {
    row()[k] = $(k).value;
    $('player').pause();
    cancelAnimationFrame(frame);
    screen(row(), row().start);
    row().done = false;
    dirty = true;
    showFlags();
    refresh();
    msg('');
  };
$('confirm').onclick = () => {
  let r = row();
  if (!r.done && layout(r).length) return msg(layout(r).join('，'), true);
  if (!r.done && invalid(r)) return msg('请先填入已核实的字幕，移除待回听标记和空行。', true);
  r.done = !r.done;
  dirty = true;
  const now = r.done;
  refresh();
  if (now) {
    const target =
      visible.find((i) => i > ix && !doc.rows[i].done) ??
      (visible.includes(ix) ? undefined : visible.find((i) => !doc.rows[i].done));
    if (target !== undefined) ix = target;
  } else if (!visible.includes(ix) && visible.length) ix = visible[0];
  draw();
  msg(now ? '已确认，离开前记得保存进度。' : '已撤销确认。');
};
for (const id of ['filter', 'search']) $(id).oninput = applyFilter;
$('track').onchange = () => {
  refresh();
  screen(row(), row().start);
};
function download(content, filename, type) {
  const u = URL.createObjectURL(new Blob([content], { type })),
    a = document.createElement('a');
  a.href = u;
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(u), 30000);
  msg('已请求下载 ' + filename + '，请在浏览器下载列表核对。');
}
function exportSrt(isFinal) {
  let k = $('track').value;
  if (k === 'source' || (isFinal && $('final').disabled)) return;
  let lines = [];
  for (let r of doc.rows) {
    if (langs.some((l) => (k === l || k === 'bi') && !r[l].trim()) || /\n\s*\n/.test(cue(r, k)))
      return msg('第 ' + r.id + ' 条缺文字或含空行，请先修正。', true);
    lines.push(r.id + '\n' + time(r.start) + ' --> ' + time(r.end) + '\n' + cue(r, k));
  }
  download(
    '\ufeff' + (lines.join('\n\n') + '\n').replace(/\r?\n/g, '\r\n'),
    (isFinal ? '定稿_' : '建议稿_') + labels[k] + '.srt',
    'text/plain;charset=utf-8',
  );
}
$('draft').onclick = () => exportSrt(false);
$('final').onclick = () => exportSrt(true);
$('save').onclick = () => {
  download(JSON.stringify(doc, null, 2), '字幕校对进度.json', 'application/json');
  dirty = false;
  $('save').dataset.dirty = 'no';
};
function fromSrt(text, language) {
  const ms = (t) => t.split(/[:,.]/).reduce((n, v, i) => n + Number(v) * [3600000, 60000, 1000, 1][i], 0);
  let rows = text
    .trim()
    .split(/\n[ \t]*\n+/)
    .map((block, i) => {
      const a = block.split('\n'),
        m = a[1]?.match(/^(\d{2,}:[0-5]\d:[0-5]\d[,.]\d{3})\s*-->\s*(\d{2,}:[0-5]\d:[0-5]\d[,.]\d{3})$/);
      if (!m || !/^\d+$/.test(a[0]) || a.length < 3)
        throw Error('第 ' + (i + 1) + ' 条缺编号、时间码或正文。');
      let t = a.slice(2).join('\n').trim();
      return {
        id: +a[0],
        start: ms(m[1]),
        end: ms(m[2]),
        old: t,
        source: '仅载入现有字幕，原声请听同版媒体',
        zh: '',
        en: '',
        [language]: t,
        why: '',
        risk: '',
        done: false,
        refs: [],
      };
    });
  return {
    version: 1,
    mode: '单轨改字',
    phase: '全片',
    profile: { style: '原时间轴', maxZh: 16, maxEn: 46 },
    tracks: [language],
    rows,
    gaps: [],
  };
}
function replaceOK() {
  return !dirty || confirm('当前修改尚未保存。确定放弃并打开其他文件吗？');
}
$('load').onchange = async (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f || !replaceOK()) return;
  try {
    let s = new TextDecoder('utf-8', { fatal: true }).decode(await f.arrayBuffer()).replace(/\r\n?/g, '\n');
    let d;
    if (/\.srt$/i.test(f.name)) {
      const dialog = $('language');
      set('srtName', f.name);
      dialog.returnValue = '';
      const k = await new Promise((resolve) => {
        dialog.onclose = () => resolve(dialog.returnValue);
        dialog.showModal();
      });
      if (!langs.includes(k)) return;
      d = fromSrt(s, k);
    } else d = JSON.parse(s);
    loadDoc(d, f.name);
  } catch (err) {
    msg('打开失败。' + err.message, true);
  }
};
function seed() {
  loadDoc(
    JSON.parse($('seed').textContent),
    $('demo').textContent.includes('练习') ? '虚构练习' : '随附校对稿',
  );
}
$('demo').onclick = () => {
  if (replaceOK()) seed();
};
window.onbeforeunload = (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = '';
  }
};
seed();
