import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {signIn} from './browser-auth.mjs';

const base=process.env.BASE_URL||'http://app:8000';
const browser=await chromium.launch({headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000},locale:'tr-TR'});
page.setDefaultTimeout(60000);
const errors=[];page.on('pageerror',e=>errors.push(e.message));
try {
  await signIn(page,base);
  assert.equal(await page.locator('#sidebar [data-view="experiments"]').count(),0);
  const reports=await (await page.request.get(base+'/api/reports')).json();
  assert.equal(reports.classification.deployment.version,7);
  assert.equal(reports.classification.labels.length,12);
  assert.equal(reports.classification.additional_data.ner_labeled_rows,1700);
  assert.equal(reports.ocr_finetuning.production_selected,true);
  assert.equal(reports.ocr_finetuning.split_counts.test,949);
  assert(reports.ocr_finetuning.adapted_test.cer<reports.ocr_finetuning.baseline_test.cer);
  assert.equal(reports.real_receipt_v7.passed,true);
  for(const [description,category] of [
    ['Adidas Ultraboost kadın koşu ayakkabısı 39','Giyim'],
    ['Maybelline mat likit ruj 6 ml','Sağlık'],
    ['Loreal fondöten 30 ml','Sağlık'],['FT',null]]){
    const answer=await (await page.request.post(base+'/api/classify',{data:{description}})).json();
    assert.equal(answer.category,category);
  }
  await page.screenshot({path:'/artifacts/context-v7-lab.png',fullPage:true});
  await page.locator('[data-view="overview"]').click();
  await page.getByRole('button',{name:'Fiş / fatura ekle'}).click();
  await page.getByText('Fiş metnini yapıştır',{exact:true}).click();
  await page.locator('#receipt-text').fill('TEST MARKET\n26.11.2026\nT.BUĞDYUNLUEKMEK350G *43,00\nUzun saplı paslanmaz ekmek bıçağı *100,00\nQZXUNKNOWN 984375 *5,00\nTOPLAM 148,00');
  const response=page.waitForResponse(r=>r.url().endsWith('/api/receipts/preview-text')&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Metni analiz et',exact:true}).click();
  const result=await (await response).json();
  await page.locator('#confirm-form').waitFor({state:'visible'});
  assert.equal(await page.locator('.item-row').count(),3);
  assert.deepEqual(await page.locator('.item-category').evaluateAll(xs=>xs.map(x=>x.value)),['Gıda','Ev ve temizlik','']);
  assert.deepEqual(result.items.slice(0,2).map(x=>x.method),['contextual_ml','contextual_ml']);
  assert.equal(result.items[2].category,null);
  await page.screenshot({path:'/artifacts/context-v7-receipt.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.screenshot({path:'/artifacts/context-v7-mobile.png',fullPage:true});
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({passed:true,saved_documents:0,items:result.items.map(x=>({description:x.description,category:x.category,method:x.method,confidence:x.confidence}))}));
} finally {await browser.close();}
