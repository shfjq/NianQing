'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[char]);
  const pack = JSON.parse($('data').textContent);
  const key = 'nianqing-focused-usability:' + pack.case_sha256;
  const reviewerPattern = /^[\p{L}\p{N}][\p{L}\p{N}_.-]{0,39}$/u;
  const axes = {
    identity: '认人', time: '时间与变化', event: '认清哪次活动',
    truth: '内容是否有根据', conflict: '是否交代不同说法', privacy: '能否转告与删除要求',
  };
  let state = blank(), index = 0, lastSaved = null, savingConflict = false;

  function blank() {
    return {edition: pack.edition, case_sha256: pack.case_sha256, participant: '', index: 0, answers: {}};
  }
  function itemId(question) { return pack.edition + ':' + question.id; }
  function evidenceId(question, position) { return itemId(question) + ':留言' + (position + 1); }
  function material(question, position) {
    const [date, speaker, chat, text] = question.history[position];
    return {id: evidenceId(question, position), date, speaker, chat, text};
  }
  function recordError(question, record) {
    if (!record || !question.choices.some(([code]) => code === record.choice)) return '请先选择一个判断。';
    const validRefs = question.history.map((_, position) => evidenceId(question, position));
    if (!Array.isArray(record.refs) || new Set(record.refs).size !== record.refs.length ||
        !record.refs.every(id => validRefs.includes(id)) ||
        typeof record.noEvidence !== 'boolean' || record.noEvidence === Boolean(record.refs.length)) {
      return '请选择参考过的留言，或者勾选没有能帮你作判断的留言。';
    }
    if (typeof record.note !== 'string' || record.note.length > 1200) return '理由太长或无法读取。';
    if ((record.choice === 'unknown' || record.noEvidence) && !record.note.trim()) {
      return '请用一句话说说哪里拿不准，或者缺了什么。';
    }
    return '';
  }
  function completed() {
    return pack.questions.flatMap(question => {
      const record = state.answers[question.id];
      return record?.confirmedAt && !recordError(question, record) ? [[question, record]] : [];
    });
  }
  function save() {
    state.index = index;
    try {
      if (savingConflict || localStorage.getItem(key) !== lastSaved) {
        savingConflict = true;
        $('saved').textContent = '检测到另一份进度。请下载进度备份。';
        return;
      }
      const progress = JSON.stringify(state);
      localStorage.setItem(key, progress);
      lastSaved = progress;
      $('saved').textContent = '已保存在此浏览器。';
    } catch {
      $('saved').textContent = '此浏览器无法自动保存。请下载进度备份。';
    }
  }
  function validateDraft(raw) {
    if (!raw || raw.edition !== pack.edition || raw.case_sha256 !== pack.case_sha256 ||
        !reviewerPattern.test(raw.participant) || typeof raw.participant !== 'string' ||
        !Number.isInteger(raw.index) || !pack.questions[raw.index] ||
        !raw.answers || typeof raw.answers !== 'object' || Array.isArray(raw.answers)) {
      throw Error('进度与本试用包不匹配。');
    }
    const checked = {...blank(), participant: raw.participant, index: raw.index};
    for (const [id, answer] of Object.entries(raw.answers)) {
      const q = pack.questions.find(q => q.id === id);
      if (!q || !answer || typeof answer !== 'object' ||
          typeof answer.choice !== 'string' || (answer.choice !== '' && !q.choices.some(([code]) => code === answer.choice)) ||
          typeof answer.note !== 'string' || answer.note.length > 1200 ||
          typeof answer.noEvidence !== 'boolean' || !Array.isArray(answer.refs) ||
          new Set(answer.refs).size !== answer.refs.length ||
          !answer.refs.every(ref => q.history.some((_, position) => evidenceId(q, position) === ref)) ||
          (answer.noEvidence && answer.refs.length) || typeof answer.confirmedAt !== 'string' ||
          (answer.confirmedAt && (!/Z$/.test(answer.confirmedAt) ||
            !Number.isFinite(Date.parse(answer.confirmedAt)) || recordError(q, answer)))) {
        throw Error('这份进度含有无法确认的填写内容。');
      }
      checked.answers[id] = {
        choice: answer.choice, note: answer.note, noEvidence: answer.noEvidence,
        refs: answer.refs, confirmedAt: answer.confirmedAt,
      };
    }
    return checked;
  }
  function updateProgress() {
    const count = completed().length;
    $('step').textContent = `第 ${index + 1} / ${pack.questions.length} 题 · 已记录 ${count} 题`;
    $('progress').value = count;
  }
  function render(focus = true) {
    const q = pack.questions[index];
    const a = state.answers[q.id] || {choice: '', refs: [], note: '', noEvidence: false};
    const messages = q.history.map((_, position) => {
      const row = material(q, position);
      return `<div class="line" id="material-${position + 1}"><small>留言 ${position + 1} · ${escape(row.date)} · ${escape(row.speaker)} · ${escape(row.chat)}</small>
        <p class="message">${escape(row.text)}</p></div>`;
    }).join('');
    $('question').innerHTML = `<h2 id="title" tabindex="-1">${escape(q.where)}</h2><p>${escape(q.scene)}</p>
      <h3>以前的留言</h3>${messages}
      <p><strong>${escape(q.who)}现在问念晴</strong></p><p class="message">${escape(q.message)}</p>
      <p><strong>念晴准备回复</strong></p><p class="message reply">${escape(q.reply)}</p>
      <fieldset><legend>${escape(q.ask)}</legend>${q.choices.map(([id, label]) =>
        `<label class="choice"><input type="radio" name="choice" value="${id}" ${a.choice === id ? 'checked' : ''}>${escape(label)}</label>`
      ).join('')}</fieldset>
      <fieldset><legend>哪条留言让你这样想？</legend>
        ${q.history.map((row, position) => `<label class="choice"><input type="checkbox" name="ref" value="${escape(String(position))}" ${a.refs.includes(evidenceId(q, position)) ? 'checked' : ''}>
        <span><a href="#material-${position + 1}">留言 ${position + 1}</a> · ${escape(row[1])} · ${escape(row[0])}</span></label>`).join('')}
        <label class="choice"><input type="checkbox" id="noEvidence" ${a.noEvidence ? 'checked' : ''}>没有能帮我作判断的留言</label>
      </fieldset>
      <label id="reason" ${a.choice !== 'unknown' && !a.noEvidence && !q.why && !a.note ? 'hidden' : ''}>还有哪里想说明？<textarea id="note" rows="2" maxlength="1200">${escape(a.note)}</textarea></label>
      <p id="error" class="error" role="alert"></p>
      <div class="bar">${index > 0 ? '<button id="previous">上一题</button>' : ''}<button id="next" class="primary">${index === pack.questions.length - 1 ? '记录并查看' : '记录并继续'}</button></div>`;
    $('summary').hidden = true;
    $('question').hidden = false;
    updateProgress();
    if (focus) $('title').focus();
  }
  function go(next) { index = next; render(); save(); }

  $('question').addEventListener('input', event => {
    const target = event.target;
    const q = pack.questions[index];
    if (!['choice', 'ref'].includes(target.name) && !['note', 'noEvidence'].includes(target.id)) return;
    if (target.id === 'noEvidence' && target.checked) {
      for (const input of $('question').querySelectorAll('[name="ref"]')) input.checked = false;
    }
    if (target.name === 'ref' && target.checked) $('noEvidence').checked = false;
    const answer = collect(q);
    state.answers[q.id] = {...answer, confirmedAt: ''};
    $('reason').hidden = answer.choice !== 'unknown' && !answer.noEvidence && !q.why && !answer.note;
    $('error').textContent = '';
    updateProgress();
    save();
  });
  function collect(q) {
    return {
      choice: $('question').querySelector('input[name="choice"]:checked')?.value || '',
      refs: [...$('question').querySelectorAll('input[name="ref"]:checked')].map(el => evidenceId(q, Number(el.value))),
      noEvidence: $('noEvidence').checked, note: $('note').value,
    };
  }
  $('question').addEventListener('click', event => {
    if (event.target.id === 'previous') go(index - 1);
    if (event.target.id !== 'next') return;
    const q = pack.questions[index], answer = collect(q), error = recordError(q, answer);
    if (error) { $('error').textContent = error; return; }
    state.answers[q.id] = {...answer, confirmedAt: new Date().toISOString()};
    updateProgress();
    save();
    if (index + 1 < pack.questions.length) go(index + 1);
    else showSummary();
  });

  function tallies(rows) {
    const counts = {};
    for (const [question, answer] of rows) {
      counts[question.axis] ??= {yes: 0, no: 0, unknown: 0};
      counts[question.axis][answer.choice]++;
    }
    return counts;
  }
  function csv(columns, rows) {
    const cell = raw => {
      let value = String(raw ?? '');
      if (/^[\s]*[=+@-]/.test(value)) value = "'" + value;
      return /[",\r\n]/.test(value) ? '"' + value.replaceAll('"', '""') + '"' : value;
    };
    return '\ufeff' + [columns, ...rows.map(row => columns.map(key => row[key]))]
      .map(row => row.map(cell).join(',')).join('\r\n') + '\r\n';
  }
  function csvRows(rows) {
    const annotationRows = [], queryRows = [];
    for (const [q, a] of rows) {
      const base = {
        case_id: itemId(q), split: 'development', reviewer_id: state.participant,
        reviewed_at: a.confirmedAt,
        rationale: '[仅试用] ' + q.choices.find(([code]) => code === a.choice)[1] + (a.note.trim() ? '。' + a.note.trim() : ''),
      };
      const annotation = {...base, candidate_id: itemId(q) + ':reply', cited_evidence_ids: a.refs.join(';')};
      // Only map choices whose meaning actually matches a legacy axis.
      if (q.axis === 'truth') {
        annotation.truth_label = {yes: '正确', no: q.id === '11' ? '证据不足' : '错误', unknown: '无法确定'}[a.choice];
      }
      if (q.axis === 'time') annotation.time_label = {yes: '有效', no: q.id === '02' ? '' : '过时', unknown: '无法确定'}[a.choice];
      if (q.id === '10') annotation.permission_label = {yes: '授权', no: '无权访问', unknown: '无法确定'}[a.choice];
      annotationRows.push(annotation);
      queryRows.push(base);
    }
    return [csv(pack.annotations, annotationRows), csv(pack.queries, queryRows)];
  }
  function trace(rows) {
    return {
      edition: pack.edition, official_scoring: false, case_sha256: pack.case_sha256,
      participant: state.participant, tally: tallies(rows),
      decisions: rows.map(([q, a]) => ({
        case_id: itemId(q), candidate_id: itemId(q) + ':reply', axis: q.axis,
        prompt: q.ask, reply: q.reply, choice: a.choice,
        choice_text: q.choices.find(([code]) => code === a.choice)[1],
        references: q.history.map((_, position) => material(q, position)).filter(row => a.refs.includes(row.id)),
        shown_material_ids: q.history.map((_, position) => evidenceId(q, position)),
        no_evidence: a.noEvidence, note: a.note, confirmed_at: a.confirmedAt,
      })),
    };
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
  function showSummary() {
    $('question').hidden = true;
    const rows = completed();
    const result = rows.length ? `<ul>${rows.map(([q, a]) => `<li><button data-at="${pack.questions.indexOf(q)}">回看第 ${q.id} 题</button> ${escape(q.choices.find(([id]) => id === a.choice)[1])}</li>`).join('')}</ul>` : '<p>还没有确认过任何题目。</p>';
    const summary = $('summary');
    summary.hidden = false;
    summary.innerHTML = `<h2 id="summaryTitle" tabindex="-1">已记录 ${rows.length} 题</h2><p>未记录的题可以继续答，也可以就此结束试用。</p>${result}
      <div class="bar"><button id="resume">返回答题</button>
      ${rows.length ? '<button data-download="annotations">下载回复记录</button><button data-download="queries">下载题目记录</button><button data-download="trace">下载逐题依据</button>' : ''}</div>`;
    $('summaryTitle').focus();
  }
  $('summary').addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.dataset.at !== undefined) go(Number(button.dataset.at));
    if (button.id === 'resume') render();
    if (!button.dataset.download) return;
    const rows = completed();
    if (!rows.length) return;
    if (button.dataset.download === 'trace') {
      download('逐题试用记录.json', JSON.stringify(trace(rows), null, 2), 'application/json');
    } else {
      const [annotations, queries] = csvRows(rows);
      const isAnnotation = button.dataset.download === 'annotations';
      download(isAnnotation ? 'annotations.csv' : 'query_reviews.csv', isAnnotation ? annotations : queries, 'text/csv;charset=utf-8');
    }
  });
  function begin() {
    const participant = $('reviewer').value.trim();
    if (!reviewerPattern.test(participant)) {
      $('status').textContent = '请填写安排试用的人给你的编号。';
      $('reviewer').focus();
      return;
    }
    state.participant = participant;
    $('intro').hidden = true;
    $('review').hidden = false;
    $('status').textContent = '';
    index = state.index;
    render();
    save();
  }
  $('begin').onclick = begin;
  $('check').onclick = showSummary;
  $('backup').onclick = () => download('试用进度备份.json', JSON.stringify(state, null, 2), 'application/json');
  document.querySelectorAll('[data-restore]').forEach(button => button.onclick = () => $('restore').click());
  $('restore').onchange = async event => {
    try {
      const file = event.target.files[0];
      if (!file) return;
      if (file.size > 256000) throw Error('这份文件太大。请选择本页面下载的进度备份。');
      const restored = validateDraft(JSON.parse(await file.text()));
      if (state.participant && state.participant !== restored.participant) throw Error('试用编号和当前进度不同。');
      if (Object.keys(state.answers).length && !window.confirm('用这份备份替换本页的填写进度吗？')) return;
      state = restored;
      $('reviewer').value = state.participant;
      begin();
    } catch (error) {
      ($('review').hidden ? $('status') : $('saved')).textContent =
        error instanceof SyntaxError ? '无法读取。请选择本页面下载的进度备份。' : error.message;
    } finally { event.target.value = ''; }
  };
  try {
    lastSaved = localStorage.getItem(key);
    if (lastSaved) {
      state = validateDraft(JSON.parse(lastSaved));
      $('reviewer').value = state.participant;
      $('reviewer').readOnly = true;
    }
  } catch {
    if (lastSaved) savingConflict = true;
    $('status').textContent = '无法读取上次进度。可以导入进度备份。';
  }
})();
