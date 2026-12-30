import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {signIn} from './browser-auth.mjs';

const base=process.env.BASE_URL||'http://auth-qa:8000';
assert.equal(new URL(base).hostname,'auth-qa','Görsel test verisi yalnız izole QA ortamına yazılır.');
const browser=await chromium.launch({headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1050},locale:'tr-TR'});
page.setDefaultTimeout(30000);
const errors=[];page.on('pageerror',e=>errors.push(e.message));
const documents=[];
const screenshot=name=>page.screenshot({path:`/artifacts/${name}.png`,fullPage:true,animations:'disabled'});
try {
  await page.goto(base);await page.locator('#auth-content').waitFor({state:'visible'});
  await screenshot('redesign-login');
  await signIn(page,base);
  for(const [i,[date,description,amount,category]] of [
    ['2026-06-12','market alışverişi',421250,'Gıda'],['2026-07-15','İstanbulkart yükleme',150000,'Ulaşım'],
    ['2026-08-10','internet faturası',65000,'Fatura'],['2026-09-16','restoran yemeği',86500,'Restoran'],
    ['2026-10-19','kıyafet alışverişi',215000,'Giyim'],['2026-11-20','meyve suyu',28750,'Gıda']].entries()){
    const response=await page.request.post(base+'/api/receipts/confirm',{data:{merchant:'Arayüz test kaydı',date,
      text:`UI_THEME_${Date.now()}_${i}`,items:[{description,amount_cents:amount,category}],document_total_cents:amount}});
    assert.equal(response.status(),201);documents.push((await response.json()).document_id);
  }
  await page.reload();await page.locator('#app-shell').waitFor({state:'visible'});
  await page.waitForFunction(()=>document.querySelector('#doc-count').textContent==='6');
  assert.deepEqual(await page.locator('#period-months option').allTextContents(),
    ['Ocak','Şubat','Mart','Nisan','Mayıs','Haziran','Temmuz','Ağustos','Eylül','Ekim','Kasım','Aralık']);
  for(const [month,end,total,count] of [
    ['06','2026-06-30',421250,1],['11','2026-11-30',28750,1],['02','2026-02-28',0,0]]) {
    const summary=page.waitForResponse(r=>r.url().includes(`/api/summary?start=2026-${month}-01&end=${end}`));
    await page.locator('#period').selectOption(`month-${month}`);
    assert.equal((await (await summary).json()).total_cents,total);
    await page.waitForFunction(n=>document.querySelector('#doc-count').textContent===String(n),count);
    assert.equal(await page.locator('#recent-table tbody tr').count(),count);
  }
  await page.locator('#period').selectOption('all');
  await page.waitForFunction(()=>document.querySelector('#doc-count').textContent==='6');
  const palette=await page.evaluate(()=>['--burgundy','--rose','--olive'].map(k=>getComputedStyle(document.documentElement).getPropertyValue(k).trim().toUpperCase()));
  assert.deepEqual(palette,['#290109','#D5A5AE','#555B20']);
  assert.equal(Math.round((await page.locator('#sidebar').boundingBox()).width),264);
  await screenshot('redesign-overview-desktop');
  await page.locator('#sidebar-toggle').click();
  await page.waitForFunction(()=>Math.abs(document.querySelector('#sidebar').getBoundingClientRect().width-86)<1);
  assert.equal(await page.locator('#sidebar-toggle').getAttribute('aria-expanded'),'false');
  await page.locator('[data-view="assistant"]').click();
  assert.equal(await page.locator('#breadcrumb').textContent(),'Finans asistanı');
  await screenshot('redesign-assistant-collapsed');
  await page.reload();await page.locator('#app-shell').waitFor({state:'visible'});
  assert(await page.locator('body').evaluate(el=>el.classList.contains('sidebar-collapsed')));
  await page.locator('#sidebar-toggle').focus();await page.keyboard.press('Enter');
  await page.waitForFunction(()=>Math.abs(document.querySelector('#sidebar').getBoundingClientRect().width-264)<1);
  await page.locator('[data-view="expenses"]').click();
  assert.equal(await page.locator('#expense-table tbody tr').count(),6);
  await page.locator('#category-filter').selectOption('Gıda');assert.equal(await page.locator('#expense-table tbody tr').count(),2);
  await page.locator('#category-filter').selectOption('');
  await page.locator('#expense-table [data-document]').first().click();await page.locator('#document-dialog').waitFor({state:'visible'});
  await page.locator('#document-dialog [data-close]').click();
  await screenshot('redesign-expenses-desktop');
  await page.locator('[data-view="overview"]').click();await page.locator('[data-open-upload]').first().click();
  await page.locator('#sample-receipt').click();await page.locator('#confirm-form').waitFor({state:'visible'});
  assert.equal(await page.locator('.item-row').count(),3);
  assert.deepEqual(await page.locator('.item-category').evaluateAll(xs=>xs.map(x=>x.value)),['Gıda','Gıda','Ev ve temizlik']);
  await screenshot('redesign-receipt-desktop');
  await page.locator('#upload-dialog [data-close]').click();
  assert.equal(await page.locator('#sidebar [data-view="experiments"]').count(),0);
  await page.locator('[data-view="overview"]').click();
  await page.setViewportSize({width:390,height:844});
  await page.waitForFunction(()=>document.querySelector('#sidebar').getBoundingClientRect().right<=1&&document.querySelector('#app-shell main').getBoundingClientRect().left===0);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.equal(await page.locator('#sidebar').evaluate(el=>el.inert),true);
  await screenshot('redesign-overview-mobile');
  await page.locator('#sidebar-toggle').click();
  await page.waitForFunction(()=>document.querySelector('#sidebar').getBoundingClientRect().left>=-1);
  assert.equal(await page.locator('#sidebar-toggle').getAttribute('aria-expanded'),'true');
  assert.equal(await page.locator('#app-shell main').evaluate(el=>el.inert),true);
  await screenshot('redesign-menu-mobile');
  const first=page.locator('#sidebar a').first(),last=page.locator('#sidebar .nav').last();
  await first.focus();await page.keyboard.press('Shift+Tab');assert(await last.evaluate(el=>el===document.activeElement));
  await page.keyboard.press('Tab');assert(await first.evaluate(el=>el===document.activeElement));
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#sidebar-toggle').getAttribute('aria-expanded'),'false');
  assert.equal(await page.locator('#app-shell main').evaluate(el=>el.inert),false);
  assert(await page.locator('#sidebar-toggle').evaluate(el=>el===document.activeElement));
  await page.locator('#sidebar-toggle').click();await page.locator('[data-view="expenses"]').click();
  assert.equal(await page.locator('#sidebar-backdrop').isVisible(),false);
  assert.equal(await page.locator('#view-expenses').isVisible(),true);
  await page.locator('#sidebar-toggle').click();await page.locator('#sidebar-backdrop').click({position:{x:365,y:420}});
  assert.equal(await page.locator('#sidebar-backdrop').isVisible(),false);
  await page.locator('#sidebar-toggle').click();await page.setViewportSize({width:1024,height:900});
  await page.waitForFunction(()=>!matchMedia('(max-width: 900px)').matches&&!document.querySelector('#app-shell main').inert);
  assert.equal(await page.locator('#app-shell main').evaluate(el=>el.inert),false);
  assert.equal(await page.locator('#sidebar-backdrop').isVisible(),false);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
  const result={passed:true,palette,desktop_collapse:true,preference_persists:true,mobile_drawer:true,
    keyboard_focus_trap:true,escape_and_backdrop:true,responsive_resize:true,existing_views:true,receipt_preview:true,
    production_records_touched:0};
  await writeFile('/artifacts/ui-redesign-validation.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result));
} catch(error){await page.screenshot({path:'/artifacts/redesign-failure.png',fullPage:true});throw error;}
finally {
  for(const id of documents)await page.request.delete(`${base}/api/documents/${id}`);
  await browser.close();
}
