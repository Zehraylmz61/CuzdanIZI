import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';

const base=process.env.BASE_URL||'http://auth-qa:8000';
assert.equal(new URL(base).hostname,'auth-qa','Bu kayıt testi yalnız izole auth-qa veritabanında çalışır.');
const browser=await chromium.launch({headless:true});
const context=await browser.newContext({viewport:{width:1440,height:1000},locale:'tr-TR'});
const page=await context.newPage();page.setDefaultTimeout(30000);
const errors=[];page.on('pageerror',e=>errors.push(e.message));
const email=`alice-${Date.now()}@example.test`,password='Browser-test-2026';let documentId;
try {
  await page.goto(base);await page.locator('#auth-content').waitFor({state:'visible'});
  assert.equal(await page.locator('#app-shell').isVisible(),false);
  await page.screenshot({path:'/artifacts/auth-login-desktop.png',fullPage:true});
  await page.locator('#register-tab').click();await page.locator('#auth-name').fill('Ayşe Test');
  await page.locator('#auth-email').fill(email);await page.locator('#auth-password').fill(password);
  await page.locator('#auth-confirm').fill('Not-the-same');await page.locator('#auth-submit').click();
  await page.getByText('Şifreler aynı olmalı.',{exact:true}).waitFor();
  await page.locator('#auth-confirm').fill(password);await page.locator('#auth-submit').click();
  await page.locator('#app-shell').waitFor({state:'visible'});await page.getByText('Ayşe Test',{exact:true}).waitFor();
  await page.waitForFunction(()=>document.querySelector('#item-count').textContent==='0 harcama kalemi');
  const cookies=await context.cookies();const session=cookies.find(c=>c.name==='fintrack_session');
  assert(session?.httpOnly && session.sameSite==='Lax');assert.equal(await page.evaluate(()=>localStorage.length),0);
  await page.locator('[data-open-upload]').first().click();await page.locator('#manual-entry').click();
  await page.locator('#receipt-merchant').fill('Hesaba özel deneme');
  await page.locator('.item-description').fill('meyve suyu');await page.locator('.item-amount').fill('39.90');
  await page.locator('.item-category').selectOption('Gıda');
  await page.waitForFunction(()=>document.querySelector('.item-row')?.dataset.pending!=='true');
  const saved=page.waitForResponse(r=>r.url().endsWith('/api/receipts/confirm')&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Harcamaları kaydet',exact:true}).click();const response=await saved;
  assert.equal(response.status(),201);documentId=(await response.json()).document_id;
  await page.locator('#upload-dialog').waitFor({state:'hidden'});
  await page.getByText('Hesaba özel deneme').first().waitFor();
  await page.reload();await page.locator('#app-shell').waitFor({state:'visible'});
  await page.getByText('Hesaba özel deneme').first().waitFor();
  await page.screenshot({path:'/artifacts/auth-account-desktop.png',fullPage:true});
  await page.locator('#logout-button').click();await page.locator('#auth-content').waitFor({state:'visible'});
  assert.equal((await page.request.get(base+'/api/expenses')).status(),401);
  await page.locator('#auth-email').fill(email);await page.locator('#auth-password').fill('Wrong-password');
  await page.locator('#auth-submit').click();await page.getByText('E-posta adresi veya şifre hatalı.',{exact:true}).waitFor();
  await page.locator('#auth-password').fill(password);await page.locator('#auth-submit').click();
  await page.locator('#app-shell').waitFor({state:'visible'});await page.getByText('Hesaba özel deneme').first().waitFor();
  // A separate browser account cannot access this user's document or totals.
  const other=await browser.newContext({viewport:{width:390,height:844},locale:'tr-TR'});const second=await other.newPage();
  second.on('pageerror',e=>errors.push(e.message));
  await second.goto(base);await second.locator('#auth-content').waitFor({state:'visible'});
  assert(await second.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await second.locator('#register-tab').click();await second.screenshot({path:'/artifacts/auth-register-mobile.png',fullPage:true});
  await second.locator('#auth-name').fill('İkinci Hesap');await second.locator('#auth-email').fill(`bob-${Date.now()}@example.test`);
  await second.locator('#auth-password').fill(password);await second.locator('#auth-confirm').fill(password);await second.locator('#auth-submit').click();
  await second.locator('#app-shell').waitFor({state:'visible'});await second.waitForFunction(()=>document.querySelector('#item-count').textContent==='0 harcama kalemi');
  assert.equal((await (await second.request.get(base+'/api/summary')).json()).total_cents,0);
  assert.equal((await second.request.get(`${base}/api/documents/${documentId}`)).status(),404);
  assert(await second.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await second.screenshot({path:'/artifacts/auth-account-mobile.png',fullPage:true});
  await second.locator('#logout-button').click();await second.locator('#auth-content').waitFor({state:'visible'});await other.close();
  const state=await context.storageState();await writeFile('/artifacts/auth-qa-session.json',JSON.stringify({email,state,documentId}));
  // Persist only the QA session for a subsequent container-restart test.
  assert.deepEqual(errors,[]);console.log(JSON.stringify({passed:true,registration:true,login:true,logout:true,reload:true,account_isolation:true,mobile:true,production_records_touched:0}));
} catch(error){await page.screenshot({path:'/artifacts/auth-failure.png',fullPage:true});throw error;}
finally {await browser.close();}
