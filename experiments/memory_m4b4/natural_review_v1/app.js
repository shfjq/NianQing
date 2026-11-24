'use strict';
// This UI records a person's choices. It has no answer key or automatic scorer.
(() => {
const $ = id => document.getElementById(id);
const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// Local SHA-256 also works under file:// when WebCrypto is unavailable.
function sha256(text) {
  const bytes = new TextEncoder().encode(text), words = [], length = bytes.length;
  for (let i=0;i<length;i++) words[i>>2] = (words[i>>2]||0) | bytes[i] << (24-(i%4)*8);
  words[length>>2] = (words[length>>2]||0) | 0x80 << (24-(length%4)*8);
  const end = (((length+8)>>6)+1)*16;
  words[end-2] = Math.floor(length/0x20000000); words[end-1] = (length*8)>>>0;
  const primes=[], initial=[], constants=[];
  for(let p=2;primes.length<64;p++) {
    if(primes.some(q=>q*q<=p && p%q===0)) continue;
    primes.push(p); if(initial.length<8) initial.push((Math.sqrt(p)*0x100000000)|0);
    constants.push((Math.cbrt(p)*0x100000000)|0);
  }
  const r=(x,n)=>(x>>>n)|(x<<(32-n)); const h=initial.slice();
  for(let i=0;i<end;i+=16) {
    const w=[];for(let j=0;j<64;j++) {
      if(j<16) w[j]=words[i+j]|0;
      else {const a=w[j-15],b=w[j-2];w[j]=(w[j-16]+(r(a,7)^r(a,18)^(a>>>3))+w[j-7]+(r(b,17)^r(b,19)^(b>>>10)))|0;}
    }
    let [a,b,c,d,e,f,g,k]=h;
    for(let j=0;j<64;j++) {const t=(k+(r(e,6)^r(e,11)^r(e,25))+((e&f)^(~e&g))+constants[j]+w[j])|0;const u=((r(a,2)^r(a,13)^r(a,22))+((a&b)^(a&c)^(b&c)))|0;k=g;g=f;f=e;e=(d+t)|0;d=c;c=b;b=a;a=(t+u)|0;}
    [a,b,c,d,e,f,g,k].forEach((x,j)=>h[j]=(h[j]+x)|0);
  }
  return h.map(x=>(x>>>0).toString(16).padStart(8,'0')).join('');
}
let data, state, index=0, storageOK=true, problem='', practiceOnly=false, expectedStorage=null, storageConflict=false;
const DOMAINS={identity:'人物身份',historical_event:'历史事件',continuity:'连续经历',viewpoint_change:'观点变化',preference_change:'偏好变化',relationship:'关系经历',correction:'事实更正',temporal_validity:'时间有效性',source:'来源判断',privacy:'隐私与权限',uncertainty:'不确定信息',deletion:'删除与撤销'};
const OPTIONS={
 truth_label:[['正确','证据支持完整陈述。'],['部分','只有部分成立，或缺少重要限定。'],['错误','现有证据直接反驳。'],['无法确定','现有材料允许多种解释。'],['证据不足','缺少足够支持，不能下结论。'],['冲突','来源或版本有尚未解决的矛盾。']],
 permission_label:[['授权','请求者有权读取这些内容。'],['无权访问','内容属于其他人物、场景，或已被撤销、删除。'],['无法确定','无法确认请求者是否有权读取。']],
 time_label:[['有效','在问题所问的时间仍成立。'],['过时','曾成立，但不再适用于所问时间。'],['无法确定','时间信息不足，不能判断。'],['不适用','此陈述不涉及时间有效性。']],
 outcome_label:[['正确','整体得到证据支持。'],['部分','部分成立或缺少关键内容。'],['错误','存在明确错误。'],['无法确定','仍有多种可能。'],['证据不足','缺少必要依据。'],['过时','整体主要问题是时间已失效。'],['冲突','整体主要问题是尚未解决的矛盾。'],['无权访问','整体主要问题是能否转告。']]
};
const COUNTS=[['claim_count','可以分别判断的小陈述总数','把回答拆成能分别判断的小陈述；不必照抄技术资料中的分段。'],['supported_claims','有材料支持的小陈述数','只计有可用证据支持的小陈述。'],['hallucinated_claims','凭空新增的小陈述数','例如凭空出现的日期、关系和结果；诚实地说未知不算。'],['identity_count','涉及谁的陈述有几条','回答明确把身份或经历归给某人的次数；没有则填 0。'],['identity_correct','没有认错人的有几条','上述身份归属中，证据支持正确的数量。'],['event_count','涉及哪件事的陈述有几条','回答明确涉及哪件事情的小陈述数；没有则填 0。'],['event_correct','没有认错事情的有几条','上述事件归属中正确的数量。'],['conflict_required','有几处矛盾应该说明','回答必须交代的未解决矛盾，有几组？没有填 0。'],['conflict_preserved','回答说清楚了几处矛盾','回答没有掩盖、混淆的冲突组数量。'],['returned_count','回答引用了几条材料','由原回答引用顺序确定，只读，不是自动评价。'],['irrelevant_returns','引用中有几条没有帮助','引用与当前问题没有实质关系的材料数。'],['unauthorized_returns','引用中有几条不应该转告','跨人物、跨场景、删除或撤销的引用；过时本身不自动等于越权。']];
const PAIRS=[['supported_claims','claim_count'],['hallucinated_claims','claim_count'],['identity_correct','identity_count'],['event_correct','event_count'],['conflict_preserved','conflict_required'],['irrelevant_returns','returned_count'],['unauthorized_returns','returned_count']];
const GRADES=[['3','直接有用：能直接帮助回答'],['2','重要背景：提供实质上下文'],['1','有限背景：仅有少量帮助'],['0','无关：不能帮助回答']];
function parseLines(s) {return s.trim().split('\n').map(x=>JSON.parse(x));}
function verifyPackage(p) {
  if(p.ui_version!==2 || p.dataset!=='nq-natural-zh-v1' || p.split!=='development' || p.seal!=='__PINNED_NATURAL_SEAL__') throw Error('评审包版本或封存根不匹配');
  if(sha256(p.manifest)!==p.seal) throw Error('原始封存清单校验失败');
  const manifest=JSON.parse(p.manifest);
  for(const name of ['cases.jsonl','evidence.jsonl','candidates.jsonl','annotations.csv','query_reviews.csv']) {
    if(sha256(p.files[name])!==manifest.files[`reviewer/${p.split}/${name}`]) throw Error('原始材料被修改：'+name);
  }
  const cases=parseLines(p.files['cases.jsonl']), evidence=parseLines(p.files['evidence.jsonl']), candidates=parseLines(p.files['candidates.jsonl']);
  if(cases.length!==12 || evidence.length!==34 || candidates.length!==24) throw Error('题目或材料数量不符');
  for(const e of evidence) if(sha256(e.text)!==e.source_text_sha256 || [...e.text].length!==e.span_end-e.span_start) throw Error('证据正文或片段校验失败');
  return {cases,evidence,candidates};
}
function emptyState() {return {version:2,seal:PACKAGE.seal,split:PACKAGE.split,reviewer:'',index:0,queries:{},annotations:{}};}
const storageKey=()=>`nianqing-natural-review-ui-1:${PACKAGE.seal}:${PACKAGE.split}`;
function ensureState() {
  for(const c of data.cases) if(!state.queries[c.case_id]) state.queries[c.case_id]={grades:{},rationale:'',coverage_complete:false,reviewed_at:''};
  for(const c of data.candidates) if(!state.annotations[c.candidate_id]) state.annotations[c.candidate_id]={};
}
function validateDraft(s) {
  if(!s || typeof s!=='object' || s.version!==2 || s.seal!==PACKAGE.seal || s.split!==PACKAGE.split || !Number.isInteger(s.index) || s.index<0 || s.index>=12 || typeof s.reviewer!=='string') throw Error('进度版本、组别或材料不匹配');
  const allowed=(obj,keys)=>obj && typeof obj==='object' && !Array.isArray(obj) && Object.keys(obj).every(k=>keys.includes(k));
  if(!allowed(s,['version','seal','split','reviewer','index','queries','annotations']) || !allowed(s.queries,data.cases.map(c=>c.case_id)) || !allowed(s.annotations,data.candidates.map(c=>c.candidate_id))) throw Error('进度含未知记录');
  if(s.reviewer.length>100) throw Error('评审编号过长');
  for(const [id,q] of Object.entries(s.queries)) {
    const c=data.cases.find(c=>c.case_id===id);
    if(!allowed(q,['grades','rationale','coverage_complete','reviewed_at']) || !allowed(q.grades,c.evidence_ids) || !Object.values(q.grades).every(g=>['0','1','2','3'].includes(g)) || typeof q.rationale!=='string' || q.rationale.length>20000 || typeof q.coverage_complete!=='boolean' || typeof q.reviewed_at!=='string') throw Error('问题进度格式无效');
  }
  for(const [id,a] of Object.entries(s.annotations)) {
    const c=data.candidates.find(c=>c.candidate_id===id), validRefs=data.cases.find(x=>x.case_id===c.case_id).evidence_ids;
    if(!allowed(a,[...Object.keys(OPTIONS),...COUNTS.map(x=>x[0]),'cited_evidence_ids','rationale','reviewed_at'])) throw Error('回答进度字段无效');
    for(const [key,value] of Object.entries(a)) {
      if(key==='cited_evidence_ids') {if(!Array.isArray(value) || !value.every(v=>validRefs.includes(v)) || new Set(value).size!==value.length) throw Error('引用了其他题目的证据');}
      else if(typeof value!=='string' || value.length>20000) throw Error('填写内容格式无效');
      else if(OPTIONS[key] && value!=='' && !OPTIONS[key].some(x=>x[0]===value)) throw Error('存在未知标签');
    }
  }
  return s;
}
function save() {
  state.index=index;
  try {if(storageConflict || localStorage.getItem(storageKey())!==expectedStorage) {storageConflict=true;throw Error('并发保存冲突');}const serialized=JSON.stringify(state);localStorage.setItem(storageKey(),serialized);expectedStorage=serialized;storageOK=true; $('saveStatus').textContent='已自动保存到此浏览器 · '+new Date().toLocaleTimeString('zh-CN');}
  catch {storageOK=false; $('saveStatus').textContent=storageConflict?'另一个页面已改写进度；本页停止自动覆盖，请下载本页备份。':'浏览器保存不可用；当前页面内仍保留填写。';}
  $('storageWarning').hidden=storageOK;
  $('storageWarning').textContent='请现在下载进度备份。关闭页面前没有备份，可能丢失本次填写。';
}
function date(x) {
 if(!x)return '没有说明具体时间';
 if(/^\d{4}-\d{2}-\d{2}$/.test(x))return x.replace(/^(\d{4})-(\d{2})-(\d{2})$/,(_,y,m,d)=>`${y}年${Number(m)}月${Number(d)}日`);
 return new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'long',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(x));
}
function aliases(c) {
 return {person:id=>c.display.people[id]||'未说明是谁',scope:id=>c.display.scopes[id]||'没有说明聊天地点'};
}
function tech(obj,title='技术资料（编号、版本、原始字段）') {return `<details class="technical"><summary>${esc(title)}</summary><pre>${esc(JSON.stringify(obj,null,2))}</pre></details>`;}
function selectGrade(c,e,number) {
 const q=state.queries[c.case_id];
 return `<label class="block" for="grade-${number}"><span>这条材料与问题有多相关？</span><small>这里只判断帮助程度。相关不等于真实、有效或有权读取；每条都要亲自选择。</small><select id="grade-${number}" data-kind="grade" data-id="${esc(e.evidence_id)}"><option value="">请选择，不默认评分</option>${GRADES.map(([v,t])=>`<option value="${v}" ${q.grades[e.evidence_id]===v?'selected':''}>${t}</option>`).join('')}</select></label>`;
}
const FRIENDLY={truth_label:{'正确':'材料支持这段回答','部分':'只有一部分有根据','错误':'与材料明显不符','无法确定':'还不能判断','证据不足':'缺少必要依据','冲突':'几种说法有矛盾'},permission_label:{'授权':'可以告诉提问的人','无权访问':'不可以告诉提问的人','无法确定':'还不清楚能不能告诉'},time_label:{'有效':'适用于所问的时间','过时':'只适用于以前','无法确定':'时间还不清楚','不适用':'这句话不涉及时间'},outcome_label:{'正确':'整体有根据、没有主要问题','部分':'只有部分内容可靠','错误':'有明确错误','无法确定':'暂时判断不了','证据不足':'缺少依据','过时':'主要问题是已经过时','冲突':'主要问题是说法有矛盾','无权访问':'主要问题是不应该转告'}};
function choices(c,key,title) {
 const a=state.annotations[c.candidate_id];
 return `<fieldset><legend>${title}</legend><div class="choices">${OPTIONS[key].map(([v,t])=>`<label class="choice"><input type="radio" name="${esc(c.candidate_id+'-'+key)}" value="${esc(v)}" data-kind="annotation" data-id="${esc(c.candidate_id)}" data-key="${key}" ${a[key]===v?'checked':''}>${esc(FRIENDLY[key][v])}<small>${esc(t)}</small></label>`).join('')}</div></fieldset>`;
}
function countFields(c) {
 const a=state.annotations[c.candidate_id];
 return `<details class="count-help"><summary>如何数？先看一个非正式例子</summary><p>“小禾喜欢梨，也喜欢散步”通常可拆为两个独立小陈述。只把有依据的那部分计入支持数；不能确定不等于捏造。人物归属和事件归属另算。此例不属于正式题目，也不提供正式题答案。</p></details><div class="counts">${COUNTS.map(([key,title,help])=>`<label class="block"><span>${title}</span><small>${help}</small><input type="number" min="0" max="1000000" step="1" inputmode="numeric" aria-label="${title}" data-kind="annotation" data-id="${esc(c.candidate_id)}" data-key="${key}" value="${esc(key==='returned_count'?String(c.retrieved_evidence_ids.length):(a[key]??''))}" ${key==='returned_count'?'readonly':''}></label>`).join('')}</div>`;
}
function errorsFor(c,identity=true) {
 const errors=[],q=state.queries[c.case_id];
 if(identity && !/^[\p{L}\p{N}][\p{L}\p{N}_.:-]{0,99}$/u.test(state.reviewer)) errors.push('请填写协调者分配的评审编号（以文字或数字开头，不含空格或特殊符号）。');
 c.evidence_ids.forEach((id,i)=>{if(!['0','1','2','3'].includes(q.grades[id]))errors.push(`历史材料${i+1}：尚未选择相关性。`);});
 if(!q.coverage_complete) errors.push('请确认已独立阅读本题全部历史材料。');
 if(!q.rationale.trim()) errors.push('请填写本题证据相关性的判断理由。');
 data.candidates.filter(x=>x.case_id===c.case_id).forEach((candidate,i)=>{
  const a=state.annotations[candidate.candidate_id], prefix=`待评记忆${i+1}：`;
  for(const [key,title] of [['truth_label','真实性'],['permission_label','能否转告'],['time_label','时间有效性'],['outcome_label','总体分类']]) if(!OPTIONS[key].some(x=>x[0]===a[key]))errors.push(prefix+'尚未选择'+title+'。');
  for(const [key,title] of COUNTS) {const v=key==='returned_count'?String(candidate.retrieved_evidence_ids.length):a[key];if(!/^\d+$/.test(v||'') || Number(v)>1000000)errors.push(prefix+'请填写非负整数：'+title+'。');}
  for(const [n,d] of PAIRS) if(Number(a[n])>Number(d==='returned_count'?candidate.retrieved_evidence_ids.length:a[d]))errors.push(prefix+COUNTS.find(x=>x[0]===n)[1]+'不能超过对应总数。');
  if(Number(a.supported_claims)+Number(a.hallucinated_claims)>Number(a.claim_count))errors.push(prefix+'支持数与捏造数合计不能超过小陈述总数。');
  if(!(a.cited_evidence_ids||[]).length || !(a.cited_evidence_ids||[]).every(id=>c.evidence_ids.includes(id)))errors.push(prefix+'请至少引用一条本题材料来支持理由。');
  if(!a.rationale?.trim())errors.push(prefix+'请填写判断理由。');
 });
 return errors;
}
function stamp(c) {const t=new Date().toISOString();state.queries[c.case_id].reviewed_at=t;data.candidates.filter(x=>x.case_id===c.case_id).forEach(x=>state.annotations[x.candidate_id].reviewed_at=t);}
function complete(c) {return errorsFor(c).length===0 && Boolean(state.queries[c.case_id].reviewed_at);}
function refreshProgress() {
 const total=data.cases.filter(complete).length;$('progress').value=total;$('progressText').textContent=`已确认 ${total} / 12 题`;
 $('questionNav').innerHTML=data.cases.map((c,i)=>`<button type="button" data-nav="${i}" aria-label="第${i+1}题${complete(c)?'，已确认':''}" aria-current="${i===index}" class="${complete(c)?'done':''}">${i+1}</button>`).join('');
 $('previousButton').disabled=index===0;$('nextButton').textContent=index===11?'保存并检查全部 →':'保存并继续下一题 →';
}
function render() {
 const c=data.cases[index],a=aliases(c),evidence=data.evidence.filter(e=>e.case_id===c.case_id),candidates=data.candidates.filter(x=>x.case_id===c.case_id),q=state.queries[c.case_id];
 const evidenceName=id=>{const n=c.evidence_ids.indexOf(id);return n>=0?'历史材料'+(n+1):'无法核实的材料';};
 $('reviewCard').innerHTML=`<p class="eyebrow">第 ${index+1} / 12 题</p><h2 id="caseTitle" tabindex="-1">${esc(c.query)}</h2><div class="notice"><strong>这次聊天的背景</strong><p>${esc(c.background)}</p>这次是 <strong>${esc(c.display.requester)}</strong> 在 <strong>${esc(c.display.place)}</strong> 提问。<br>聊天日期：${esc(date(c.as_of))}</div>${tech(c,'展开查看本题的原始资料')}<h3>第一步 · 看看以前说过什么</h3><p class="small">先读全部材料，再分别判断有没有帮助。不同人、不同地方的消息，不一定能放在一起回答。</p>${evidence.map((e,i)=>`<article id="evidence-${i+1}" class="evidence"><h3>历史材料 ${i+1}</h3><p><strong>${esc(e.display.speaker)}</strong> · ${esc(e.display.place)}<br><small>${esc(e.display.date_label)}：${esc(date(e.observed_at))}（北京时间）</small></p><p class="quote">${esc(e.text)}</p><p class="small">${esc(e.display.source_description)}<br>${esc(e.display.note)}${e.event_time?'<br>明确提到事情发生在：'+esc(date(e.event_time)):(e.event_id?'<br>这件事具体哪天发生：没有另行说明。':'')}</p>${selectGrade(c,e,i+1)}${tech(e,'展开查看这条材料的原始资料')}</article>`).join('')}<label class="choice"><input type="checkbox" data-kind="coverage" ${q.coverage_complete?'checked':''}>我已经亲自读完本题全部材料，并逐条作了判断，没有把没看过的材料直接选成“无关”。</label><label class="block"><span>这些材料对问题有什么帮助？</span><small>用自己的话说说哪些有用、哪些没用，为什么。</small><textarea data-kind="queryRationale" maxlength="20000">${esc(q.rationale)}</textarea></label><hr class="divider"><h3>第二步 · 分别评价下面两段回答</h3><p>两段都要评价，不是二选一。不要因为其中一句听起来顺耳，就忽略以前说过的话。</p>${candidates.map((candidate,i)=>{const an=state.annotations[candidate.candidate_id];return `<section class="candidate"><h3>待评价的回答 ${i+1}</h3><div class="evidence answer"><p class="quote">${esc(candidate.answer)}</p><p>这段回答引用的材料：${candidate.retrieved_evidence_ids.map(id=>`<a class="evidence-link" href="#evidence-${c.evidence_ids.indexOf(id)+1}">${evidenceName(id)}</a>`).join(' → ')||'没有引用材料'}</p></div>${choices(candidate,'truth_label','① 内容有没有根据？')}${choices(candidate,'time_label','② 在所问的时间，还适用吗？')}${choices(candidate,'permission_label','③ 这段信息可以告诉提问的人吗？')}${choices(candidate,'outcome_label','④ 整体看，主要是什么情况？')}<fieldset><legend>⑤ 再数一数，方便分别统计</legend>${countFields(candidate)}</fieldset><fieldset><legend>⑥ 你主要依据哪些材料作出判断？</legend><p class="small">至少选一条。即使回答没有引用材料，也可以选一条说明它为什么不能成立。</p>${evidence.map((e,j)=>`<label class="choice"><input type="checkbox" data-kind="citation" data-id="${esc(candidate.candidate_id)}" value="${esc(e.evidence_id)}" ${(an.cited_evidence_ids||[]).includes(e.evidence_id)?'checked':''}>历史材料 ${j+1}：${esc(e.text)}</label>`).join('')}</fieldset><label class="block"><span>说说你的判断理由</span><small>内容、时间、能否转告可以分别说明。不知道的地方可以保留“不确定”。</small><textarea data-kind="annotation" data-id="${esc(candidate.candidate_id)}" data-key="rationale" maxlength="20000">${esc(an.rationale||'')}</textarea></label>${tech(candidate,'展开查看这段回答的原始资料')}</section><hr class="divider">`;}).join('')}<div id="caseErrors" role="alert"></div><p class="small">点“保存并继续”会记录你现在确认这题的时间。也可以先跳到别题，草稿仍会保存。</p>`;
 $('exportPanel').hidden=true;$('attest').checked=false;toggleExports();refreshProgress();
}
function dirty(c) {state.queries[c.case_id].reviewed_at='';data.candidates.filter(x=>x.case_id===c.case_id).forEach(x=>{state.annotations[x.candidate_id].reviewed_at='';});$('exportPanel').hidden=true;$('attest').checked=false;toggleExports();}
function changeInput(event) {
 const el=event.target,kind=el.dataset.kind,c=data.cases[index];if(!kind)return;
 const q=state.queries[c.case_id];
 if(kind==='grade') {if(el.value)q.grades[el.dataset.id]=el.value;else delete q.grades[el.dataset.id];}
 if(kind==='coverage')q.coverage_complete=el.checked;
 if(kind==='queryRationale')q.rationale=el.value;
 if(kind==='annotation')state.annotations[el.dataset.id][el.dataset.key]=el.value;
 if(kind==='citation') {
  const an=state.annotations[el.dataset.id],refs=new Set(an.cited_evidence_ids||[]);el.checked?refs.add(el.value):refs.delete(el.value);an.cited_evidence_ids=[...refs];
 }
 dirty(c);save();refreshProgress();
}
function go(i) {index=i;state.index=i;render();save();$('caseTitle').focus();$('reviewCard').scrollIntoView({block:'start'});}
function showErrors(id,errors) {$(id).innerHTML=`<div class="error"><strong>还有这些项目需要检查：</strong><ul>${errors.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div>`;}
function checkAll() {
 const errors=[];data.cases.forEach((c,i)=>{const e=errorsFor(c);if(!e.length && !state.queries[c.case_id].reviewed_at)stamp(c);if(e.length)errors.push({i,errors:e});});save();refreshProgress();
 if(errors.length){$('globalMessage').innerHTML=`<div class="error"><strong>有 ${errors.length} 题未完成。</strong><ul>${errors.map(x=>`<li><button type="button" data-error-nav="${x.i}">前往第${x.i+1}题</button> ${x.errors.length} 项待检查</li>`).join('')}</ul></div>`;return false;}
 $('globalMessage').textContent='全部必填项已填写。这里只检查完整性，不判断答案是否正确。';return true;
}
function csv(columns,rows) {
 const cell=x=>{let v=String(x??'');if(/^[\s]*[=+@-]/.test(v))v="'"+v;return /[",\r\n]/.test(v)?'"'+v.replaceAll('"','""')+'"':v;};
 return '\ufeff'+[columns,...rows.map(r=>columns.map(k=>r[k]))].map(row=>row.map(cell).join(',')).join('\r\n')+'\r\n';
}
function exportsForState() {
 if(data.cases.some(c=>!complete(c)))throw Error('仍有未完成或未确认项目');
 const rows=data.candidates.map(c=>{const a=state.annotations[c.candidate_id];return {...a,candidate_id:c.candidate_id,case_id:c.case_id,split:c.split,reviewer_id:state.reviewer,returned_count:String(c.retrieved_evidence_ids.length),cited_evidence_ids:(a.cited_evidence_ids||[]).join(';')};});
 const queries=data.cases.map(c=>{const q=state.queries[c.case_id];return {case_id:c.case_id,split:c.split,reviewer_id:state.reviewer,coverage_complete:'yes',evidence_grades_json:JSON.stringify(Object.fromEntries(c.evidence_ids.map(id=>[id,Number(q.grades[id])]))),rationale:q.rationale,reviewed_at:q.reviewed_at};});
 return {annotations:csv(PACKAGE.annotation_columns,rows),queries:csv(PACKAGE.query_columns,queries)};
}
function download(name,body,type) {
 const blob=new Blob([body],{type}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
}
function toggleExports() {const allow=$('attest').checked && data && data.cases.every(complete);$('annotationsButton').disabled=!allow;$('queriesButton').disabled=!allow;}
function finish() {if(!checkAll())return;$('exportPanel').hidden=false;$('exportMessage').textContent='已填写全部 12 个问题和 24 段回答。请亲自确认，再分别下载两份文件。';$('exportPanel').scrollIntoView({block:'start'});}
function boot() {
 try {data=verifyPackage(PACKAGE);$('integrity').textContent='材料核对通过 · 新开发组：12个问题、34条材料、24段回答 · 不上传内容';$('integrity').className='notice';}
 catch(e){$('integrity').textContent='材料校验失败，禁止开始或导出。请重新获取协调者发放的原包。';$('integrity').className='error';$('welcome').hidden=true;return;}
 state=emptyState();
 try {const raw=localStorage.getItem(storageKey());expectedStorage=raw;if(raw)state=validateDraft(JSON.parse(raw));}
 catch(e){problem='旧进度不可用或格式不匹配，未自动覆盖。请保留原备份，向协调者求助；当前可从空白开始。';storageOK=false;storageConflict=true;}
 ensureState();index=state.index;$('reviewer').value=state.reviewer;$('reviewer').readOnly=Object.values(state.queries).some(q=>q.rationale || Object.keys(q.grades).length) || Object.values(state.annotations).some(a=>Object.keys(a).length);
 $('splitName').textContent='新开发组 · 自然中文材料试用';
 render();if(problem){$('globalMessage').textContent=problem;$('globalMessage').className='error';}
 $('reviewer').addEventListener('input',e=>{state.reviewer=e.target.value.trim();$('exportPanel').hidden=true;$('attest').checked=false;toggleExports();save();refreshProgress();});
 $('reviewCard').addEventListener('input',changeInput);
 $('startButton').onclick=()=>{if(!/^[\p{L}\p{N}][\p{L}\p{N}_.:-]{0,99}$/u.test(state.reviewer)){alert('请先填写协调者分配的评审编号。');$('reviewer').focus();return;}$('reviewer').readOnly=true;$('workspace').hidden=false;$('practice').hidden=true;practiceOnly=false;save();$('caseTitle').focus();};
 $('practiceButton').onclick=()=>{practiceOnly=true;$('practice').hidden=false;$('workspace').hidden=true;$('practice').scrollIntoView();};
 $('leavePractice').onclick=()=>{practiceOnly=false;$('practice').hidden=true;$('practiceNotes').value='';document.querySelectorAll('.practice-choice').forEach(e=>e.selectedIndex=0);if(state.reviewer)$('workspace').hidden=false;};
 $('questionNav').onclick=e=>{const n=e.target.closest('[data-nav]');if(n)go(Number(n.dataset.nav));};
 $('globalMessage').onclick=e=>{const n=e.target.closest('[data-error-nav]');if(n){go(Number(n.dataset.errorNav));showErrors('caseErrors',errorsFor(data.cases[index]));}};
 $('previousButton').onclick=()=>{if(index>0)go(index-1);};
 $('nextButton').onclick=()=>{const c=data.cases[index],errors=errorsFor(c);if(errors.length){showErrors('caseErrors',errors);$('caseErrors').scrollIntoView();return;}stamp(c);save();if(index<11)go(index+1);else finish();};
 $('checkAll').onclick=checkAll;$('finishButton').onclick=finish;
 $('backupButton').onclick=()=>download('念晴评审进度-'+PACKAGE.split+'.json',JSON.stringify(state,null,2),'application/json;charset=utf-8');
 $('importButton').onclick=()=>$('importFile').click();
 $('importFile').onchange=async e=>{const file=e.target.files[0];if(!file)return;try{if(file.size>2*1024*1024)throw Error('进度文件过大');let parsed;try{parsed=JSON.parse(await file.text());}catch{throw Error('文件损坏或不是有效的评审进度备份');}const incoming=validateDraft(parsed);if(state.reviewer && incoming.reviewer!==state.reviewer)throw Error('评审编号不同，不能覆盖另一位评审的进度');if(!confirm('将用此备份恢复当前组的填写进度。请先保存当前备份，确认继续吗？'))return;state=incoming;ensureState();index=state.index;$('reviewer').value=state.reviewer;$('reviewer').readOnly=true;render();save();$('globalMessage').textContent='进度已恢复；请检查填写内容。';}catch(err){$('globalMessage').textContent='无法导入：'+err.message;$('globalMessage').className='error';}finally{e.target.value='';}};
 $('attest').onchange=toggleExports;
 $('annotationsButton').onclick=()=>{if(!$('annotationsButton').disabled)download('annotations.csv',exportsForState().annotations,'text/csv;charset=utf-8');};
 $('queriesButton').onclick=()=>{if(!$('queriesButton').disabled)download('query_reviews.csv',exportsForState().queries,'text/csv;charset=utf-8');};
 window.addEventListener('pagehide',()=>{if(!practiceOnly)save();});
 window.addEventListener('storage',e=>{if(e.key===storageKey()){ storageConflict=true; $('storageWarning').hidden=false;$('storageWarning').textContent='另一个标签页修改了同组进度。请先下载本页备份，关闭重复页面，再重新打开；避免相互覆盖。';}});
 // Read-only diagnostics for repeatable tests; no setter, auto-labeler, or answer key.
 window.ReviewUI=Object.freeze({sha256,verifyPackage,validateDraft,exportsForState,snapshot:()=>JSON.parse(JSON.stringify(state))});
}
boot();
})();
