export async function signIn(page,base) {
  await page.goto(base);
  const qa=new URL(base).hostname==='auth-qa';
  const email=process.env.FINTRACK_TEST_EMAIL||(qa?`flow-${Date.now()}@example.test`:null);
  const password=process.env.FINTRACK_TEST_PASSWORD||(qa?'Browser-test-2026':null);
  if(!email||!password)throw new Error('Giriş için FINTRACK_TEST_EMAIL ve FINTRACK_TEST_PASSWORD belirtin veya auth-qa ortamını kullanın.');
  await page.locator('#auth-content').waitFor({state:'visible'});
  if(qa && !process.env.FINTRACK_TEST_EMAIL){
    await page.locator('#register-tab').click();await page.locator('#auth-name').fill('Tarayıcı Testi');
    await page.locator('#auth-confirm').fill(password);
  }
  await page.locator('#auth-email').fill(email);await page.locator('#auth-password').fill(password);
  const result=page.waitForResponse(r=>r.url().includes('/api/auth/')&&r.request().method()==='POST');
  await page.locator('#auth-submit').click();const response=await result;
  if(!response.ok())throw new Error('Tarayıcı testi hesabına giriş yapılamadı.');
  const data=await response.json();await page.context().setExtraHTTPHeaders({'X-CSRF-Token':data.csrf_token});
  await page.locator('#app-shell').waitFor({state:'visible'});
}
