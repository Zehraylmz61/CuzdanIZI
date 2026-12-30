import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {signIn} from './browser-auth.mjs';

const base=process.env.BASE_URL||'http://auth-qa:8000';
assert.equal(new URL(base).hostname,'auth-qa');
const browser=await chromium.launch({headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000},locale:'tr-TR'});
const errors=[];page.on('pageerror',e=>errors.push(e.message));
try {
  await page.route('**/api/health',async route=>{
    const response=await route.fetch(),data=await response.json();
    await route.fulfill({response,json:{...data,assistant_provider:'openai',openai_enabled:true}});
  });
  await page.goto(base);await signIn(page,base);
  await page.locator('[data-view="assistant"]').click();
  assert.equal(await page.locator('#assistant-mode').count(),0);
  let fallback=false;
  await page.route('**/api/chat',route=>route.fulfill({json:{
    answer:fallback?'Yerel hesaplanan harcamanız 59,90 TL. [kb:budget:1:0]':'Harcamanız 59,90 TL. [kb:budget:1:0] [doc:7:0] <script>bad()</script>',
    provider:fallback?'local':'openai',facts:{total_cents:5990},sources:[],
    warning:fallback?'OpenAI yanıtı alınamadı. Yerel hesaplama ve kaynaklar kullanıldı.':null,
  }}));
  await page.locator('#question').fill('Bu ay ne kadar harcadım?');
  await page.locator('#chat-form button').click();
  await page.locator('.message:not(.user) strong').filter({hasText:'CüzdanİZİ'}).waitFor();
  assert(!(await page.locator('#view-assistant').innerText()).includes('ChatGPT / OpenAI'));
  assert.equal(await page.locator('#chat-log script').count(),0);
  assert((await page.locator('#chat-log').innerText()).includes('<script>bad()</script>'));
  assert(!(await page.locator('#chat-log').innerText()).includes('[kb:'));
  assert(!(await page.locator('#chat-log').innerText()).includes('[doc:'));
  fallback=true;
  await page.locator('#question').fill('Gıda harcamam ne kadar?');
  await page.locator('#chat-form button').click();
  await page.getByText('OpenAI yanıtı alınamadı. Yerel hesaplama ve kaynaklar kullanıldı.',{exact:true}).waitFor();
  assert.equal(await page.locator('.message:not(.user) strong').last().innerText(),'✧ CüzdanİZİ');
  assert(!(await page.locator('#chat-log').innerText()).includes('[kb:'));
  const panel=await page.locator('#view-assistant').boundingBox();
  const main=await page.locator('#app-shell main').boundingBox();
  assert(Math.abs((panel.x+panel.width/2)-(main.x+main.width/2))<2);
  await page.screenshot({path:'/artifacts/assistant-openai-ui.png',fullPage:true});
  assert.deepEqual(errors,[]);
  await page.locator('#logout-button').click();
  console.log('Brand-only heading, escaped response, local fallback, and centered assistant passed (mock API).');
} finally {await browser.close();}
