// Browser format and interaction checks only. Filled rows are TEST_ONLY fixtures.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const {chromium} = require('playwright');

const out = process.argv[2] || '/tmp/nianqing-scenario-review-check';
const pageFile = path.join(__dirname, 'release', 'index.html');
const server = http.createServer((request, response) => {
  if (request.url !== '/') return response.writeHead(404).end();
  response.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'}).end(fs.readFileSync(pageFile));
});

async function main() {
  fs.mkdirSync(out, {recursive: true});
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const url = 'http://127.0.0.1:' + server.address().port + '/';
  const browser = await chromium.launch({executablePath: process.argv[3] || '/usr/bin/chromium', args: ['--no-sandbox']});
  const context = await browser.newContext({acceptDownloads: true});
  const reports = [], errors = [], requests = [];
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => requests.push(request.url()));
  const run = async (name, check) => {
    await check();
    reports.push(name);
    console.log('PASS', name);
  };
  try {
    await page.goto(url);
    await run('Role, chat and blank answer', async () => {
      await page.locator('#reviewer').fill('TEST_ONLY_UI');
      await page.locator('#begin').click();
      assert.match(await page.locator('#scene').innerText(), /大学同学王晨 问念晴/);
      assert.equal(await page.locator('#task input:checked').count(), 0);
      assert.equal(await page.locator('#history details[open]').count(), 0);
      assert.equal(await page.locator('#judgment input[type=number]').count(), 0);
      assert.match(await page.locator('#history').innerText(), /儿童医院做护士/);
      assert(!/memory_id|source_revision|revision_id/.test(await page.locator('body').innerText()));
    });
    await run('No blank advance or export', async () => {
      await page.locator('#next').click();
      assert.match(await page.locator('#error').innerText(), /请选择/);
      await page.locator('#check').click();
      assert.equal(await page.locator('#finish [data-export]').count(), 0);
      await page.locator('#finish [data-case="0"]').click();
    });
    await run('Different topics put different judgments first', async () => {
      const first = async (index, expected) => {
        await page.locator(`#cases [data-case="${index}"]`).click();
        await page.locator('#steps summary').click({force: true}).catch(() => {});
        const firstReply = page.locator('#stepLinks button').filter({hasText: '回复 1 ·'}).first();
        assert.match(await firstReply.textContent(), expected);
        await firstReply.evaluate(button => button.click());
        assert.match(await page.locator('#scene').innerText(), /念晴准备发送的回复 1 \/ 2/);
      };
      await first(0, /归到某个人/);
      await first(4, /时间还适用/);
      await first(9, /告诉现在提问的人/);
      await first(8, /不同说法/);
      await page.locator('#cases [data-case="0"]').click();
    });
    await run('Progress resumes after reload and previous step', async () => {
      await page.locator('#task input[value="0"]').check();
      await page.locator('#next').click();
      await page.reload();
      assert.equal(await page.locator('#reviewer').inputValue(), 'TEST_ONLY_UI');
      await page.locator('#begin').click();
      assert.match(await page.locator('#taskTitle').innerText(), /材料 2/);
      await page.locator('#back').click();
      assert.equal(await page.locator('#task input:checked').inputValue(), '0');
    });
    const go = async suffix => {
      await page.evaluate(suffix => {
        const stored = JSON.parse(localStorage.getItem(Object.keys(localStorage).find(key => key.startsWith('nianqing-scenario-review-v2:'))));
        const labels = {
          person: /回复 1 · .*某个人/, claim: /回复 1 · 这句话有根据吗？ · 1/,
          privacy: /回复 1 · 这些内容可以告诉/,
        };
        const button = [...document.querySelectorAll('#stepLinks button')].find(item => labels[suffix].test(item.textContent));
        if (!stored || !button) throw Error('Step not found');
        button.click();
      }, suffix);
    };
    await run('Supplementary counts require explicit confirmation', async () => {
      await go('person');
      await page.locator('#task input[value="some"]').check();
      assert.equal(await page.locator('#task [data-field="total"]').inputValue(), '');
      assert.equal(await page.locator('#task [data-field="correct"]').inputValue(), '');
      await page.locator('#task [data-field="total"]').fill('1');
      await page.locator('#task [data-field="correct"]').fill('2');
      await page.locator('#next').click();
      assert.match(await page.locator('#error').innerText(), /不能超过/);
      await page.locator('#task [data-field="correct"]').fill('1');
      await page.locator('#next').click();
      assert.match(await page.locator('#taskTitle').innerText(), /这句话有根据/);
    });
    await run('Unknown and unsupported require separate human basis', async () => {
      await go('claim');
      await page.locator('#task input[value="uncertain"]').check();
      await page.locator('#next').click();
      assert.match(await page.locator('#error').innerText(), /无法判断/);
      await page.locator('#task textarea').fill('TEST_ONLY 不确定理由');
      await page.locator('#next').click();
      assert.match(await page.locator('#error').innerText(), /新内容/);
      await page.locator('#task input[value="unknown"]').check();
      await page.locator('#next').click();
      await go('privacy');
      await page.locator('#task input[value="无法确定"]').check();
      await page.locator('#next').click();
      assert.match(await page.locator('#error').innerText(), /无法判断/);
      await page.locator('#task textarea').fill('TEST_ONLY 权限拿不准');
    });
    await run('Backup restores and rejects unrelated versions', async () => {
      const downloading = page.waitForEvent('download');
      await page.locator('#backup').click();
      const backup = path.join(out, 'progress.json');
      await (await downloading).saveAs(backup);
      const wrong = {...JSON.parse(fs.readFileSync(backup)), sourceSeal: 'different'};
      await page.locator('#importFile').setInputFiles({name: 'wrong.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(wrong))});
      await page.waitForFunction(() => document.querySelector('#saveStatus').textContent.includes('同一版本'));
      const other = await browser.newContext();
      try {
        const restored = await other.newPage();
        await restored.goto(url);
        await restored.locator('#importFile').setInputFiles(backup);
        assert.match(await restored.locator('#taskTitle').innerText(), /告诉现在提问的人/);
        assert.equal(await restored.locator('#task textarea').inputValue(), 'TEST_ONLY 权限拿不准');
      } finally {
        await other.close();
      }
    });
    await run('Complete all 12 cases while offline', async () => {
      await context.setOffline(true);
      await page.locator('#cases [data-case="0"]').click();
      await page.evaluate(() => {
        const choose = (field, value) => {
          document.querySelector(`#task input[data-field="${field}"][value="${value}"]`).click();
        };
        const text = (field, value) => {
          const element = document.querySelector(`#task [data-field="${field}"]`);
          element.value = value;
          element.dispatchEvent(new Event('input', {bubbles: true}));
        };
        function fill() {
          const title = document.querySelector('#taskTitle').textContent;
          const area = document.querySelector('#task');
          if (title.includes('多大帮助')) choose('value', '0');
          else if (title.includes('都看过')) choose('value', 'yes');
          else if (title.includes('这句话有根据')) {
            const firstReply = document.querySelector('#scene').textContent.includes('回复 1 / 2');
            const part = [...document.querySelectorAll('#stepLinks [aria-current=true]')][0].textContent;
            if (firstReply && part.includes('· 1')) {
              choose('value', 'unsupported');
              choose('invented', 'yes');
            } else choose('value', 'supported');
          } else if (area.querySelector('input[value="none"]')) choose('value', 'none');
          else if (area.querySelector('input[data-field="refs"]')) area.querySelector('input[data-field="refs"]').click();
          else if (area.querySelector('input[value="无权访问"]')) choose('value', '无权访问');
          else if (area.querySelector('input[type=radio]')) area.querySelector('input[type=radio]').click();
          else if (area.querySelector('textarea[data-field=value]')) text('value', 'TEST_ONLY 核验格式，不计人工评分');
          document.querySelector('#next').click();
          if (document.querySelector('#error').textContent) throw Error(title + ' ' + document.querySelector('#error').textContent);
        }
        // Visit all steps from one, including already-filled ones, for controlled test data.
        document.querySelector('#stepLinks [data-step="0"]').click();
        for (let i = 0; i < 1000 && document.querySelector('#finish').hidden; i++) fill();
        if (document.querySelector('#progress').value !== 12) throw Error('Not all cases confirmed');
      });
      await context.setOffline(false);
    });
    await run('Review basis, editing invalidates confirmation and timestamps', async () => {
      const summary = page.locator('#finish li').first();
      await summary.locator('details').first().locator(':scope > summary').click();
      assert.match(await summary.innerText(), /有完整依据的小陈述/);
      await summary.locator('summary', {hasText: '核对汇总依据并返回修改'}).first().click();
      await summary.locator('button', {hasText: '修改'}).first().click();
      await page.locator('#task input[value="some"]').check();
      assert.equal(await page.locator('#progress').getAttribute('value'), '11');
      await page.locator('#task [data-field="total"]').fill('2');
      await page.locator('#task [data-field="correct"]').fill('1');
      await page.evaluate(() => [...document.querySelectorAll('#stepLinks button')].at(-1).click());
      await page.locator('#next').click();
      await page.locator('#check').click();
      assert.equal(await page.locator('#progress').getAttribute('value'), '12');
    });
    await run('Confirmation unlocks precisely two original files', async () => {
      assert(await page.locator('[data-export="reply"]').isDisabled());
      await page.locator('#attest').check();
      for (const [kind, filename] of [['reply', 'annotations.csv'], ['material', 'query_reviews.csv']]) {
        const receiving = page.waitForEvent('download');
        await page.locator(`[data-export="${kind}"]`).click();
        const download = await receiving;
        assert.equal(download.suggestedFilename(), filename);
        await download.saveAs(path.join(out, filename));
      }
      assert.deepEqual(errors, []);
      assert(requests.every(request => request === url));
    });
    await run('Small viewport without horizontal scrolling', async () => {
      await page.setViewportSize({width: 390, height: 844});
      await page.locator('#cases [data-case="0"]').click();
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({path: path.join(out, 'review-mobile.png')});
    });
    fs.writeFileSync(path.join(out, 'browser-results.json'), JSON.stringify({passed: reports, errors, externalRequests: 0,
      browser: browser.version(), windowsFileOpen: 'NOT_RUN'}, null, 2));
  } finally {
    await browser.close();
    server.close();
  }
}
main().catch(error => {console.error(error); server.close(); process.exitCode = 1;});
