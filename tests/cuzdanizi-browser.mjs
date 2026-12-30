import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {signIn} from './browser-auth.mjs';

const base=process.env.BASE_URL||'http://auth-qa:8000';assert.equal(new URL(base).hostname,'auth-qa');
const browser=await chromium.launch({headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000},locale:'tr-TR'});
page.setDefaultTimeout(30000);const errors=[];page.on('pageerror',e=>errors.push(e.message));
const shot=name=>page.screenshot({path:`/artifacts/${name}.png`,fullPage:true,animations:'disabled'});
try {
  await page.goto(base);await page.locator('#auth-content').waitFor({state:'visible'});
  assert.match(await page.title(),/^CüzdanİZİ/);
  assert.equal(await page.locator('.auth-story .brand-name').textContent(),'CüzdanİZİ');
  await page.getByRole('heading',{name:'Harcamalarının izini sür, bütçeni yönet.',exact:true}).waitFor();
  assert.equal(await page.locator('.auth-story-footer').textContent(),'CüzdanİZİ · Harcamalarına daha net bir bakış.');
  for(const text of ['KENDİ HESABIN, KENDİ BÜTÇEN','Her şey sana ait bir alanda.','Paranın hikâyesini'])
    assert(!(await page.locator('body').innerText()).includes(text));
  await page.waitForFunction(()=>[...document.querySelectorAll('.brandmark img')].every(img=>img.complete&&img.naturalWidth>0));
  assert.match(await page.locator('.auth-story .brand-name').evaluate(el=>getComputedStyle(el).fontFamily),/Georgia/);
  await shot('cuzdanizi-login-desktop');
  await page.locator('#register-tab').click();await page.getByRole('heading',{name:'CüzdanİZİ’ye hoş geldin.',exact:true}).waitFor();
  await shot('cuzdanizi-register-desktop');
  await signIn(page,base);
  const account=await (await page.request.get(base+'/api/auth/me')).json();
  assert.equal(await page.locator('#user-name').textContent(),account.user.display_name);
  assert.equal(await page.locator('#user-email').count(),0);
  assert(!(await page.locator('#sidebar').innerText()).includes(account.user.email));
  assert.equal(await page.locator('#sidebar .brand-name').textContent(),'CüzdanİZİ');
  assert.equal(await page.locator('#sidebar .leaf').count(),0);
  assert.equal(await page.locator('#sidebar [data-view="experiments"]').count(),0);
  assert.equal(await page.locator('#sidebar .nav').count(),3);
  assert.equal(await page.locator('#app-shell footer').count(),0);
  assert.equal(await page.locator('#app-shell a[href="/docs"]').count(),0);
  assert.equal(await page.locator('.sidebar-note strong').textContent(),'Her fiş bir iz, her iz bir kontrol.');
  for(const text of ['FinTrack','BÜTÇENİN BÜYÜK RESMİ','Her fiş bir detay. Birlikte anlamlı bir bütün.',
                    'HER KALEM YERLİ YERİNDE','Kayıtlarını incele, belgelerin ayrıntılarına ulaş.',
                    'BELGELERİNDEN GELEN YANITLAR','Sayılar kayıtlarından, açıklamalar ilgili kaynaklardan.'])
    assert(!(await page.locator('body').innerText()).includes(text),text);
  assert.match(await page.locator('.hint').innerText(),/deterjan Ev ve temizlik\. CüzdanİZİ/);
  await shot('cuzdanizi-overview-desktop');
  await page.locator('[data-view="expenses"]').click();assert.equal(await page.locator('#breadcrumb').textContent(),'Harcamalar');
  assert.equal(await page.locator('#view-expenses .eyebrow').count(),0);
  await page.locator('[data-view="assistant"]').click();assert.equal(await page.locator('#view-assistant .eyebrow').count(),0);
  await page.locator('#question').fill('Meyve suyu hangi kategoride?');await page.locator('#chat-form button').click();
  await page.locator('.message:not(.user) strong').filter({hasText:'CüzdanİZİ'}).waitFor();
  await shot('cuzdanizi-assistant-desktop');
  await page.locator('[data-view="overview"]').click();await page.locator('#sidebar-toggle').click();
  await page.waitForFunction(()=>Math.abs(document.querySelector('#sidebar').getBoundingClientRect().width-86)<1);
  assert.equal(await page.locator('#sidebar .brandmark img').isVisible(),true);
  await page.locator('#sidebar-toggle').click();
  await page.setViewportSize({width:390,height:844});
  await page.waitForFunction(()=>document.querySelector('#sidebar').getBoundingClientRect().right<=1);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await shot('cuzdanizi-overview-mobile');
  await page.locator('#sidebar-toggle').click();
  await page.waitForFunction(()=>document.querySelector('#sidebar').getBoundingClientRect().left>=-1);
  assert(!(await page.locator('#sidebar').innerText()).includes(account.user.email));
  await shot('cuzdanizi-sidebar-mobile');await page.keyboard.press('Escape');
  await page.locator('#logout-button').click();await page.locator('#auth-content').waitFor({state:'visible'});
  await page.locator('#register-tab').click();assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await shot('cuzdanizi-register-mobile');
  assert.deepEqual(errors,[]);
  const result={passed:true,brand:'CüzdanİZİ',logo_loaded:true,elegant_wordmark:true,requested_copy:true,
    sidebar_name_only:true,laboratory_menu_removed:true,footer_removed:true,desktop_and_mobile:true,
    auth_and_chat_preserved:true,production_records_touched:0};
  await writeFile('/artifacts/cuzdanizi-validation.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result));
} catch(error){await shot('cuzdanizi-failure');throw error;}
finally{await browser.close();}
