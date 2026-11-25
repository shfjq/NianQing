// Test only. Execute the document extracted from the signed APK without an HTTP server.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const JSZip=require('jszip');
const out=process.argv[2];
if (!out || fs.existsSync(out)) throw Error('Supply a new temporary output directory.');
const root=path.resolve(__dirname,'..');
async function main(){
 const zip=await JSZip.loadAsync(fs.readFileSync(path.join(root,'release/NianQing-Memory-Reviewer-1.0.0-test2.apk')));
 const html=await zip.file('assets/review.html').async('string');
 const old=fs.readFileSync(path.join(root,'../scenario_review_v2/release/index.html'),'utf8');
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:360,height:740},acceptDownloads:true});
  const main='https://appassets.androidplatform.net/review/index.html';
  await page.context().setOffline(true);
  const visited=[];
  await page.route('**/*',route=>{
   visited.push(route.request().url());
   if(route.request().url()===main)return route.fulfill({contentType:'text/html',body:html});
   if(route.request().url()==='https://trial.invalid/original')return route.fulfill({contentType:'text/html',body:old});
   return route.abort();
  });
  await page.addInitScript(()=>{
   let owner='';
   const send=fn=>(...args)=>JSON.stringify(fn(...args));
   window.Reviewer={
    openSession:send((id,create)=>{owner=id;return JSON.parse(localStorage.getItem('mock:'+id)|| (create?'{"draft":"","revision":0}':'{"error":"missing"}'));}),
    closeSession:send(()=>{owner='';return {};}),
    lastReviewer:send(()=>({id:''})),
    saveDraft:send((id,revision,draft)=>{
     const prev=JSON.parse(localStorage.getItem('mock:'+id)||'{"revision":0}');
     if(id!==owner||revision!==prev.revision) return {error:'conflict'};
     const row={revision:revision+1,draft}; localStorage.setItem('mock:'+id,JSON.stringify(row));return row;
    }),
    offerExport:send((id,revision,draft,a,q)=>{window.syntheticExport={draft,a,q};return {};}),
   };
  });
  await page.goto(main);
  assert.equal(await page.evaluate(()=>location.href),main);
  assert.equal(await page.evaluate(()=>navigator.onLine),false);
  const begin=async(id,button)=>{await page.locator('#reviewer').fill(id);await page.locator('#'+button).click();};
  await begin('TEST_ONLY_UI','begin');
  await page.locator('#task input[value="0"]').check();
  await page.locator('#next').click();
  await page.reload();
  await begin('TEST_ONLY_UI','resume');
  assert.match(await page.locator('#progressText').innerText(),/本题 2 \//);
  await page.locator('#home').click();
  await begin('TEST_ONLY_OTHER','begin');
  assert.equal(await page.locator('#task input:checked').count(),0);
  await page.locator('#check').click();
  assert.equal(await page.locator('#attest').count(),0);
  await page.locator('#home').click();
  await begin('TEST_ONLY_UI','resume');
  await page.locator('#back').click();
  const driver=fs.readFileSync(path.join(__dirname,'drive.js'),'utf8');
  for(let n=0;n<750 && await page.locator('#finish').isHidden();n++) await page.evaluate(driver);
  assert.equal(await page.locator('#progress').getAttribute('value'),'12');
  assert(await page.locator('[data-export]').isDisabled());
  await page.locator('#attest').check();await page.locator('[data-export]').click();
  const result=await page.evaluate(()=>window.syntheticExport);
  fs.mkdirSync(out);
  fs.writeFileSync(path.join(out,'progress_backup.json'),result.draft);
  assert(visited.every(u=>u===main));
  await page.goto('https://trial.invalid/original');
  await page.locator('#importFile').setInputFiles(path.join(out,'progress_backup.json'));
  await page.locator('#check').click();await page.locator('#attest').check();
  for(const [button,name,body] of [['reply','annotations.csv',result.a],['material','query_reviews.csv',result.q]]){
   const download=page.waitForEvent('download');
   await page.locator('[data-export='+button+']').click();
   await (await download).saveAs(path.join(out,name));
   assert.deepEqual(fs.readFileSync(path.join(out,name)),Buffer.from(body));
  }
  assert(visited.every(u=>u===main || u==='https://trial.invalid/original'));
  console.log('PASS: APK document, partial reload, ID separation, completion gate, 12 confirmations, original V2 byte-exact CSV pair.');
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
