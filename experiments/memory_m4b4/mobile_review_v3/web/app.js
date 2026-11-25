import {pack, reviewerPattern, reviewContract} from './contract.js';
import {openStore, readDraft, commitDraft} from './store.js';

const $ = id => document.getElementById(id);
const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'})[c]);
const empty = () => ({choice: '', note: '', refs: [], noEvidence: false, confirmedAt: ''});
const current = () => pack.questions[state.index];
const contract = () => reviewContract(state);
let db, state, revision, storageError, lastWrite, resultFile, view = 0;
const embedded = /MicroMessenger/i.test(navigator.userAgent) ? '微信'
  : /\bQQ\/|QQTheme\/|\bV1_AND_SQ/i.test(navigator.userAgent) ? 'QQ' : '';
if (embedded) {
  $('embedded').hidden = false;
  $('embedded').textContent = '你正在' + embedded + '中打开。建议先点右上角菜单，选「在浏览器打开」或 Safari。已经填写过请先下载进度备份。';
}

async function setupOffline() {
  const status = $('offline');
  if (!window.isSecureContext || !('serviceWorker' in navigator)) {
    status.textContent = '当前浏览器无法保存离线页面。请用系统浏览器打开原 HTTPS 网址。';
    return;
  }
  try {
    const registration = await navigator.serviceWorker.register('./sw.js', {scope:'./'});
    const ready = () => { status.textContent = '已备好离线页面。下次可用同一浏览器打开此网址。'; };
    if (registration.active?.state === 'activated') ready();
    else {
      const worker = registration.installing || registration.waiting || registration.active;
      if (worker) worker.addEventListener('statechange', () => {
        if (worker.state === 'activated') ready();
        if (worker.state === 'redundant') status.textContent = '离线准备失败。可联网答题，稍后重新打开此网址。';
      });
      navigator.serviceWorker.ready.then(ready);
    }
  } catch { status.textContent = '这次未能备好离线页面。可联网答题，离开前请备份。'; }
}
setupOffline();

function save() {
  if (storageError) return Promise.resolve(false);
  const snapshotVersion = ++revision;
  $('saved').textContent = '正在保存…';
  lastWrite = commitDraft(db, state, snapshotVersion - 1).then(() => {
    if (snapshotVersion === revision && !storageError) $('saved').textContent = '已保存在此浏览器';
    return !storageError;
  }).catch(error => {
    storageError = error.message || '保存失败。请下载进度备份。';
    $('saved').textContent = storageError;
    $('tools').open = true;
    return false;
  });
  return lastWrite;
}

$('entry').onsubmit = async event => {
  event.preventDefault();
  const id = $('reviewer').value.trim();
  if (!reviewerPattern.test(id)) {
    $('entryStatus').textContent = '请填写试用编号，可用文字、数字、点、下划线或短横线。';
    return;
  }
  $('begin').disabled = true;
  try {
    db ||= await openStore();
    const previous = await readDraft(db, id);
    const rules = reviewContract(null);
    if (previous && (previous.draft?.participant !== id || !Number.isSafeInteger(previous.revision) || previous.revision < 1)) throw Error();
    state = previous ? rules.validateDraft(previous.draft) : {...rules.blank(), participant:id};
    revision = previous?.revision || 0;
    storageError = '';
    if (!previous && !(await save())) throw Error();
    $('saved').textContent = '已保存在此浏览器';
    $('activeNumber').textContent = '当前编号 · ' + id;
    $('entryStatus').textContent = $('toolStatus').textContent = '';
    $('tools').open = false;
    $('intro').hidden = true;
    $('review').hidden = false;
    render();
  } catch {
    $('entryStatus').textContent = '无法安全读取或保存这个编号。请确认浏览器允许网站保存数据，或在普通窗口导入之前的备份。';
  } finally { $('begin').disabled = false; }
};

function progress() {
  const count = contract().completed().length;
  $('step').textContent = '第 ' + (state.index + 1) + ' / 12 题 · 已确认 ' + count + ' 题';
  $('progress').value = count;
}
function focusTop(id) {
  $(id).focus({preventScroll:true});
  window.scrollTo(0, 0);
}
function render() {
  view++;
  resultFile = null;
  const q = current(), a = state.answers[q.id] || empty();
  const rules = contract();
  const history = q.history.map(([date, who, where, text], i) =>
    '<li><small>留言 ' + (i+1) + ' · ' + esc(date) + ' · ' + esc(who) + ' · ' + esc(where) + '</small><p class="bubble">' + esc(text) + '</p></li>').join('');
  const options = q.choices.map(([code, label]) =>
    '<label class="choice"><input type="radio" name="choice" value="' + code + '" ' + (a.choice === code ? 'checked' : '') + '>' + esc(label) + '</label>').join('');
  const refs = q.history.map(([date, who], i) =>
    '<label class="choice"><input type="checkbox" name="ref" value="' + i + '" ' + (a.refs.includes(rules.evidenceId(q,i)) ? 'checked' : '') + '>留言 ' + (i+1) + ' · ' + esc(who) + ' · ' + esc(date) + '</label>').join('');
  $('question').innerHTML = '<h2 id="topic" tabindex="-1">' + esc(q.where) + '</h2><p>' + esc(q.scene)
    + '</p><h3 id="history" tabindex="-1">以前的留言</h3><ol class="history">' + history
    + '</ol><h3>' + esc(q.who) + '现在问念晴</h3><p class="bubble">' + esc(q.message)
    + '</p><h3>念晴准备回复</h3><p class="bubble reply">' + esc(q.reply)
    + '</p><fieldset><legend>' + esc(q.ask) + '</legend>' + options
    + '</fieldset><fieldset><legend>哪条留言让你这样想？</legend><a href="#history">回看以前的留言</a>' + refs
    + '<label class="choice"><input type="checkbox" id="none" ' + (a.noEvidence ? 'checked' : '') + '>没有能帮我判断的留言</label></fieldset>'
    + '<div id="reason"><label for="note">用一句话说说你的想法</label><textarea id="note" rows="2" maxlength="1200">' + esc(a.note)
    + '</textarea></div><p id="error" class="notice" role="alert"></p><nav class="actions">'
    + (state.index ? '<button id="prev">上一题</button>' : '') + '<button id="next" class="primary">'
    + (state.index === 11 ? '确认并检查结果' : '确认，进入下一题') + '</button></nav>';
  $('reason').hidden = !(q.why || a.noEvidence || a.choice === 'unknown' || a.note);
  $('summary').hidden = true;
  $('question').hidden = false;
  progress();
  focusTop('topic');
}
function collect() {
  const q = current(), root = $('question');
  return {
    choice:root.querySelector('[name=choice]:checked')?.value || '',
    refs:Array.from(root.querySelectorAll('[name=ref]:checked'), el => contract().evidenceId(q,Number(el.value))),
    noEvidence:$('none').checked, note:$('note').value, confirmedAt:'',
  };
}
$('question').oninput = event => {
  if (event.target.id === 'none' && event.target.checked) {
    $('question').querySelectorAll('[name=ref]').forEach(el => { el.checked = false; });
  }
  if (event.target.name === 'ref' && event.target.checked) $('none').checked = false;
  const a = collect();
  state.answers[current().id] = a;
  $('reason').hidden = !(current().why || a.noEvidence || a.choice === 'unknown' || a.note);
  $('error').textContent = '';
  progress();
  save();
};
function go(i) { state.index = i; save(); render(); }
$('question').onclick = event => {
  if (event.target.id === 'prev') { go(state.index-1); return; }
  if (event.target.id !== 'next') return;
  const q = current(), a = collect();
  const error = contract().recordError(q,a);
  if (error || storageError) { $('error').textContent = error || storageError; return; }
  a.confirmedAt = state.answers[q.id]?.confirmedAt || new Date().toISOString();
  state.answers[q.id] = a;
  if (state.index < 11) go(state.index+1);
  else { save(); summary(); }
};

function download(name, blob) {
  const link = document.createElement('a');
  const url = URL.createObjectURL(blob);
  link.href = url; link.download = name;
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url),60000);
}
function json(value) { return JSON.stringify(value,null,2); }
$('backup').onclick = () => {
  download('试用进度备份-' + state.participant + '.json',new Blob([json(state)], {type:'application/json'}));
  $('toolStatus').textContent = '请到浏览器的下载或「文件」里查看。换到系统浏览器前，先确认文件已保存。';
};
$('import').onclick = () => $('restore').click();
$('restore').onchange = async event => {
  const file = event.target.files[0], owner = state;
  try {
    if (!file) return;
    if (file.size > 256000) throw Error('文件过大，请选之前下载的进度备份。');
    const raw = await file.text();
    if (owner !== state) return;
    const next = contract().validateDraft(JSON.parse(raw));
    if (next.participant !== state.participant) throw Error('备份的编号与当前编号不同。请先退出，输入备份所属的编号。');
    if (storageError || (lastWrite && !(await lastWrite))) throw Error('请重新打开页面后再导入。');
    if (owner !== state) return;
    if (Object.keys(state.answers).length && !confirm('用这份备份替换当前编号已保存的进度吗？')) return;
    // Publish imported UI state only after the transaction succeeds.
    const panel = $('review');
    const controls = Array.from(panel.querySelectorAll('button:not(:disabled), input:not(:disabled), textarea:not(:disabled)'));
    controls.forEach(control => { control.disabled = true; });
    panel.inert = true;
    try {
      await commitDraft(db,next,revision);
    } finally {
      panel.inert = false;
      controls.forEach(control => { control.disabled = false; });
    }
    revision++;
    state = next;
    render();
    $('toolStatus').textContent = '备份已导入，可以继续答题。';
  } catch (error) {
    $('toolStatus').textContent = error instanceof SyntaxError ? '文件无法读取，请选择进度备份。' : error.message;
  } finally { $('restore').value = ''; }
};
$('switchId').onclick = async () => {
  if (lastWrite) await lastWrite;
  if (storageError && !confirm('尚有未保存的修改。已下载备份并退出吗？')) return;
  state = null;
  lastWrite = resultFile = null;
  view++;
  $('review').hidden = true;
  $('question').replaceChildren(); $('summary').replaceChildren();
  $('intro').hidden = false; $('reviewer').value = ''; $('reviewer').focus();
};

async function summary() {
  const page = ++view;
  resultFile = null;
  $('question').hidden = true;
  $('summary').hidden = false;
  const rules = contract(), rows = rules.completed();
  progress();
  const buttons = pack.questions.map((q,i) => {
    const status = rows.some(([row]) => row.id === q.id) ? '已确认' : '待确认';
    return '<li><button data-at="' + i + '">第 ' + (i+1) + ' 题 · ' + esc(q.where) + ' · ' + status + '</button></li>';
  }).join('');
  const complete = rows.length === pack.questions.length;
  $('summary').innerHTML = '<h2 id="sumTitle" tabindex="-1">' + (complete ? '十二题都已确认' : '已确认 ' + rows.length + ' / 12 题')
    + '</h2><p>' + (complete ? '请把结果包交给安排试用的人。你可以先回看，再修改。' : '点题目可以继续或修改。中途离开可以在下方下载进度备份。')
    + '</p><div id="handoff" class="actions"></div><p id="sendStatus" role="status"></p><ul>' + buttons + '</ul>';
  focusTop('sumTitle');
  if (!complete) return;
  try {
    if (lastWrite && !(await lastWrite)) throw Error();
    if (page !== view) return;
    if (storageError) throw Error();
    const [annotations,queries] = rules.csvRows(rows);
    const zip = new JSZip();
    zip.file('annotations.csv',annotations);
    zip.file('query_reviews.csv',queries);
    zip.file('试用进度备份.json',json(state));
    zip.file('逐题试用记录.json',json(rules.trace(rows)));
    const blob = await zip.generateAsync({type:'blob',compression:'STORE',mimeType:'application/zip'});
    if (page !== view) return;
    const name = '念晴试用结果-' + state.participant + '.zip';
    resultFile = {name,blob};
    let shareable = false;
    try {
      if (navigator.share && navigator.canShare && typeof File === 'function') {
        resultFile.file = new File([blob],name,{type:'application/zip'});
        shareable = navigator.canShare({files:[resultFile.file]});
      }
    } catch { /* A WebView may expose an incomplete Web Share API. */ }
    $('handoff').innerHTML = (shareable ? '<button id="share" class="primary">分享结果包</button>' : '')
      + '<button id="getZip"' + (shareable ? '' : ' class="primary"') + '>下载结果包</button>';
    $('sendStatus').textContent = '也可以下载后，在微信、QQ 或邮件中手动选择这个 ZIP 文件，私下发给安排试用的人。';
  } catch {
    if (page === view) $('sendStatus').textContent = '结果包暂未生成。请先下载进度备份，重新打开后再试。';
  }
}
$('overview').onclick = summary;
$('summary').onclick = async event => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.dataset.at !== undefined) { go(Number(button.dataset.at)); return; }
  if (!resultFile) return;
  if (button.id === 'getZip') download(resultFile.name,resultFile.blob);
  if (button.id === 'share') {
    // Use the original tap's activation. The ZIP is already prepared.
    const page = view;
    try {
      await navigator.share({files:[resultFile.file]});
      if (page === view) $('sendStatus').textContent = '请到所选应用里核对文件是否已发出。';
    } catch (e) {
      if (page === view) $('sendStatus').textContent = e.name === 'AbortError'
        ? '已取消分享，结果包仍可下载。' : '当前浏览器无法分享此文件。请下载后手动发送，或先备份，再用系统浏览器打开。';
    }
  }
};
