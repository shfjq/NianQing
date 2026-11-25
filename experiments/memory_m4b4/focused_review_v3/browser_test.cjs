// Scripted UI checks. All written records are synthetic and remain outside the release.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const {chromium} = require('playwright');

const out = process.argv[2] || '/tmp/nianqing-focused-review-check';
const html = fs.readFileSync(path.join(__dirname, 'trial', 'index.html'));
const server = http.createServer((request, response) => {
  if (request.url !== '/') return response.writeHead(404).end();
  response.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'}).end(html);
});

async function main() {
  fs.mkdirSync(out, {recursive: true});
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const url = 'http://127.0.0.1:' + server.address().port + '/';
  const browser = await chromium.launch({executablePath: process.argv[3] || '/usr/bin/chromium', args: ['--no-sandbox']});
  const context = await browser.newContext({acceptDownloads: true});
  const page = await context.newPage();
  const results = [], errors = [], requests = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => requests.push(request.url()));
  const run = async (name, test) => {
    await test();
    results.push(name);
    console.log('PASS', name);
  };
  async function download(button, name) {
    const promise = page.waitForEvent('download');
    await page.locator(button).click();
    const result = await promise;
    assert.equal(result.suggestedFilename(), name);
    const filename = path.join(out, name);
    await result.saveAs(filename);
    return fs.readFileSync(filename, 'utf8');
  }
  try {
    await page.goto(url);
    await page.locator('#reviewer').fill('TEST_ONLY');
    await page.locator('#begin').click();
    await run('Single main decision with named speaker, scene and nearby evidence', async () => {
      assert.match(await page.locator('#question').innerText(), /任宇（大学同学）现在问念晴/);
      assert.equal(await page.locator('#question legend').count(), 2);
      assert.equal(await page.locator('#question input[name=choice]').count(), 3);
      assert.equal(await page.locator('#question input:checked').count(), 0);
      assert.equal(await page.locator('input[type=number]').count(), 0);
      assert(!/候选编号|统计计数|revision|scope|SQLite/.test(await page.locator('body').innerText()));
      await page.locator('#next').click();
      assert.match(await page.locator('#error').innerText(), /选择/);
      await page.locator('#check').click();
      assert.equal(await page.locator('[data-download]').count(), 0);
      await page.locator('#resume').click();
    });
    await run('Unknown requires its own reason and unconfirmed work stays out', async () => {
      await page.locator('[name=choice][value=unknown]').check();
      await page.locator('#noEvidence').check();
      await page.locator('#next').click();
      assert.match(await page.locator('#error').innerText(), /拿不准/);
      await page.locator('#note').fill('TEST_ONLY：保留不确定，不推断错误。');
      await page.locator('#check').click();
      assert.match(await page.locator('#summaryTitle').innerText(), /已记录 0 题/);
      await page.locator('#resume').click();
      await page.locator('#next').click();
    });
    await run('Partial export keeps unknown separate and leaves unrelated columns blank', async () => {
      await page.locator('#check').click();
      const trace = JSON.parse(await download('[data-download=trace]', '逐题试用记录.json'));
      assert.equal(trace.official_scoring, false);
      assert.equal(trace.decisions.length, 1);
      assert.equal(trace.decisions[0].choice, 'unknown');
      assert.equal(trace.decisions[0].no_evidence, true);
      assert.deepEqual(trace.decisions[0].references, []);
      assert.deepEqual(trace.tally.identity, {yes: 0, no: 0, unknown: 1});
      const csv = await download('[data-download=annotations]', 'annotations.csv');
      assert(csv.startsWith('\ufeffcandidate_id,case_id,split,reviewer_id,'));
      const [head, row] = csv.trim().split('\r\n');
      const fields = head.split(','), values = row.split(',');
      for (const field of ['truth_label', 'identity_count', 'identity_correct', 'outcome_label']) {
        assert.equal(values[fields.indexOf(field)], '');
      }
      assert.match(csv, /\[仅试用\]/);
    });
    await run('Returning to edit invalidates confirmation, but preserves draft on reload', async () => {
      await page.locator('#summary [data-at="0"]').click();
      assert(await page.locator('[name=choice][value=unknown]').isChecked());
      await page.locator('[name=choice][value=no]').check();
      await page.locator('[name=ref][value="1"]').check();
      assert.equal(await page.locator('#noEvidence').isChecked(), false);
      await page.locator('#check').click();
      assert.equal(await page.locator('[data-download]').count(), 0);
      await page.reload();
      assert.equal(await page.locator('#reviewer').inputValue(), 'TEST_ONLY');
      await page.locator('#begin').click();
      assert(await page.locator('[name=choice][value=no]').isChecked());
      assert(await page.locator('[name=ref][value="1"]').isChecked());
    });
    await run('Backup respects edition and rejects references to another item', async () => {
      const backup = JSON.parse(await download('#backup', '试用进度备份.json'));
      backup.answers['01'].refs = ['focused-usability-v3:99:留言1'];
      await page.locator('#restore').setInputFiles({name: 'wrong.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(backup))});
      await page.waitForFunction(() => document.querySelector('#saved').textContent.includes('无法确认'));
      const other = await browser.newContext();
      try {
        const restored = await other.newPage();
        await restored.goto(url);
        await restored.locator('#restore').setInputFiles(path.join(out, '试用进度备份.json'));
        assert.equal(await restored.locator('[name=choice]:checked').inputValue(), 'no');
        assert.equal(await restored.locator('[name=ref]:checked').inputValue(), '1');
      } finally { await other.close(); }
    });
    await run('Complete all cases offline and read back exact citation and tally', async () => {
      await context.setOffline(true);
      for (let i = 0; i < 12; i++) {
        if (i === 0) await page.locator('[name=ref][value="1"]').uncheck();
        await page.locator('[name=choice][value=no]').check();
        await page.locator('[name=ref][value="0"]').check();
        await page.locator('#next').click();
      }
      assert.match(await page.locator('#summaryTitle').innerText(), /已记录 12 题/);
      const trace = JSON.parse(await download('[data-download=trace]', '逐题试用记录.json'));
      assert.equal(trace.decisions.length, 12);
      const counts = {};
      for (const decision of trace.decisions) {
        assert.equal(decision.choice, 'no');
        assert.equal(decision.references.length, 1);
        const record = decision.references[0];
        assert.equal(record.id, decision.case_id + ':留言1');
        assert(record.speaker && record.date && record.text && record.chat);
        assert(decision.confirmed_at.endsWith('Z'));
        counts[decision.axis] ??= {yes: 0, no: 0, unknown: 0};
        counts[decision.axis].no++;
      }
      assert.deepEqual(trace.tally, counts);
      const a = await download('[data-download=annotations]', 'annotations.csv');
      const q = await download('[data-download=queries]', 'query_reviews.csv');
      assert.equal(a.trim().split('\r\n').length, 13);
      assert.equal(q.trim().split('\r\n').length, 13);
      await context.setOffline(false);
      assert.deepEqual(errors, []);
      assert(requests.every(request => request === url));
    });
    await run('Narrow screen can read and complete without horizontal scrolling', async () => {
      await page.setViewportSize({width: 390, height: 844});
      await page.locator('#summary [data-at="0"]').click();
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    });
    fs.writeFileSync(path.join(out, 'browser-results.json'), JSON.stringify({passed: results, errors, browser: browser.version()}, null, 2));
  } finally {
    await browser.close();
    server.close();
  }
}
main().catch(error => { console.error(error); server.close(); process.exitCode = 1; });
