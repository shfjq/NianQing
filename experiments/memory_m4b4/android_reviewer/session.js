// Android-only session and handoff. The frozen V2 functions above own scoring.
function native(method,...args) {
  const reply = JSON.parse(Reviewer[method](...args));
  if (reply.error) throw Error(reply.error);
  return reply;
}
function save() {
  try {
    if (blocked) throw Error('请回到首页重新读取，当前页已停止写入。');
    revision = native('saveDraft', state.reviewer, revision, JSON.stringify(envelope())).revision;
    $('saveStatus').textContent = '已保存在这台手机。';
    return true;
  } catch (err) {
    blocked = true;
    $('saveStatus').textContent = '未能保存本步。' + err.message;
    return false;
  }
}
function home() {
  native('closeSession');
  $('review').hidden = true;
  $('start').hidden = false;
  $('reviewer').readOnly = false;
  $('status').textContent = 'Android 开发测试版 1.0.0-test2 · 自然中文开发组 V2 · 12 题';
  for (const id of ['scene','task','history','finish','cases','stepLinks']) $(id).replaceChildren();
  state.reviewer = ''; state.answers = {}; state.reviewed = {};
  blocked = false;
  window.scrollTo(0,0);
}
function open(mode) {
  const reviewer = $('reviewer').value.trim();
  if (!REVIEWER.test(reviewer)) { $('status').textContent='请填写协调者分配的有效编号。'; return; }
  try {
    const row = native('openSession',reviewer,mode==='new');
    const draft = row.draft ? checkDraft(JSON.parse(row.draft)) : {
      version:VERSION,sourceSeal:PACK.seal,reviewer,caseIndex:0,stepIndex:0,answers:{},reviewed:{}
    };
    if (draft.reviewer !== reviewer) throw Error('存档编号不符。');
    applyDraft(draft);
    revision = row.revision; blocked = false;
    $('start').hidden = true; $('review').hidden = false;
    $('status').textContent = '开发组 V2 · 编号 ' + reviewer;
    render({focus:true});
    $('saveStatus').textContent = '已保存在这台手机。';
    if (mode === 'overview' || mode === 'export') showFinish();
  } catch (err) { $('status').textContent=err.message; }
}
try {
  source = readSource();
  cases = source.cases.map(item => ({...item,steps:stepsFor(item)}));
  home();
  $('reviewer').value = native('lastReviewer').id;
} catch { $('status').textContent = '无法核验材料或读取本机存档。请联系协调者。'; throw Error('Initialization failed'); }
$('begin').onclick=()=>open('new');
$('resume').onclick=()=>open('continue');
$('overview').onclick=()=>open('overview');
$('exportHome').onclick=()=>open('export');
$('home').onclick=home;
$('task').addEventListener('input',update);
$('next').onclick=advance;
$('back').onclick=()=>{
  if (state.stepIndex) goto(state.caseIndex,state.stepIndex-1);
  else if (state.caseIndex) goto(state.caseIndex-1,cases[state.caseIndex-1].steps.length-1);
};
$('check').onclick=showFinish;
$('review').addEventListener('click',event=>{
  const button=event.target.closest('button');
  if (!button) return;
  if (button.dataset.case !== undefined) {
    const i=Number(button.dataset.case), step=missing(cases[i]);
    goto(i,step>=0 ? step : cases[i].steps.length-1);
  }
  if (button.dataset.step !== undefined) goto(Number(button.dataset.summaryCase ?? state.caseIndex),Number(button.dataset.step));
  if (button.dataset.export && $('attest')?.checked) {
    try {
      if (blocked || !save()) throw Error('请先解决进度保存问题。');
      const [annotations,queries]=outputTables();
      native('offerExport',state.reviewer,revision,JSON.stringify(envelope()),annotations,queries);
    } catch(err) { $('saveStatus').textContent=err.message; }
  }
});
$('finish').addEventListener('change',event=>{
  if (event.target.id==='attest') $('finish').querySelector('[data-export]').disabled=!event.target.checked;
});
window.reviewBack=()=>{if ($('review').hidden) return false; home(); return true;};
})();
