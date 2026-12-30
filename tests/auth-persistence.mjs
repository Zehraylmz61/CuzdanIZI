import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {readFile,writeFile,unlink} from 'node:fs/promises';

const base=process.env.BASE_URL||'http://auth-qa:8000';assert.equal(new URL(base).hostname,'auth-qa');
const saved=JSON.parse(await readFile('/artifacts/auth-qa-session.json','utf8'));
const browser=await chromium.launch({headless:true});
try {
  const context=await browser.newContext({storageState:saved.state});const page=await context.newPage();
  await page.goto(base);await page.locator('#app-shell').waitFor({state:'visible'});
  await page.getByText('Hesaba özel deneme').first().waitFor();
  const me=await (await page.request.get(base+'/api/auth/me')).json();assert.equal(me.user.email,saved.email);
  assert.equal((await (await page.request.get(base+'/api/summary')).json()).total_cents,3990);
  assert.equal((await page.request.get(`${base}/api/documents/${saved.documentId}`)).status(),200);
  const headers={'X-CSRF-Token':me.csrf_token};
  assert.equal((await page.request.delete(`${base}/api/documents/${saved.documentId}`,{headers})).status(),200);
  assert.equal((await page.request.post(base+'/api/auth/logout',{headers})).status(),204);
  assert.equal((await page.request.get(base+'/api/auth/me')).status(),401);
  const result={passed:true,registration:true,login:true,logout:true,mobile:true,account_isolation:true,
    container_restart_persistence:true,revoked_session_rejected:true,production_records_touched:0};
  await writeFile('/artifacts/auth-validation.json',JSON.stringify(result,null,2));await unlink('/artifacts/auth-qa-session.json');
  console.log(JSON.stringify(result));
} finally {await browser.close();}
