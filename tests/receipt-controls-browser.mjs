import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {signIn} from './browser-auth.mjs';

const base=process.env.BASE_URL||'http://auth-qa:8000';
assert.equal(new URL(base).hostname,'auth-qa');
const browser=await chromium.launch({headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000},locale:'tr-TR'});
page.setDefaultTimeout(30000);
const errors=[];page.on('pageerror',e=>errors.push(e.message));
let documentId,confirmRequests=0,releaseClassification;
try {
  await signIn(page,base);
  page.on('request',request=>{if(request.method()==='POST'&&request.url().endsWith('/api/receipts/confirm'))confirmRequests++;});
  await page.locator('[data-open-upload]').first().click();
  const token=Date.now();
  await page.route('**/api/receipts/preview?ocr_engine=paddleocr',route=>route.fulfill({json:{
    merchant:'Kategori kontrol testi',date:'2026-11-29',text:`UI_CATEGORY_${token}\nMEYVE SUYU 35,00\nQZXUNKNOWN 65,00\nTOPLAM 100,00`,
    document_total_cents:10000,
    warnings:['Belge yönü ürün/fiyat yerleşimiyle kontrol edilip yeniden okundu.',
              '6 satır tekrar okundu ancak güvenle düzeltilemedi.',
              'Kalem toplamı eski bir tutarla uyuşmuyor.'],
    items:[{description:'MEYVE SUYU',category:'Gıda',amount_cents:3500},
           {description:'QZXUNKNOWN',category:null,amount_cents:6500,needs_review:true}],
  }}));
  await page.locator('#receipt-file').setInputFiles({name:'receipt.png',mimeType:'image/png',buffer:Buffer.from('mock image')});
  await page.locator('#confirm-form').waitFor({state:'visible'});
  const save=page.locator('#save-receipt'),categories=page.locator('.item-category');
  assert.equal(await save.isDisabled(),true);
  assert.equal(await page.locator('#receipt-warnings').innerText(),'');
  await page.locator('#confirm-form').evaluate(form=>form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
  assert.equal(confirmRequests,0);
  await categories.nth(1).selectOption('Diğer');assert.equal(await save.isEnabled(),true);
  await categories.first().selectOption('');assert.equal(await save.isDisabled(),true);
  await categories.first().selectOption('Gıda');assert.equal(await save.isEnabled(),true);
  await page.locator('#add-item').click();assert.equal(await save.isDisabled(),true);
  await page.locator('.item-remove').last().click();assert.equal(await save.isEnabled(),true);
  await page.locator('.item-amount').first().fill('50.00');
  assert.equal(await page.locator('#receipt-warnings p').count(),1);
  assert.match(await page.locator('#receipt-warnings').innerText(),/115,00.*100,00.*uyuşmuyor/);
  assert.equal(await save.isDisabled(),true);
  await page.locator('#accept-mismatch').check();assert.equal(await save.isEnabled(),true);
  await page.locator('.item-amount').first().fill('35.00');
  assert.equal(await page.locator('#receipt-warnings p').count(),0);
  assert.equal(await page.locator('#accept-mismatch').isChecked(),false);
  assert.equal(await save.isEnabled(),true);
  await page.route('**/api/classify',async route=>{
    await new Promise(resolve=>{releaseClassification=resolve;});
    await route.fulfill({json:{category:null,needs_review:true,reason:'Kategoriyi seç.'}});
  });
  await page.locator('.item-description').first().fill('QZXOTHER');
  await categories.first().focus();
  await page.waitForFunction(()=>document.querySelector('.item-row').dataset.pending==='true');
  assert.equal(await save.isDisabled(),true);
  await page.waitForFunction(()=>document.querySelector('.item-row').dataset.pending==='true');
  // Wait until Playwright has received the classification request before releasing its response.
  while(!releaseClassification)await page.waitForTimeout(10);
  releaseClassification();
  await page.waitForFunction(()=>document.querySelector('.item-row').dataset.pending==='false');
  assert.equal(await categories.first().inputValue(),'');assert.equal(await save.isDisabled(),true);
  await categories.first().selectOption('Gıda');assert.equal(await save.isEnabled(),true);
  const saved=page.waitForResponse(r=>r.url().endsWith('/api/receipts/confirm')&&r.request().method()==='POST');
  await save.click();const response=await saved;assert.equal(response.status(),201);
  documentId=(await response.json()).document_id;
  await page.locator('#upload-dialog').waitFor({state:'hidden'});
  await page.locator('#recent-table th').first().waitFor();
  assert.equal(await page.locator('#recent-table th').count(),5);
  await page.locator('[data-view="expenses"]').click();
  assert.equal(await page.locator('#expense-table th').count(),5);
  assert(!(await page.locator('#expense-table').innerText()).includes('Durum'));
  assert(!(await page.locator('#view-expenses').innerText()).includes('Geçmiş yetersiz'));
  assert(!(await page.locator('#view-expenses').innerText()).includes('Anomali durumu kayıt anındaki'));
  const rejected=await page.request.post(base+'/api/receipts/confirm',{data:{merchant:'Eksik kategori',date:'2026-11-29',
    text:'',items:[{description:'Ürün',amount_cents:100,category:''}]}});
  assert.equal(rejected.status(),422);
  assert.deepEqual(errors,[]);
  await page.screenshot({path:'/artifacts/receipt-controls-expenses.png',fullPage:true});
  console.log('Required categories, pending classification, add/remove rows, live mismatch warning, safe save, server validation, and status-free tables passed.');
} finally {
  releaseClassification?.();
  if(documentId)await page.request.delete(`${base}/api/documents/${documentId}`);
  await browser.close();
}
