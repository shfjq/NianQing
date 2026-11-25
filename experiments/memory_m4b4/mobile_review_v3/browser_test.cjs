// Real HTTPS loopback; only synthetic numbered drafts. No cloud, phones or chat accounts.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const https = require('node:https');
const {execFileSync} = require('node:child_process');
const {chromium, webkit, devices} = require('playwright');
const JSZip = require('jszip');

const root = fs.mkdtempSync(path.join(os.tmpdir(), 'nq-mobile-test-'));
const dir = path.join(__dirname, 'release');
const desktop = path.resolve(__dirname, '../focused_review_v3/trial/index.html');
const zip = path.join(dir,'念晴手机试用-静态网站.zip');
const useWebKit = process.argv.includes('--webkit');
const android = devices['Pixel 7'], ios = devices['iPhone 13'];
const profiles = [
  ['Android Chrome',android,''],
  ['iOS Safari',ios,''],
  ['微信',android,' MicroMessenger/8.0.55'],
  ['QQ',ios,' QQ/9.1.0'],
];
let server, url, count = 0;
const methods = new Set();
async function check(label, fn) {
  await fn();
  count++;
  console.log('PASS',label);
}
async function serve() {
  const site = await JSZip.loadAsync(fs.readFileSync(zip));
  // Ephemeral localhost certificate for secure-context APIs.
  execFileSync('openssl',['req','-x509','-newkey','rsa:2048','-keyout',root+'/key','-out',root+'/cert',
    '-days','1','-nodes','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost'],{stdio:'ignore'});
  const publicFiles = new Map();
  for (const [name, file] of Object.entries(site.files)) publicFiles.set(name, await file.async('nodebuffer'));
  const mime = {html:'text/html; charset=utf-8',js:'text/javascript; charset=utf-8',css:'text/css',txt:'text/plain'};
  server = https.createServer({key:fs.readFileSync(root+'/key'),cert:fs.readFileSync(root+'/cert')},(req,res)=>{
    methods.add(req.method);
    // Reference pages are outside the service-worker scope, only in this loopback harness.
    if (req.url === '/desktop' || req.url === '/qr') return res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'}).end(
      fs.readFileSync(req.url === '/desktop' ? desktop : path.join(dir,'制作手机入口二维码.html')));
    const name = req.url === '/trial/' ? 'index.html' : req.url.replace(/^\/trial\//,'');
    if (!site.file(name) || req.method !== 'GET') return res.writeHead(404).end();
    res.writeHead(200,{'Content-Type':mime[name.split('.').pop()],'Cache-Control':'no-cache'});
    res.end(publicFiles.get(name));
  });
  await new Promise((resolve,reject)=>server.once('error',reject).listen(0,'127.0.0.1',resolve));
  url = 'https://localhost:' + server.address().port + '/trial/';
}
function launchOptions() {
  return useWebKit ? {} : {executablePath:process.env.CHROME_BIN || '/usr/bin/chromium',args:['--no-sandbox','--ignore-certificate-errors']};
}
async function begin(page,id) {
  await page.locator('#reviewer').fill(id);
  await page.locator('#begin').click();
  await page.locator('#topic').waitFor();
}
async function saved(page) {
  await page.waitForFunction(()=>document.querySelector('#saved').textContent === '已保存在此浏览器');
}
async function fileFrom(page,button) {
  const wait = page.waitForEvent('download');
  await page.locator(button).click();
  const result = await wait;
  return fs.readFileSync(await result.path());
}
async function tools(page) {
  if (!(await page.locator('#tools').evaluate(el=>el.open))) await page.locator('#tools summary').click();
}
async function choose(page,value) {
  await page.locator('[name=choice][value='+value+']').check();
  await page.locator('[name=ref]').first().check();
  if (value === 'unknown') await page.locator('#note').fill('合成试用，材料不足。');
}
async function layout(page) {
  const sizes = await page.evaluate(()=>({
    width:document.documentElement.clientWidth, scroll:document.documentElement.scrollWidth,
    height:document.querySelector('#next').getBoundingClientRect().height,
  }));
  assert(sizes.width >= sizes.scroll && sizes.height >= 44,JSON.stringify(sizes));
  await page.locator('#next').scrollIntoViewIfNeeded();
  assert(await page.locator('#next').evaluate(el=>{
    const r=el.getBoundingClientRect();
    return el.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
  }));
}
async function parity(browser,files) {
  const ctx = await browser.newContext({acceptDownloads:true,ignoreHTTPSErrors:true});
  try {
    const page = await ctx.newPage();
    await page.goto(new URL('/desktop',url).href);
    await page.locator('#restore').setInputFiles({name:'synthetic.json',mimeType:'application/json',
      buffer:await files.file('试用进度备份.json').async('nodebuffer')});
    await page.locator('#check').click();
    for (const [name,b] of [['annotations.csv','annotations'],['query_reviews.csv','queries'],['逐题试用记录.json','trace']]) {
      assert.deepEqual(await fileFrom(page,'[data-download='+b+']'),await files.file(name).async('nodebuffer'));
    }
  } finally { await ctx.close(); }
}
async function profile(browser, name,device,suffix,profileIndex) {
  const ctx = await browser.newContext({...device, userAgent:device.userAgent+suffix, acceptDownloads:true,ignoreHTTPSErrors:true});
  const share = profileIndex < 2; // Explicitly simulated file sharing, including a cancelled share.
  await ctx.addInitScript(allowed=>{
    Object.defineProperty(navigator,'canShare',{configurable:true,value:allowed ? data=>data.files?.[0]?.type==='application/zip' : undefined});
    Object.defineProperty(navigator,'share',{configurable:true,value:allowed ? async data=>{
      if (!window.__shareCount) {window.__shareCount=1;throw new DOMException('Cancelled','AbortError');}
      if (window.__shareDeny) throw new DOMException('Denied','NotAllowedError');
      window.__shared=[data.files[0].name,data.files[0].size];
    } : undefined});
  },share);
  const page = await ctx.newPage();
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  try {
    const id = 'TEST_ONLY_'+profileIndex;
    await page.goto(url);
    await check(name+' 入口、离线准备、内置浏览器指引',async()=>{
      assert.equal(await page.locator('#embedded').isVisible(),Boolean(suffix));
      await begin(page,id);
      await page.waitForFunction(()=>navigator.serviceWorker.controller && document.querySelector('#offline').textContent.includes('已备好'));
      assert.equal(await page.locator('input:checked').count(),0);
      await page.locator('#next').click();
      assert.match(await page.locator('#error').innerText(),/选择/);
    });
    await check(name+' 竖屏、小屏、横屏与长文本',async()=>{
      for (const size of [device.viewport,{width:320,height:568},{width:740,height:360}]) {
        await page.setViewportSize(size);
        await layout(page);
      }
      await page.setViewportSize(device.viewport);
      await choose(page,'unknown');
      await page.locator('#note').fill('长文字'.repeat(400));
      await saved(page);
      await layout(page);
      if (profileIndex===0) await page.screenshot({path:root+'/question.png',fullPage:true});
    });
    await check(name+' 逐次保存、刷新、离线重开、草稿无确认时间',async()=>{
      await ctx.setOffline(true);
      await page.goto(url+'?from=chat');
      await page.reload();
      await begin(page,id);
      assert.equal((await page.locator('#note').inputValue()).length,1200);
      await page.locator('#overview').click();
      assert.match(await page.locator('#sumTitle').innerText(),/0 \/ 12/);
      assert.equal(await page.locator('#getZip').count(),0);
      await page.locator('[data-at="0"]').click();
      await page.locator('#next').click();
      await saved(page);
      assert.match(await page.locator('#step').innerText(),/第 2/);
      await tools(page);
      await page.locator('#switchId').click();
      await begin(page,id+'B');
      assert.equal(await page.locator('input:checked').count(),0);
      assert.match(await page.locator('#step').innerText(),/已确认 0/);
    });
    await check(name+' 进度导入导出、编号隔离及无效备份',async()=>{
      await tools(page);await page.locator('#switchId').click();
      await begin(page,id);
      await tools(page);
      const data=await fileFrom(page,'#backup');
      const draft=JSON.parse(data);
      assert.equal(draft.participant,id);
      assert.equal(draft.index,1);
      assert.equal(draft.answers['01'].choice,'unknown');
      await page.locator('#restore').setInputFiles({name:'bad.json',mimeType:'application/json',
        buffer:Buffer.from(JSON.stringify({...draft,participant:id+'B'}))});
      await page.waitForFunction(()=>document.querySelector('#toolStatus').textContent.includes('编号不同'));
      const bad=JSON.parse(data);
      bad.answers['01'].refs=['other'];
      await page.locator('#restore').setInputFiles({name:'bad.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(bad))});
      await page.waitForFunction(()=>document.querySelector('#toolStatus').textContent.includes('无法确认'));
      page.once('dialog',dialog=>dialog.accept());
      await page.locator('#restore').setInputFiles({name:'restore.json',mimeType:'application/json',buffer:data});
      await page.waitForFunction(()=>document.querySelector('#toolStatus').textContent.includes('已导入'));
    });
    await check(name+' 修改撤销确认、补齐十二题及实际 ZIP 内容',async()=>{
      await page.locator('#prev').click();
      await choose(page,'no');
      await page.locator('#overview').click();
      assert.match(await page.locator('#sumTitle').innerText(),/0 \/ 12/);
      await page.locator('[data-at="0"]').click();
      for (let i=0;i<12;i++) {
        await choose(page,['unknown','yes','no'][i%3]);
        await page.locator('#next').click();
      }
      const bytes=await fileFrom(page,'#getZip');
      const files=await JSZip.loadAsync(bytes,{checkCRC32:true});
      assert.deepEqual(Object.keys(files.files).sort(),['annotations.csv','query_reviews.csv','试用进度备份.json','逐题试用记录.json'].sort());
      const trace=JSON.parse(await files.file('逐题试用记录.json').async('string'));
      assert.equal(trace.decisions.length,12);
      assert(trace.decisions.every(d=>d.references.length===1 && d.confirmed_at.endsWith('Z')));
      assert.equal(trace.official_scoring,false);
      await parity(browser,files);
    });
    await check(name+' 分享或手动交回、取消与无上传',async()=>{
      if (share) {
        await page.locator('#share').click();
        assert.match(await page.locator('#sendStatus').innerText(),/取消/);
        await page.locator('#share').click();
        const [filename,size]=await page.evaluate(()=>window.__shared);
        assert(filename.includes(id) && size>1000);
        await page.evaluate(()=>{window.__shareDeny=true;});
        await page.locator('#share').click();
        assert.match(await page.locator('#sendStatus').innerText(),/手动发送/);
        assert(await page.locator('#getZip').isVisible());
      } else {
        assert.equal(await page.locator('#share').count(),0);
        assert.match(await page.locator('#sendStatus').innerText(),/手动/);
      }
      assert.deepEqual(errors,[]);
      assert.deepEqual([...methods],['GET']);
    });
  } finally { await ctx.close(); }
}
async function extras(engine,browser) {
  const options={...launchOptions(),ignoreHTTPSErrors:true,viewport:{width:360,height:640},acceptDownloads:true};
  const userDir=root+'/persistent';
  let ctx=await engine.launchPersistentContext(userDir,options);
  try {
    const page=await ctx.newPage();await page.goto(url);await begin(page,'TEST_ONLY_RESTART');
    await page.waitForFunction(()=>navigator.serviceWorker.controller);
    await choose(page,'no');await saved(page);
    const second=await ctx.newPage();await second.goto(url);await begin(second,'TEST_ONLY_RESTART');
    await choose(second,'yes');await saved(second);
    await page.locator('[name=choice][value=unknown]').check();
    await page.waitForFunction(()=>document.querySelector('#saved').textContent.includes('另一页'));
    await tools(page);
    const data=JSON.parse(await fileFrom(page,'#backup'));
    assert.equal(data.answers['01'].choice,'unknown');
  } finally {await ctx.close();}
  await check('同编号多标签冲突保留备份、关闭整个浏览器后离线恢复',async()=>{
    ctx=await engine.launchPersistentContext(userDir,options);
    try {
      await ctx.setOffline(true);
      const page=await ctx.newPage();await page.goto(url);await begin(page,'TEST_ONLY_RESTART');
      assert(await page.locator('[name=choice][value=yes]').isChecked());
      assert.equal(await page.locator('#progress').getAttribute('value'),'0');
    } finally {await ctx.close();}
  });
  await check('浏览器禁止使用本地数据库时不冒充已保存',async()=>{
    const ctx=await browser.newContext({ignoreHTTPSErrors:true});
    try {
      await ctx.addInitScript(()=>Object.defineProperty(window,'indexedDB',{value:undefined,configurable:true}));
      const page=await ctx.newPage();await page.goto(url);
      await page.locator('#reviewer').fill('TEST_ONLY_NOSTORE');await page.locator('#begin').click();
      assert.match(await page.locator('#entryStatus').innerText(),/无法安全/);
      assert(await page.locator('#review').isHidden());
    } finally {await ctx.close();}
  });
  await check('二维码离线生成 PNG，拒绝夹带编号的链接',async()=>{
    const page=await browser.newPage({ignoreHTTPSErrors:true});
    try {
      await page.goto(new URL('/qr',url).href);
      await page.context().setOffline(true);
      await page.locator('#url').fill('https://example.org/trial/?reviewer=TEST_ONLY');
      await page.locator('#make').click();
      assert(!(await page.locator('#save').isVisible()));
      await page.locator('#url').fill('https://example.org/trial/');
      await page.locator('#make').click();
      const png=await fileFrom(page,'#save');
      assert.equal(png.subarray(1,4).toString(),'PNG');
      fs.writeFileSync(root+'/synthetic-qr.png',png);
    } finally {await page.close();}
  });
}
(async()=>{
  await serve();
  const engine=useWebKit ? webkit : chromium;
  const browser=await engine.launch(launchOptions());
  try {
    for (const [i,[name,device,suffix]] of profiles.entries()) await profile(browser,name,device,suffix,i);
    await extras(engine,browser);
    console.log(count+' passed; '+browser.browserType().name()+' '+browser.version()+'; '+root);
  } finally {await browser.close();server.close();}
})().catch(error=>{console.error(error);if(server)server.close();process.exitCode=1;});
