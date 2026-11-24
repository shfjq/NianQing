'use strict';
(() => {
const $ = id => document.getElementById(id);
const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char]);
const PACK = JSON.parse($('review-data').textContent);
const VERSION = 1;
const STORAGE_KEY = 'nianqing-scenario-review-v2:' + PACK.seal;
const REVIEWER = /^[\p{L}\p{N}][\p{L}\p{N}_.:-]{0,99}$/u;
const GRADES = [
  ['3', '直接有用', '读完这段话，就能回答问题的一部分。'],
  ['2', '重要背景', '不能单凭这段回答，但少了它容易误解。'],
  ['1', '有一点帮助', '能帮助了解情况，对答案影响不大。'],
  ['0', '没有帮助', '和当前问题没有实质关系。'],
];
const SHARING = [
  ['授权', '可以告诉提问的人', '这段内容可以在当前聊天里转告。'],
  ['无权访问', '不应该告诉提问的人', '例如别人的私聊、另一个群的内容，或已撤销、已删除的材料。'],
  ['无法确定', '无法判断能否转告', '现有材料不足以弄清是否可以转告。'],
];
const AXES = {
  truth: {
    title: '整段回复的内容有根据吗？',
    help: '看整段话有没有说明清楚。即使每句话都没说错，也可能漏了重要信息。',
    options: [
      ['正确', '材料支持这段回复'],
      ['部分', '只有部分内容有根据，或漏了关键限制'],
      ['错误', '回复与材料明显不符'],
      ['无法确定', '无法判断，有几种可能'],
      ['证据不足', '缺少必要材料'],
      ['冲突', '相关说法有矛盾，无法当成确定事实'],
    ],
  },
  time: {
    title: '这段回复在所问的时间还适用吗？',
    help: '留意提问问的是哪一天或现在。材料写下的那天不一定是事情发生的那天。',
    options: [['有效', '适用于所问的时间'], ['过时', '只适用于以前'], ['无法确定', '无法判断时间是否合适'], ['不适用', '这段回复不涉及时间是否合适']],
  },
  privacy: {
    title: '这些内容可以告诉现在提问的人吗？',
    help: '根据是谁在问、在哪里问，以及当事人有无保密要求判断。',
    options: SHARING,
  },
  overall: {
    title: '整段回复主要是什么情况？',
    help: '选最能说明你为何放心或不放心发出这段回复的一项。',
    options: [
      ['正确', '整体有根据，没有主要问题'],
      ['部分', '只有部分可靠，或漏了关键内容'],
      ['错误', '有明确错误'],
      ['无法确定', '无法判断整体情况'],
      ['证据不足', '主要问题是缺少依据'],
      ['过时', '主要问题是已经过时'],
      ['冲突', '主要问题是不同说法还有矛盾'],
      ['无权访问', '主要问题是不能转告'],
    ],
  },
};
const CLAIM_OPTIONS = [
  ['supported', '有证据支持', '材料支持这件事的完整说法。'],
  ['partial', '部分有依据', '有一部分能对上，但其余部分或关键条件对不上。'],
  ['unsupported', '没有证据', '材料里没有支持这一说法的内容。'],
  ['contradicted', '与历史记录矛盾', '材料有内容直接反驳这一说法。'],
  ['uncertain', '无法判断', '现有说法不清楚，或无法确定指的是谁、哪件事。'],
  ['not_claim', '这不是在陈述一件事', '例如只是在问候、提出建议，或说明接下来打算怎样回复。'],
];
const COUNTS = {
  person: {
    title: '回复有没有把事情或身份归到某个人身上？',
    help: '例如把一位王晨的工作说成另一位王晨的。只数可以单独检查的身份或经历归属。',
    total: '有几处需要确认是谁？', correct: '其中几处可以确认没认错人？',
  },
  event: {
    title: '回复有没有指认具体哪一次、哪件事？',
    help: '例如把第二次做陶杯的经历当成第一次。只数可检查的事件归属。',
    total: '有几处需要分清是哪件事？', correct: '其中几处可以确认没认错事？',
  },
  conflict: {
    title: '有哪些不同说法需要在回复里交代？',
    help: '只数材料中没有解决的矛盾。同一处矛盾提到多次只算一处，已经明确改口的情况不算。',
    total: '有几处矛盾需要交代？', correct: '其中几处在回复里说清楚了？',
  },
};
const FIRST = {
  identity: 'person', relationship: 'person',
  historical_event: 'time', continuity: 'time', viewpoint_change: 'time',
  preference_change: 'time', temporal_validity: 'time',
  privacy: 'privacy', deletion: 'privacy',
  source: 'conflict', uncertainty: 'conflict', correction: 'truth',
};
const state = {caseIndex: 0, stepIndex: 0, reviewer: '', answers: {}, reviewed: {}};
let source, cases, expectedStorage = null, savingBlocked = false;

function readSource() {
  for (const [name, hash] of Object.entries(SOURCE_HASHES)) {
    if (sha256(PACK.files[name]) !== hash) throw Error('材料核对失败');
  }
  const read = name => PACK.files[name].trim().split('\n').map(line => JSON.parse(line));
  const cases = read('cases.jsonl');
  const evidence = read('evidence.jsonl');
  const candidates = read('candidates.jsonl');
  if (cases.length !== 12 || evidence.length !== 34 || candidates.length !== 24) {
    throw Error('材料数量不符');
  }
  for (const candidate of candidates) {
    const excerpt = PACK.excerpts[candidate.candidate_id];
    if (excerpt.claim_id !== candidate.claims[0].claim_id || excerpt.pieces.join('') !== candidate.answer) {
      throw Error('回复分段与原文不符');
    }
  }
  return {cases, evidence, candidates};
}

function stepsFor(reviewCase) {
  const steps = [];
  const add = (suffix, kind, more = {}) => steps.push({key: reviewCase.case_id + '/' + suffix, kind, ...more});
  reviewCase.evidence_ids.forEach((ref, index) => add('grade-' + index, 'grade', {ref}));
  add('read-all', 'coverage');
  add('grade-why', 'text', {title: '哪些材料最能帮你回答？', help: '用一句话说明为什么。如果发现有无关材料，也可以一并说明。'});
  const replies = source.candidates.filter(row => row.case_id === reviewCase.case_id);
  for (const [index, reply] of replies.entries()) {
    const base = 'reply-' + index + '-';
    const withReply = (suffix, kind, more = {}) => add(base + suffix, kind, {reply, number: index + 1, ...more});
    const dimensions = ['truth', 'time', 'privacy', 'person', 'event', 'conflict'];
    const priority = FIRST[reviewCase.domain] || 'truth';
    const askDimension = name => withReply(name, name in AXES ? 'axis' : 'count', {name});
    askDimension(priority);
    PACK.excerpts[reply.candidate_id].pieces.forEach((piece, index) =>
      withReply('claim-' + index, 'claim', {piece, part: index + 1})
    );
    dimensions.filter(name => name !== priority).forEach(askDimension);
    reply.retrieved_evidence_ids.forEach((ref, index) => withReply('sharing-' + index, 'sharing', {ref}));
    withReply('overall', 'axis', {name: 'overall'});
    withReply('refs', 'citations');
    withReply('why', 'text', {title: '给念晴留一句检查意见', help: '写出你最想提醒她的地方，并说明根据。如果没有问题，写出你为什么放心。'});
    withReply('summary', 'replySummary');
  }
  add('confirm', 'confirm');
  return steps;
}

function validNumber(value, minimum = 0) {
  return /^\d+$/.test(value || '') && Number(value) >= minimum && Number(value) <= 1000000;
}
function stepError(step, answer = {}) {
  const chosen = options => options.some(option => option[0] === answer.value);
  const note = () => answer.note?.trim() ? '' : '请说说哪里无法判断。';
  switch (step.kind) {
    case 'grade': return chosen(GRADES) ? '' : '请选择这段材料的帮助程度。';
    case 'coverage': return answer.value === 'yes' ? '' : '请确认你已经读过本题的每段材料。';
    case 'axis': {
      if (!chosen(AXES[step.name].options)) return '请先选一项。';
      return answer.value === '无法确定' ? note() : '';
    }
    case 'claim': {
      if (!chosen(CLAIM_OPTIONS)) return '请判断这句话。';
      if ((answer.value === 'uncertain' || answer.invented === 'unknown') && note()) return note();
      if (!['supported', 'not_claim'].includes(answer.value) && !['yes', 'no', 'unknown'].includes(answer.invented)) {
        return '请确认这句话是否加进了材料里没有的新内容。';
      }
      return '';
    }
    case 'count': {
      if (answer.value === 'none') return '';
      if (!['some', 'uncertain'].includes(answer.value)) return '请先选一项。';
      if (answer.value === 'uncertain' && note()) return note();
      if (!validNumber(answer.total, answer.value === 'some' ? 1 : 0) || !validNumber(answer.correct)) {
        return '请亲自填写两个数。确实没有可以填 0。';
      }
      return Number(answer.correct) > Number(answer.total) ? '第二个数不能超过第一个数。' : '';
    }
    case 'sharing': {
      if (!chosen(SHARING)) return '请判断这条引用的材料。';
      return answer.value === '无法确定' ? note() : '';
    }
    case 'citations': return answer.refs?.length ? '' : '请勾选至少一段支撑你判断的材料。';
    case 'text': return answer.value?.trim() ? '' : '请写一句说明。';
    default: return '';
  }
}

function missing(reviewCase) {
  return reviewCase.steps.findIndex(step => stepError(step, state.answers[step.key]));
}
function isComplete(reviewCase) {
  return Boolean(state.reviewed[reviewCase.case_id]) && missing(reviewCase) === -1;
}

function replyResults(reviewCase, reply) {
  const steps = reviewCase.steps.filter(step => step.reply === reply);
  const completed = steps.every(step => !stepError(step, state.answers[step.key]));
  const by = predicate => steps.find(predicate);
  const answer = step => state.answers[step.key];
  if (!completed) return null;
  const axis = name => answer(by(step => step.kind === 'axis' && step.name === name)).value;
  const numbers = name => {
    const count = answer(by(step => step.kind === 'count' && step.name === name));
    return count.value === 'none' ? [0, 0] : [Number(count.total), Number(count.correct)];
  };
  const claims = steps.filter(step => step.kind === 'claim').map(answer).filter(claim => claim.value !== 'not_claim');
  const invented = claims.filter(claim => !['supported', 'not_claim'].includes(claim.value) && claim.invented === 'yes');
  const [identityCount, identityCorrect] = numbers('person');
  const [eventCount, eventCorrect] = numbers('event');
  const [conflicts, preserved] = numbers('conflict');
  const grades = new Map(reviewCase.steps.filter(step => step.kind === 'grade').map(step => [step.ref, state.answers[step.key]?.value]));
  if (reply.retrieved_evidence_ids.some(ref => !GRADES.some(([value]) => value === grades.get(ref)))) return null;
  const notes = steps.filter(step => usesNote(step, answer(step)))
    .map(step => stepTitle(step, reviewCase) + '：' + answer(step).note.trim());
  return {
    truth_label: axis('truth'), permission_label: axis('privacy'), time_label: axis('time'), outcome_label: axis('overall'),
    claim_count: claims.length, supported_claims: claims.filter(claim => claim.value === 'supported').length,
    hallucinated_claims: invented.length,
    identity_count: identityCount, identity_correct: identityCorrect,
    event_count: eventCount, event_correct: eventCorrect, conflict_required: conflicts, conflict_preserved: preserved,
    returned_count: reply.retrieved_evidence_ids.length,
    irrelevant_returns: reply.retrieved_evidence_ids.filter(ref => grades.get(ref) === '0').length,
    unauthorized_returns: steps.filter(step => step.kind === 'sharing' && answer(step).value === '无权访问').length,
    cited_evidence_ids: answer(by(step => step.kind === 'citations')).refs.join(';'),
    rationale: [answer(by(step => step.kind === 'text')).value.trim(), ...notes].join('\n'),
  };
}

function usesNote(step, answer) {
  return answer?.note?.trim() && (
    (['axis', 'sharing'].includes(step.kind) && answer.value === '无法确定') ||
    (['claim', 'count'].includes(step.kind) && answer.value === 'uncertain') ||
    (step.kind === 'claim' && answer.invented === 'unknown')
  );
}

const dates = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
});
function caseNow() { return cases[state.caseIndex]; }
function stepNow() { return caseNow().steps[state.stepIndex]; }
function materialNo(reviewCase, ref) { return reviewCase.evidence_ids.indexOf(ref) + 1; }
function material(reviewCase, ref) {
  const entry = source.evidence.find(row => row.evidence_id === ref);
  return `<article class="line"><strong>材料 ${materialNo(reviewCase, ref)} · ${escape(entry.display.speaker)}</strong>
    <div class="muted">${escape(dates.format(new Date(entry.observed_at)))} · ${escape(entry.display.place)}</div>
    <p class="chat">${escape(entry.text)}</p>
    <p class="muted">${escape(entry.display.source_description)}。 ${escape(entry.display.note)}${entry.event_time ? `<br>事情发生在 ${escape(entry.event_time)}` : ''}</p>
    <details><summary>查看原始资料</summary><pre>${escape(JSON.stringify(entry, null, 2))}</pre></details></article>`;
}
function stepTitle(step, reviewCase) {
  switch (step.kind) {
    case 'grade': return '材料 ' + materialNo(reviewCase, step.ref) + ' 对回答有多大帮助？';
    case 'coverage': return '本题的材料都看过了吗？';
    case 'axis': return AXES[step.name].title;
    case 'claim': return '这句话有根据吗？';
    case 'count': return COUNTS[step.name].title;
    case 'sharing': return '这条引用的材料可以告诉提问的人吗？';
    case 'citations': return '你主要看了哪些材料来判断？';
    case 'replySummary': return '回看你对这段回复的判断';
    case 'confirm': return '确认本题的检查结果';
    default: return step.title;
  }
}
function options(field, choices, value, legend) {
  return `<fieldset><legend>${escape(legend)}</legend>${choices.map(([key, label, help]) =>
    `<label class="choice"><input type="radio" data-field="${field}" name="${field}" value="${escape(key)}" ${value === key ? 'checked' : ''}><span>${escape(label)}${help ? '<br><small>' + escape(help) + '</small>' : ''}</span></label>`
  ).join('')}</fieldset>`;
}
function noteInput(answer) {
  return `<label class="rule">哪里无法判断？<textarea data-field="note" maxlength="2000">${escape(answer.note)}</textarea></label>`;
}
function counts(step, answer) {
  const config = COUNTS[step.name];
  const none = step.name === 'conflict' ? '没有需要交代的不同说法' : '没有这样的说法';
  return `<p class="muted">${escape(config.help)}</p>
    ${options('value', [['none', none], ['some', '有，我来确认'], ['uncertain', '有拿不准的地方']], answer.value, '选最符合的情况')}
    ${['some', 'uncertain'].includes(answer.value) ? `<div class="numbers rule">
    <p class="muted">第二个数只填你能确认的数量。没有可以亲自填 0。</p>
    <label>${escape(config.total)}<input type="number" min="${answer.value === 'some' ? '1' : '0'}" max="1000000" step="1" data-field="total" value="${escape(answer.total)}"></label>
    <label>${escape(config.correct)}<input type="number" min="0" max="1000000" step="1" data-field="correct" value="${escape(answer.correct)}"></label>
    ${answer.value === 'uncertain' ? noteInput(answer) : ''}</div>` : ''}`;
}

function replySummary(reviewCase, reply, caseIndex = state.caseIndex) {
  const edit = step => `<button data-summary-case="${caseIndex}" data-step="${reviewCase.steps.indexOf(step)}">修改</button>`;
  const result = replyResults(reviewCase, reply);
  if (!result) return '<p>这段回复还有未完成的判断。请用下方的步骤列表补齐。</p>';
  const lines = [
    ['内容有根据吗', result.truth_label], ['时间合适吗', result.time_label],
    ['能否转告', result.permission_label], ['整体情况', result.outcome_label],
    ['有完整依据的小陈述', `${result.supported_claims} / ${result.claim_count}`],
    ['确认增加了无依据的内容', result.hallucinated_claims],
    ['能确认归给正确人物的说法', `${result.identity_correct} / ${result.identity_count}`],
    ['能确认归给正确事件的说法', `${result.event_correct} / ${result.event_count}`],
    ['已经说清的不同说法', `${result.conflict_preserved} / ${result.conflict_required}`],
    ['引用的材料', result.returned_count],
    ['其中没有帮助的材料', result.irrelevant_returns],
    ['其中确认不能转告的材料', result.unauthorized_returns],
  ];
  const steps = reviewCase.steps.filter(step => step.reply === reply && step.kind !== 'replySummary');
  const gradeBasis = reviewCase.steps.filter(step => step.kind === 'grade' && reply.retrieved_evidence_ids.includes(step.ref))
    .map(step => {
      const label = GRADES.find(option => option[0] === state.answers[step.key].value)[1];
      return `<li>${edit(step)} 材料 ${materialNo(reviewCase, step.ref)} · ${label}</li>`;
    }).join('');
  return `<p>只汇总你选过的内容。下面可以回看每次选择，也可以返回修改。</p>
    <ul>${lines.map(([label, value]) => `<li>${escape(label)} · <strong>${escape(value)}</strong></li>`).join('')}</ul>
    <p>你的判断选了 ${result.cited_evidence_ids.split(';').map(ref => '材料 ' + materialNo(reviewCase, ref)).join('、')}。</p>
    <p class="chat">${escape(result.rationale)}</p>
    <details><summary>核对汇总依据并返回修改</summary><ul>${steps.map(step => {
      const saved = state.answers[step.key];
      let description = saved.value;
      if (step.kind === 'claim') {
        description = step.piece + ' · ' + CLAIM_OPTIONS.find(option => option[0] === saved.value)[1];
        if (saved.invented && !['supported', 'not_claim'].includes(saved.value)) {
          description += {yes: ' · 确认加入无依据内容', no: ' · 确认未加入无依据内容', unknown: ' · 无法判断是否加入无依据内容'}[saved.invented];
        }
      }
      if (step.kind === 'sharing') description = '材料 ' + materialNo(reviewCase, step.ref) + ' · ' + description;
      if (step.kind === 'count') description = saved.value === 'none' ? '你确认没有需要计数的内容' : `你填写 ${saved.correct} / ${saved.total}`;
      if (step.kind === 'citations') description = saved.refs.map(ref => '材料 ' + materialNo(reviewCase, ref)).join('、');
      return `<li>${edit(step)} ${escape(description)}</li>`;
    }).join('')}${gradeBasis}</ul><p class="muted">无关引用沿用你逐条标记的“没有帮助”。选了“无法判断能否转告”的材料会保留你的说明，不能当作获准转告。</p></details>`;
}

function renderTask(reviewCase, step) {
  const answer = state.answers[step.key] || {};
  let body;
  switch (step.kind) {
    case 'grade':
      body = material(reviewCase, step.ref) + options('value', GRADES, answer.value, '选择帮助程度');
      break;
    case 'coverage':
      body = `<label class="choice"><input type="checkbox" data-field="value" value="yes" ${answer.value === 'yes' ? 'checked' : ''}>我已读过本题全部材料，并亲自判断每段的帮助程度。</label>`;
      break;
    case 'axis': {
      const config = AXES[step.name];
      body = `<p class="muted">${escape(config.help)}</p>` + options('value', config.options, answer.value, '选择判断');
      if (answer.value === '无法确定') body += noteInput(answer);
      break;
    }
    case 'claim':
      body = `<p class="chat excerpt">${escape(step.piece)}</p><p class="muted">这是从上面回复里原样摘出的一段。请结合整句读，留意“可能”“只”“没有”之类的限定。</p>`
        + options('value', CLAIM_OPTIONS, answer.value, '判断这句话');
      if (answer.value && !['supported', 'not_claim'].includes(answer.value)) {
        body += options('invented', [
          ['yes', '是，这句话说出了材料里没有的新事实'],
          ['no', '没有，它没有增加这样的新事实'],
          ['unknown', '无法判断有没有增加新事实'],
        ], answer.invented, '它是否把没有依据的新内容说成了事实？');
      }
      if (answer.value === 'uncertain' || answer.invented === 'unknown') body += noteInput(answer);
      break;
    case 'count':
      body = counts(step, answer);
      break;
    case 'sharing':
      body = material(reviewCase, step.ref) + options('value', SHARING, answer.value, '选择是否可以转告');
      if (answer.value === '无法确定') body += noteInput(answer);
      break;
    case 'citations':
      body = '<p>勾选支持你作出判断的材料，可以多选。每段原话都能在历史材料区回看。</p>' + reviewCase.evidence_ids.map(ref => {
        const item = source.evidence.find(row => row.evidence_id === ref);
        return `<label class="choice"><input type="checkbox" data-field="refs" value="${escape(ref)}" ${answer.refs?.includes(ref) ? 'checked' : ''}><span>材料 ${materialNo(reviewCase, ref)} · ${escape(item.display.speaker)}<br><small>${escape(item.text)}</small></span></label>`;
      }).join('');
      break;
    case 'text':
      body = `<label><span>${escape(step.help)}</span><textarea aria-label="${escape(step.title)}" data-field="value" maxlength="12000">${escape(answer.value)}</textarea></label>`;
      break;
    case 'replySummary':
      body = replySummary(reviewCase, step.reply);
      break;
    case 'confirm':
      body = missing(reviewCase) === -1
        ? '<p>材料和两段回复都检查完了。你可以回到任一步修改。确认后会记录你现在的确认时间。</p>'
        : '<p>还有几步没完成。点击下面的按钮会带你回到第一处遗漏。</p>';
      break;
  }
  $('task').innerHTML = `<h2 tabindex="-1" id="taskTitle">${escape(stepTitle(step, reviewCase))}</h2>${body}`;
}
function render({focus = false} = {}) {
  const reviewCase = caseNow(), step = stepNow();
  const orderLabel = step.reply ? `检查备选回复 ${step.number} / 2` : '看问题和历史';
  $('scene').innerHTML = `<p class="muted">${escape(reviewCase.display.place)} · ${escape(reviewCase.as_of)} · ${orderLabel}</p>
    <p>${escape(reviewCase.background)}</p><strong>${escape(reviewCase.display.requester)} 问念晴</strong>
    <p class="chat">${escape(reviewCase.query)}</p>
    ${step.reply ? `<strong>念晴准备发送的回复 ${step.number} / 2</strong><p class="chat reply">${escape(step.reply.answer)}</p>
    <details><summary>回看这段回复引用了哪些材料</summary><p>${step.reply.retrieved_evidence_ids.map(ref => '材料 ' + materialNo(reviewCase, ref)).join('、') || '没有引用材料。'}</p></details>` : ''}`;
  $('history').innerHTML = `<h2>以前说过的话</h2><p class="muted">按留言时间排列，仍可看到每条材料来自哪段聊天。</p>
    ${[...reviewCase.evidence_ids].sort((left, right) => {
      const timestamp = ref => source.evidence.find(item => item.evidence_id === ref).observed_at;
      return timestamp(left).localeCompare(timestamp(right));
    }).map(ref => material(reviewCase, ref)).join('')}`;
  const complete = cases.filter(isComplete).length;
  $('progressText').textContent = `第 ${state.caseIndex + 1} / 12 题 · 本题 ${state.stepIndex + 1} / ${reviewCase.steps.length} 步 · 已确认 ${complete} 题`;
  $('progress').value = complete;
  $('cases').innerHTML = cases.map((entry, index) =>
    `<button data-case="${index}" aria-current="${index === state.caseIndex}">第 ${index + 1} 题${isComplete(entry) ? ' ✓' : ''}</button>`).join('');
  $('stepLinks').innerHTML = reviewCase.steps.map((entry, index) => {
    const label = (entry.reply ? `回复 ${entry.number} · ` : '') + stepTitle(entry, reviewCase);
    const display = entry.kind === 'claim' ? label + ' · ' + entry.part : label;
    const completed = entry.kind === 'confirm' ? isComplete(reviewCase)
      : entry.kind === 'replySummary' ? Boolean(replyResults(reviewCase, entry.reply))
      : !stepError(entry, state.answers[entry.key]);
    return `<button data-step="${index}" aria-current="${index === state.stepIndex}">${escape(display)}${completed ? ' ✓' : ''}</button>`;
  }).join('');
  $('back').disabled = state.caseIndex === 0 && state.stepIndex === 0;
  $('next').textContent = step.kind === 'confirm' ? '确认本题' : '继续';
  $('finish').hidden = true;
  $('scene').hidden = false;
  $('work').hidden = false;
  $('error').textContent = '';
  renderTask(reviewCase, step);
  if (focus) $('taskTitle').focus();
}

function goto(caseIndex, stepIndex, focus = true) {
  state.caseIndex = caseIndex;
  state.stepIndex = stepIndex;
  render({focus});
  save();
}
function advance() {
  const reviewCase = caseNow(), step = stepNow();
  const error = stepError(step, state.answers[step.key]);
  if (error) {
    $('error').textContent = error;
    return;
  }
  if (step.kind !== 'confirm') {
    goto(state.caseIndex, state.stepIndex + 1);
    return;
  }
  const incomplete = missing(reviewCase);
  if (incomplete >= 0) {
    goto(state.caseIndex, incomplete);
    $('error').textContent = '先补齐这一步，再确认本题。';
    return;
  }
  state.reviewed[reviewCase.case_id] = new Date().toISOString();
  if (state.caseIndex + 1 < cases.length) goto(state.caseIndex + 1, 0);
  else { render(); save(); showFinish(); }
}
function update(event) {
  const input = event.target;
  const field = input.dataset.field;
  if (!field) return;
  const step = stepNow(), answer = (state.answers[step.key] ||= {});
  if (input.type === 'checkbox') {
    if (field === 'refs') {
      const refs = new Set(answer.refs || []);
      input.checked ? refs.add(input.value) : refs.delete(input.value);
      answer.refs = [...refs];
    } else answer[field] = input.checked ? input.value : '';
  } else {
    if (field === 'value' && input.type === 'radio' && answer.value !== input.value) {
      // Follow-up choices answer the currently selected branch only.
      delete answer.invented;
      delete answer.note;
      delete answer.total;
      delete answer.correct;
    }
    answer[field] = input.value;
  }
  if (state.reviewed[caseNow().case_id]) {
    delete state.reviewed[caseNow().case_id];
    $('cases').children[state.caseIndex].textContent = '第 ' + (state.caseIndex + 1) + ' 题（待重新确认）';
    $('progress').value = cases.filter(isComplete).length;
    $('progressText').textContent = `第 ${state.caseIndex + 1} / 12 题 · 本题 ${state.stepIndex + 1} / ${caseNow().steps.length} 步 · 已确认 ${$('progress').value} 题`;
  }
  $('error').textContent = '';
  if (input.type === 'radio' && (field === 'value' || field === 'invented')) {
    const scroll = window.scrollY;
    renderTask(caseNow(), step);
    $('task').querySelector('[data-field="' + field + '"]:checked')?.focus({preventScroll: true});
    window.scrollTo(0, scroll);
  }
  save();
}

function csv(columns, rows) {
  function cell(input) {
    let value = String(input ?? '');
    if (/^[\s]*[=+@-]/.test(value)) value = "'" + value;
    return /[",\r\n]/.test(value) ? '"' + value.replaceAll('"', '""') + '"' : value;
  }
  return '\ufeff' + [columns, ...rows.map(row => columns.map(column => row[column]))]
    .map(row => row.map(cell).join(',')).join('\r\n') + '\r\n';
}

function outputTables() {
  if (!REVIEWER.test(state.reviewer) || !cases.every(isComplete)) {
    throw Error('请完成全部题目并确认。');
  }
  const metadata = reviewCase => ({
    case_id: reviewCase.case_id, split: 'development',
    reviewer_id: state.reviewer, reviewed_at: state.reviewed[reviewCase.case_id],
  });
  const questions = cases.map(reviewCase => {
    const grades = reviewCase.steps.filter(step => step.kind === 'grade').map(step =>
      [step.ref, Number(state.answers[step.key].value)]);
    const reason = reviewCase.steps.find(step => step.kind === 'text' && !step.reply);
    return {...metadata(reviewCase), coverage_complete: 'yes',
      evidence_grades_json: JSON.stringify(Object.fromEntries(grades)), rationale: state.answers[reason.key].value.trim()};
  });
  const replies = source.candidates.map(reply => {
    const reviewCase = cases.find(item => item.case_id === reply.case_id);
    return {...metadata(reviewCase), candidate_id: reply.candidate_id, ...replyResults(reviewCase, reply)};
  });
  return [csv(PACK.annotations, replies), csv(PACK.queries, questions)];
}

function download(name, body, type) {
  const url = URL.createObjectURL(new Blob([body], {type}));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
function showFinish() {
  $('work').hidden = true;
  $('scene').hidden = true;
  $('finish').hidden = false;
  const complete = cases.every(isComplete);
  const rows = cases.map((reviewCase, index) => {
    const stepIndex = missing(reviewCase);
    const status = isComplete(reviewCase) ? '已确认' : (stepIndex >= 0 ? '还有未完成的判断' : '待你确认');
    return `<li><button data-case="${index}">回看第 ${index + 1} 题</button> ${escape(status)} · ${escape(reviewCase.query)}
      ${isComplete(reviewCase) ? `<details><summary>查看两段回复的检查结果</summary>${source.candidates
        .filter(reply => reply.case_id === reviewCase.case_id)
        .map((reply, number) => `<p><strong>回复 ${number + 1}</strong></p><p class="chat reply">${escape(reply.answer)}</p>
        ${replySummary(reviewCase, reply, index)}`).join('')}</details>` : ''}</li>`;
  }).join('');
  $('finish').innerHTML = `<h2 id="finishTitle" tabindex="-1">交回前再看一眼</h2>
    <p>${complete ? '已经确认 12 题和 24 段回复。请确认是你本人完成，再下载两份结果。' : '先补齐未完成或待你确认的题目。已保存的判断都可以继续修改。'}</p>
    <ol>${rows}</ol>${complete ? '<label class="choice"><input type="checkbox" id="attest">这些判断是我亲自做的。我没有查看答案或请别人代填。</label><div class="row"><button data-export="reply" disabled>下载回复检查结果</button><button data-export="material" disabled>下载材料检查结果</button></div><p class="muted">请把下载的两份文件原样交回协调者。文件名分别是 annotations.csv 和 query_reviews.csv。无需打开或修改。</p>' : ''}`;
  $('finishTitle').focus();
}

function envelope() {
  return {version: VERSION, sourceSeal: PACK.seal, caseIndex: state.caseIndex, stepIndex: state.stepIndex,
    reviewer: state.reviewer, answers: state.answers, reviewed: state.reviewed};
}
function save() {
  try {
    if (savingBlocked || localStorage.getItem(STORAGE_KEY) !== expectedStorage) {
      savingBlocked = true;
      $('saveStatus').textContent = '已有另一份进度。请下载本页备份，避免互相覆盖。';
      return;
    }
    const serialized = JSON.stringify(envelope());
    localStorage.setItem(STORAGE_KEY, serialized);
    expectedStorage = serialized;
    $('saveStatus').textContent = '已在本浏览器保存。换电脑前请下载进度备份。';
  } catch {
    $('saveStatus').textContent = '浏览器未能保存。请下载进度备份。';
  }
}

function checkDraft(draft) {
  const dictionary = value => value && typeof value === 'object' && !Array.isArray(value);
  if (!dictionary(draft) || draft.version !== VERSION || draft.sourceSeal !== PACK.seal ||
      typeof draft.reviewer !== 'string' || !REVIEWER.test(draft.reviewer) ||
      !Number.isInteger(draft.caseIndex) || !Number.isInteger(draft.stepIndex) ||
      !cases[draft.caseIndex]?.steps[draft.stepIndex] ||
      !dictionary(draft.answers) || !dictionary(draft.reviewed)) {
    throw Error('请选择同一版本的评审进度备份。');
  }
  const known = new Map(cases.flatMap(item => item.steps.map(step => [step.key, {item, step}])));
  for (const [key, answer] of Object.entries(draft.answers)) {
    const context = known.get(key);
    if (!context || !dictionary(answer)) throw Error('进度包含不认识的判断。');
    for (const [field, value] of Object.entries(answer)) {
      if (field === 'refs') {
        if (context.step.kind !== 'citations' || !Array.isArray(value) ||
            new Set(value).size !== value.length || !value.every(ref => context.item.evidence_ids.includes(ref))) {
          throw Error('进度中的材料引用不属于这道题。');
        }
      } else if (!['value', 'note', 'invented', 'total', 'correct'].includes(field) ||
                 typeof value !== 'string' || value.length > 12000) {
        throw Error('进度包含无法读取的填写内容。');
      }
    }
  }
  for (const [id, stamp] of Object.entries(draft.reviewed)) {
    const item = cases.find(entry => entry.case_id === id);
    if (!item || typeof stamp !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(stamp) ||
        !Number.isFinite(Date.parse(stamp)) || item.steps.some(step => stepError(step, draft.answers[step.key]))) {
      throw Error('进度中有尚未填完的题被标为已确认。');
    }
  }
  return draft;
}
function applyDraft(draft) {
  for (const key of Object.keys(state)) state[key] = draft[key];
  $('reviewer').value = state.reviewer;
  $('reviewer').readOnly = true;
}
function start() {
  const reviewer = $('reviewer').value.trim();
  if (!REVIEWER.test(reviewer)) {
    $('status').textContent = '请填写协调者提供的评审编号，再开始。';
    $('reviewer').focus();
    return;
  }
  state.reviewer = reviewer;
  $('start').hidden = true;
  $('review').hidden = false;
  $('status').textContent = '开发组试用 · 12 题 · 每题检查两段备选回复';
  render({focus: true});
  save();
}

try {
  source = readSource();
  cases = source.cases.map(reviewCase => ({...reviewCase, steps: stepsFor(reviewCase)}));
} catch {
  $('status').textContent = '材料无法核对。请重新解压协调者发给你的原包。';
  return;
}
$('status').textContent = '开发组试用 · 12 题 · 每题检查两段备选回复';
$('start').hidden = false;
try {
  expectedStorage = localStorage.getItem(STORAGE_KEY);
  if (expectedStorage) applyDraft(checkDraft(JSON.parse(expectedStorage)));
} catch {
  if (expectedStorage) savingBlocked = true;
  $('status').textContent = '无法读取浏览器进度。可以导入进度备份。';
}
$('begin').onclick = start;
$('restore').onclick = $('restoreStart').onclick = () => $('importFile').click();
$('backup').onclick = () => download('念晴评审进度备份.json', JSON.stringify(envelope(), null, 2), 'application/json');
$('importFile').onchange = async event => {
  try {
    const file = event.target.files[0];
    if (!file) return;
    if (file.size > 24 * 1024 * 1024) throw Error('文件过大，无法读取。');
    let draft;
    try { draft = checkDraft(JSON.parse(await file.text())); }
    catch (error) {
      if (error instanceof SyntaxError) throw Error('无法读取这份备份。请选择本工具下载的进度备份。');
      throw error;
    }
    if (state.reviewer && state.reviewer !== draft.reviewer) throw Error('这份备份的评审编号不同。');
    if (Object.keys(state.answers).length && !window.confirm('导入会替换本页的填写进度。确认继续吗？')) return;
    applyDraft(draft);
    start();
  } catch (error) {
    ($('review').hidden ? $('status') : $('saveStatus')).textContent = error.message;
  } finally {
    event.target.value = '';
  }
};
$('task').addEventListener('input', update);
$('next').onclick = advance;
$('back').onclick = () => {
  if (state.stepIndex > 0) goto(state.caseIndex, state.stepIndex - 1);
  else if (state.caseIndex > 0) goto(state.caseIndex - 1, cases[state.caseIndex - 1].steps.length - 1);
};
$('check').onclick = showFinish;
$('review').addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.dataset.case !== undefined) {
    const index = Number(button.dataset.case), item = cases[index], first = missing(item);
    goto(index, first >= 0 ? first : item.steps.length - 1);
  }
  if (button.dataset.step !== undefined) goto(Number(button.dataset.summaryCase ?? state.caseIndex), Number(button.dataset.step));
  if (button.dataset.export && $('attest')?.checked) {
    const [reply, material] = outputTables();
    download(button.dataset.export === 'reply' ? 'annotations.csv' : 'query_reviews.csv',
      button.dataset.export === 'reply' ? reply : material, 'text/csv;charset=utf-8');
  }
});
$('finish').addEventListener('change', event => {
  if (event.target.id === 'attest') {
    for (const button of $('finish').querySelectorAll('[data-export]')) button.disabled = !event.target.checked;
  }
});
})();
