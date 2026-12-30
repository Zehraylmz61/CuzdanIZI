const $ = s => document.querySelector(s);
const money = cents => new Intl.NumberFormat('tr-TR', {style:'currency', currency:'TRY'}).format(cents / 100);
const esc = text => String(text ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const assistantText = text => String(text ?? '').replace(/[ \t]*\[(?:kb|doc):[^\]\r\n]+\]/gi, '').trim();
const itemReason = text => String(text ?? '').replace('Eğitilmiş model ürün açıklamasındaki kelime ve karakter bağlamını kullandı.', '').trim();
const dateTR = value => new Intl.DateTimeFormat('tr-TR').format(new Date(`${value}T12:00:00`));
const isoToday = () => new Intl.DateTimeFormat('en-CA', {timeZone:'Europe/Istanbul',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
let categories = [], expenses = [], receipt = null, activeDocument = null, toastTimer;
let csrfToken=null,sessionUser=null,authMode='login',authEpoch=0;
const initialChat=$('#chat-log').innerHTML;

// Presentation state only: desktop icon rail and mobile navigation drawer.
const sidebarMedia=window.matchMedia('(max-width: 900px)');
let sidebarCollapsed=false;
try {sidebarCollapsed=localStorage.getItem('fintrack.sidebar.collapsed')==='true';} catch {}
function syncSidebar() {
  const mobile=sidebarMedia.matches,opened=document.body.classList.contains('sidebar-mobile-open');
  document.body.classList.toggle('sidebar-collapsed',sidebarCollapsed);
  $('#sidebar').inert=mobile&&!opened;
  document.querySelector('#app-shell main').inert=mobile&&opened;
  $('#sidebar-backdrop').hidden=!mobile||!opened;
  const expanded=mobile?opened:!sidebarCollapsed;
  const label=mobile?(opened?'Menüyü kapat':'Menüyü aç'):(expanded?'Menüyü daralt':'Menüyü genişlet');
  $('#sidebar-toggle').setAttribute('aria-expanded',String(expanded));
  $('#sidebar-toggle').setAttribute('aria-label',label);$('#sidebar-toggle').title=label;
}
function closeSidebar(returnFocus=false) {
  document.body.classList.remove('sidebar-mobile-open');syncSidebar();
  if(returnFocus)$('#sidebar-toggle').focus();
}
$('#sidebar-toggle').addEventListener('click',()=>{
  if(sidebarMedia.matches){document.body.classList.toggle('sidebar-mobile-open');syncSidebar();if(document.body.classList.contains('sidebar-mobile-open'))$('#sidebar-close').focus();}
  else {sidebarCollapsed=!sidebarCollapsed;try {localStorage.setItem('fintrack.sidebar.collapsed',String(sidebarCollapsed));} catch {}syncSidebar();}
});
$('#sidebar-close').addEventListener('click',()=>closeSidebar(true));
$('#sidebar-backdrop').addEventListener('click',()=>closeSidebar(true));
sidebarMedia.addEventListener('change',()=>closeSidebar());
document.addEventListener('keydown',event=>{
  if(!sidebarMedia.matches||!document.body.classList.contains('sidebar-mobile-open'))return;
  if(event.key==='Escape'){event.preventDefault();closeSidebar(true);return;}
  if(event.key==='Tab'){
    const controls=[...$('#sidebar').querySelectorAll('a[href],button:not([disabled])')].filter(el=>el.getClientRects().length);
    const first=controls[0],last=controls.at(-1);
    if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}
    else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
  }
});
syncSidebar();

function authError(message='') {$('#auth-error').textContent=message;$('#auth-error').hidden=!message;}
function setAuthMode(mode) {
  authMode=mode;const registering=mode==='register';authError();
  $('#auth-title').textContent=registering?'CüzdanİZİ’ye hoş geldin.':'Tekrar hoş geldin.';
  $('#auth-subtitle').textContent=registering?'Hesabını oluştur, bütçeni takip etmeye başla.':'Harcamalarına kaldığın yerden devam et.';
  $('#auth-submit').textContent=registering?'Hesap oluştur':'Giriş yap';
  for(const id of ['auth-name','auth-confirm']) {$("#"+id+'-label').hidden=!registering;$('#'+id).required=registering;}
  for(const [id,selected] of [['login-tab',!registering],['register-tab',registering]]) {$('#'+id).classList.toggle('selected',selected);$('#'+id).setAttribute('aria-pressed',String(selected));}
  $('#auth-password').autocomplete=registering?'new-password':'current-password';
  $('#auth-password').value='';$('#auth-confirm').value='';$('#auth-password').type='password';
  $('#toggle-password').textContent='Göster';$('#toggle-password').setAttribute('aria-pressed','false');
}
function showAuth(message='') {
  closeSidebar();
  authEpoch++;csrfToken=null;sessionUser=null;expenses=[];categories=[];receipt=null;activeDocument=null;
  document.querySelectorAll('dialog[open]').forEach(d=>d.close());
  for(const id of ['recent-table','expense-table','category-chart','monthly-chart','experiments-content','document-info','document-text','receipt-items','ocr-edit-text','receipt-text']) {const el=$('#'+id);if('value' in el)el.value='';else el.textContent='';}
  $('#chat-log').innerHTML=initialChat;$('#question').value='';$('#receipt-file').value='';
  for(const id of ['total','top-amount','preview-total'])$('#'+id).textContent=money(0);
  $('#doc-count').textContent='0';$('#item-count').textContent='0 harcama kalemi';$('#anomaly-count').textContent='0';
  $('#top-category').textContent='Henüz kayıt yok';$('#anomaly-caption').textContent='';
  for(const id of ['receipt-merchant','receipt-date'])$('#'+id).value='';
  for(const id of ['receipt-warnings','ocr-region-lines','ocr-layout-lines','excluded-lines','upload-status'])$('#'+id).textContent='';
  $('#toast').hidden=true;resetUpload();
  $('#period').value='all';$('#expense-search').value='';$('#category-filter').innerHTML='<option value="">Tüm kategoriler</option>';
  $('#app-shell').hidden=true;$('#auth-view').hidden=false;$('#auth-loading').hidden=true;$('#auth-content').hidden=false;
  document.body.classList.add('auth-active');setAuthMode('login');authError(message);
}
async function enterAccount(data) {
  authEpoch++;csrfToken=data.csrf_token;sessionUser=data.user;
  $('#auth-password').value='';$('#auth-confirm').value='';
  $('#user-name').textContent=sessionUser.display_name;
  $('#user-avatar').textContent=sessionUser.display_name[0].toLocaleUpperCase('tr-TR');
  $('#auth-view').hidden=true;$('#app-shell').hidden=false;document.body.classList.remove('auth-active');
  changeView('overview');await init();
}
$('#login-tab').addEventListener('click',()=>setAuthMode('login'));
$('#register-tab').addEventListener('click',()=>setAuthMode('register'));
$('#toggle-password').addEventListener('click',()=>{const showing=$('#auth-password').type==='password';$('#auth-password').type=showing?'text':'password';$('#toggle-password').textContent=showing?'Gizle':'Göster';$('#toggle-password').setAttribute('aria-pressed',String(showing));});
$('#auth-form').addEventListener('submit',async e=>{
  e.preventDefault();authError();
  if(authMode==='register' && $('#auth-password').value!==$('#auth-confirm').value){authError('Şifreler aynı olmalı.');$('#auth-confirm').focus();return;}
  const controls=['auth-submit','login-tab','register-tab'];controls.forEach(id=>$('#'+id).disabled=true);
  try {
    const body={email:$('#auth-email').value.trim(),password:$('#auth-password').value};
    if(authMode==='register')body.display_name=$('#auth-name').value.trim();
    await enterAccount(await post('/auth/'+authMode,body));
  } catch(error){authError(error.message);} finally {controls.forEach(id=>$('#'+id).disabled=false);}
});
$('#logout-button').addEventListener('click',async()=>{
  $('#logout-button').disabled=true;
  try {await post('/auth/logout',{});location.replace('/');}
  catch(error){if(!sessionUser)location.replace('/');else toast(error.message);}
  finally {$('#logout-button').disabled=false;}
});

async function api(path, options = {}) {
  const epoch=authEpoch,headers=new Headers(options.headers||{});
  if(csrfToken && !['GET','HEAD'].includes((options.method||'GET').toUpperCase()))headers.set('X-CSRF-Token',csrfToken);
  const response = await fetch(`/api${path}`, {...options,headers,credentials:'same-origin'});
  if(!path.startsWith('/auth/') && epoch!==authEpoch)throw new Error('Oturum değişti. İşlemi yeniden deneyin.');
  const data = response.status===204?null:await response.json();
  if (!response.ok) {
    if(response.status===401 && !path.startsWith('/auth/'))showAuth('Oturumun sona erdi. Yeniden giriş yap.');
    const detail = Array.isArray(data.detail) ? data.detail.map(e => e.msg).join('; ') : data.detail;
    throw new Error(detail || 'İşlem tamamlanamadı.');
  }
  return data;
}
const post = (path, data) => api(path, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});
function toast(text) { $('#toast').textContent = text; $('#toast').hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => { $('#toast').hidden = true; }, 6000); }
function empty(title, text) { return `<div class="empty"><span>▤</span><strong>${esc(title)}</strong><p>${esc(text)}</p></div>`; }
function changeView(view) {
  document.querySelectorAll('.view').forEach(e => { e.hidden = e.id !== `view-${view}`; });
  document.querySelectorAll('.nav').forEach(e => e.classList.toggle('active', e.dataset.view === view));
  $('#breadcrumb').textContent = document.querySelector(`[data-view="${view}"] .nav-label`).textContent.trim();
  document.querySelectorAll('.nav').forEach(e=>e.setAttribute('aria-current',e.dataset.view===view?'page':'false'));
  if(sidebarMedia.matches&&document.body.classList.contains('sidebar-mobile-open'))closeSidebar(true);
  window.scrollTo({top:0,behavior:'instant'});
  if (view === 'experiments') loadReports().catch(e => toast(e.message));
}
document.querySelectorAll('[data-view]').forEach(e => e.addEventListener('click', () => changeView(e.dataset.view)));
document.querySelectorAll('[data-go]').forEach(e => e.addEventListener('click', () => changeView(e.dataset.go)));
document.querySelectorAll('[data-close]').forEach(e => e.addEventListener('click', () => document.getElementById(e.dataset.close).close()));
$('#today').textContent = new Intl.DateTimeFormat('tr-TR',{dateStyle:'long',timeZone:'Europe/Istanbul'}).format(new Date());

function periodQuery() {
  const today = isoToday(), [year, month] = today.split('-').map(Number);
  $('#period-months').label=String(year);
  if ($('#period').value === 'current') return `?start=${today.slice(0,7)}-01&end=${today}`;
  if ($('#period').value === 'previous') {
    const first = new Date(Date.UTC(year, month-2, 1));
    const last = new Date(Date.UTC(year, month-1, 0));
    return `?start=${first.toISOString().slice(0,10)}&end=${last.toISOString().slice(0,10)}`;
  }
  const selectedMonth=/^month-(0[1-9]|1[0-2])$/.exec($('#period').value);
  if(selectedMonth) {
    const first=`${year}-${selectedMonth[1]}-01`;
    const last=new Date(Date.UTC(year,Number(selectedMonth[1]),0)).toISOString().slice(0,10);
    return `?start=${first}&end=${last}`;
  }
  return '';
}
function table(rows) {
  if (!rows.length) return empty('Henüz harcama yok', 'İlk fişini yükle veya elle bir harcama ekle. Kayıtların burada görünecek.');
  return `<table><thead><tr><th>Harcama</th><th>Kategori · değiştirilebilir</th><th>Tarih</th><th class="amount">Tutar</th><th>Belge</th></tr></thead><tbody>${rows.map(r => `<tr><td class="description">${esc(r.description)}<small>${esc(r.merchant)}</small></td><td><select class="saved-category" data-expense="${r.id}" aria-label="${esc(r.description)} kategorisini değiştir">${categories.map(c => `<option ${c===r.category?'selected':''}>${esc(c)}</option>`).join('')}</select></td><td>${esc(dateTR(r.date))}</td><td class="amount">${money(r.amount_cents)}</td><td><button class="text-button document-button" data-document="${r.document_id}">Görüntüle</button></td></tr>`).join('')}</tbody></table>`;
}
document.addEventListener('click', e => { const button = e.target.closest('[data-document]'); if (button) showDocument(Number(button.dataset.document)).catch(error => toast(error.message)); });
document.addEventListener('change', async e => {
  if (!e.target.matches('.saved-category')) return;
  const control=e.target; control.disabled=true;
  try {
    await api(`/expenses/${control.dataset.expense}/category`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({category:control.value})});
    await refresh(); toast('Kategori düzeltildi. Aynı üründe bu seçimin kullanılacak.');
  } catch(error) {toast(error.message); await refresh();} finally {control.disabled=false;}
});
function filterExpenses() {
  const text = $('#expense-search').value.toLocaleLowerCase('tr-TR'), category = $('#category-filter').value;
  $('#expense-table').innerHTML = table(expenses.filter(r => (!category || r.category === category) && `${r.description} ${r.merchant}`.toLocaleLowerCase('tr-TR').includes(text)));
}
$('#expense-search').addEventListener('input', filterExpenses);
$('#category-filter').addEventListener('change', filterExpenses);
async function refresh() {
  const query = periodQuery();
  const [summary, records] = await Promise.all([api(`/summary${query}`), api('/expenses')]);
  expenses = records;
  const params = new URLSearchParams(query), start = params.get('start'), end = params.get('end');
  const scoped = records.filter(r => (!start || r.date >= start) && (!end || r.date <= end));
  $('#total').textContent = money(summary.total_cents);
  $('#doc-count').textContent = summary.document_count;
  $('#item-count').textContent = `${summary.item_count} harcama kalemi`;
  $('#period-caption').textContent = $('#period').selectedOptions[0].textContent;
  const top = summary.categories[0];
  $('#top-category').textContent = top?.category || 'Henüz kayıt yok';
  $('#top-amount').textContent = top ? money(top.total_cents) : 'İlk fişinle başlayalım';
  $('#anomaly-count').textContent = scoped.filter(r => r.anomaly.is_anomaly).length;
  const evaluated = scoped.filter(r => r.anomaly.status === 'evaluated').length;
  $('#anomaly-caption').textContent = `${evaluated} / ${scoped.length} kalem değerlendirilebildi`;
  const maxCategory = top?.total_cents || 1;
  $('#category-chart').innerHTML = summary.categories.length ? summary.categories.map(c => `<div class="category-row"><span>${esc(c.category)}</span><div class="track"><span style="width:${c.total_cents/maxCategory*100}%"></span></div><b>${money(c.total_cents)}</b></div>`).join('') : empty('Kategorilerin burada görünecek', 'Ürün bazında sınıflandırma ile her harcamayı kendi yerinde gör.');
  const months = summary.months.slice(-8), maxMonth = Math.max(...months.map(m => m.total_cents), 1);
  $('#monthly-chart').innerHTML = months.length ? months.map(m => `<div class="month-column"><strong>${money(m.total_cents)}</strong><div class="month-bar" style="height:${Math.max(3,m.total_cents/maxMonth*150)}px" title="${esc(m.month)}: ${money(m.total_cents)}"></div><span>${esc(m.month)}</span></div>`).join('') : empty('Aylık görünümün hazırlanıyor', 'Kaydettiğin harcamalar belge tarihine göre gruplanır.');
  $('#recent-table').innerHTML = table(scoped.slice(0,5)); filterExpenses();
}
$('#period').addEventListener('change', () => refresh().catch(e => toast(e.message)));
async function showDocument(id) {
  const doc = await api(`/documents/${id}`);
  activeDocument = id;
  $('#document-info').textContent = `${doc.merchant} · ${dateTR(doc.date)}`;
  $('#document-text').textContent = doc.text;
  $('#document-dialog').showModal();
}
$('#delete-document').addEventListener('click', async () => {
  if (!window.confirm('Bu belge ve ona bağlı tüm harcama kalemleri silinsin mi?')) return;
  try { await api(`/documents/${activeDocument}`, {method:'DELETE'}); $('#document-dialog').close(); await refresh(); toast('Belge silindi.'); } catch(e) { toast(e.message); }
});

function resetUpload() {
  receipt = null; $('#confirm-form').hidden = true; $('#upload-inputs').hidden = false;
  $('#upload-status').textContent = ''; $('#receipt-file').value = ''; $('#accept-mismatch').checked = false;
  $('#remember-products').checked=false;
  $('#receipt-warnings').replaceChildren(); updateSaveState();
}
document.querySelectorAll('[data-open-upload]').forEach(e => e.addEventListener('click', () => {resetUpload(); $('#upload-dialog').showModal();}));
$('#reset-upload').addEventListener('click', resetUpload);
function showReceipt(data) {
  receipt = data;
  $('#upload-inputs').hidden = true; $('#confirm-form').hidden = false;
  $('#receipt-merchant').value = data.merchant || '';
  $('#receipt-date').value = data.date || '';
  const roles={payment:'Ödeme',total:'Toplam',subtotal:'Ara toplam',discount:'İndirim',tax:'Vergi',header:'Belge bilgisi',quantity:'Adet / birim fiyat',other:'Diğer bilgi'};
  $('#excluded-details').hidden=!(data.excluded_lines||[]).length;
  $('#excluded-lines').innerHTML=(data.excluded_lines||[]).map(row=>`<li>${esc(row.text)} <span class="muted">· ${esc(roles[row.role]||row.role)}</span></li>`).join('');
  $('#ocr-edit-text').value = data.text || '';
  const ocr=data.ocr;
  $('#ocr-region-details').hidden=!(ocr?.regions||[]).length;
  $('#ocr-region-lines').innerHTML=(ocr?.regions||[]).map(row=>`<li>${esc(row.text)} · ${row.accepted?`Yeni okuma: ${esc(row.replacement)}`:'Kontrol gerekli; ilk okuma korundu.'}</li>`).join('');
  const layoutReasons={multiple_amounts:'Birden fazla fiyat',unmatched_name:'Fiyatı eşleştirilemeyen ürün adı',unmatched_price:'Ürün adıyla eşleştirilemeyen fiyat',possible_merged_lines:'Birleşmiş satır olasılığı'};
  $('#ocr-layout-details').hidden=!(ocr?.layout_issues||[]).length;
  $('#ocr-layout-lines').innerHTML=(ocr?.layout_issues||[]).map(row=>`<li>${esc(row.text)} · ${esc(layoutReasons[row.reason]||'Kontrol gerekli')}</li>`).join('');
  $('#receipt-items').replaceChildren();
  data.items.forEach(addItem);
  $('#upload-status').textContent = '';
  $('#accept-mismatch').checked = false; updateTotal();
}
function addItem(item = {}) {
  const row = document.createElement('div'); row.className = 'item-row';
  row.dataset.rawDescription=item.description||'';
  if(item.method==='merchant_alias' && item.canonical_description)item.description=item.canonical_description;
  row.innerHTML = `<input class="item-description" aria-label="Ürün açıklaması" required minlength="2" maxlength="500" placeholder="Ürün açıklaması" value="${esc(item.description || '')}"><select class="item-category" aria-label="Harcama kategorisi" required><option value="" ${!item.category?'selected':''}>Kategori seç</option>${categories.map(c => `<option ${c === item.category ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select><input class="item-amount" aria-label="Satır toplamı TL" type="number" step="0.01" min="0.01" max="100000000" required placeholder="0,00 TL" value="${item.amount_cents ? (item.amount_cents/100).toFixed(2) : ''}"><button class="icon-button item-remove" type="button" aria-label="Kalemi kaldır">×</button><small class="item-review">${esc(itemReason(item.reason || (item.needs_review?'Kategoriyi seç veya kontrol et.':'')))}</small>`;
  row.querySelector('.item-category').addEventListener('change',()=>{row.dataset.corrected='true';row.querySelector('.item-review').textContent='Kategori elle seçildi.';updateSaveState();});
  row.querySelector('.item-remove').addEventListener('click', () => {row.remove(); updateTotal();});
  row.querySelector('.item-amount').addEventListener('input', updateTotal);
  row.querySelector('.item-description').addEventListener('change', async e => {
    if (e.target.value.trim().length < 2) return;
    const description=e.target.value;
    const requestNumber=(row._requestNumber||0)+1; row._requestNumber=requestNumber;
    row.dataset.corrected='false'; row.dataset.pending='true';
    updateSaveState();
    try {
      const result = await post('/classify', {description,merchant:$('#receipt-merchant').value,document_type:receipt?.document_type||'unknown'});
      if (row._requestNumber!==requestNumber || e.target.value!==description || row.dataset.corrected==='true') return;
      row.querySelector('.item-category').value = result.category || '';
      let note = row.querySelector('.item-review');
      if (!note) {note = document.createElement('small'); note.className = 'item-review'; row.append(note);}
      note.textContent = itemReason(result.reason || 'Kategoriyi kontrol et.');
    } catch(e) { toast(e.message); } finally {if(row._requestNumber===requestNumber)row.dataset.pending='false';updateSaveState();}
  });
  $('#receipt-items').append(row);
}
function updateSaveState() {
  const rows=[...document.querySelectorAll('#receipt-items .item-row')];
  const ready=Boolean(receipt)&&rows.length>0&&rows.every(row=>
    categories.includes(row.querySelector('.item-category').value)&&row.dataset.pending!=='true');
  const mismatch=!$('#mismatch-label').hidden&&!$('#accept-mismatch').checked;
  $('#save-receipt').disabled=!ready||mismatch||$('#confirm-form').dataset.saving==='true';
}
function updateTotal() {
  const total = [...document.querySelectorAll('.item-amount')].reduce((sum, el) => sum + Math.round(Number(el.value || 0)*100), 0);
  $('#preview-total').textContent = money(total);
  const mismatch=receipt?.document_total_cents!=null&&total!==receipt.document_total_cents;
  $('#mismatch-label').hidden=!mismatch;
  if(!mismatch)$('#accept-mismatch').checked=false;
  $('#receipt-warnings').innerHTML=mismatch
    ? `<p>Kalem toplamı (${esc(money(total))}) belge toplamıyla (${esc(money(receipt.document_total_cents))}) uyuşmuyor. Kaydetmeden önce kontrol et.</p>`
    : '';
  updateSaveState();
}
$('#accept-mismatch').addEventListener('change',updateSaveState);
$('#add-item').addEventListener('click', () => {addItem(); updateTotal();});
async function analyze(task) {
  $('#upload-status').textContent = 'Belge analiz ediliyor…';
  const buttons = [...document.querySelectorAll('#upload-inputs button, #receipt-file')];
  buttons.forEach(b => {b.disabled = true;});
  try {showReceipt(await task());} catch(e) {$('#upload-status').textContent = e.message;} finally {buttons.forEach(b => {b.disabled = false;});}
}
$('#receipt-file').addEventListener('change', e => {
  const file = e.target.files[0]; if (!file) return;
  if (file.size > 12*1024*1024) {$('#upload-status').textContent = 'Dosya en fazla 12 MB olabilir.'; return;}
  const form = new FormData(); form.append('file', file);
  analyze(() => api('/receipts/preview?ocr_engine=paddleocr', {method:'POST', body:form}));
});
$('#parse-text').addEventListener('click', () => analyze(() => post('/receipts/preview-text', {text:$('#receipt-text').value})));
$('#reparse-ocr').addEventListener('click', async () => {
  const merchant=$('#receipt-merchant').value, date=$('#receipt-date').value;
  try {const data=await post('/receipts/preview-text',{text:$('#ocr-edit-text').value}); if(merchant)data.merchant=merchant; if(date)data.date=date; showReceipt(data);} catch(error) {$('#upload-status').textContent=error.message;}
});
$('#sample-receipt').addEventListener('click', () => {
  const text = `ÖRNEK MARKET\n${dateTR(isoToday())}\nDİMES MEYVE SUYU %1 *39,90\nSÜT %1 *35,50\nBULAŞIK DETERJANI %20 *89,90\nTOPLAM 165,30\nKREDİ KARTI 165,30`;
  analyze(() => post('/receipts/preview-text', {text}));
});
$('#manual-entry').addEventListener('click', () => showReceipt({merchant:'',date:isoToday(),text:'',items:[{}],document_total_cents:null,warnings:[]}));
$('#confirm-form').addEventListener('submit', async e => {
  e.preventDefault(); updateSaveState();
  if($('#save-receipt').disabled||!$('#confirm-form').reportValidity())return;
  $('#confirm-form').dataset.saving='true'; updateSaveState();
  try {
    if(document.querySelector('.item-row[data-pending="true"]')) throw new Error('Ürün sınıflandırması tamamlanıyor; kısa süre sonra kaydet.');
    const items = [...document.querySelectorAll('.item-row')].map(row => ({description:row.querySelector('.item-description').value,category:row.querySelector('.item-category').value,amount_cents:Math.round(Number(row.querySelector('.item-amount').value)*100),user_corrected:row.dataset.corrected==='true',raw_description:row.dataset.rawDescription||null}));
    await post('/receipts/confirm', {merchant:$('#receipt-merchant').value,date:$('#receipt-date').value,text:receipt.text,items,document_total_cents:receipt.document_total_cents,accept_mismatch:$('#accept-mismatch').checked,document_type:receipt.document_type||'unknown',remember_product_names:$('#remember-products').checked});
    $('#upload-dialog').close(); await refresh(); toast('Harcama kalemleri kaydedildi.');
  } catch(error) {$('#upload-status').textContent = error.message;} finally {delete $('#confirm-form').dataset.saving;updateSaveState();}
});

document.querySelectorAll('.suggestions button').forEach(b => b.addEventListener('click', () => {$('#question').value = b.textContent; $('#chat-form').requestSubmit();}));
$('#chat-form').addEventListener('submit', async e => {
  e.preventDefault(); const question = $('#question').value.trim(); if (question.length < 3) return;
  const buttons = [...document.querySelectorAll('#chat-form button,.suggestions button')]; buttons.forEach(b => {b.disabled = true;});
  $('.chat-welcome')?.remove();
  const user = document.createElement('div'); user.className = 'message user'; user.textContent = question; $('#chat-log').append(user);
  const reply = document.createElement('div'); reply.className = 'message'; reply.textContent = 'Kayıtların ve belgelerin inceleniyor…'; $('#chat-log').append(reply); $('#question').value = '';
  try {
    const data = await post('/chat', {question});
    reply.innerHTML = `<strong>✧ CüzdanİZİ</strong><p>${esc(assistantText(data.answer))}</p>${data.warning ? `<small class="muted">${esc(data.warning)}</small>` : ''}`;
  } catch(error) {reply.textContent = error.message;} finally {buttons.forEach(b => {b.disabled = false;});}
  reply.scrollIntoView({behavior:'smooth',block:'nearest'});
});

const metric = v => typeof v === 'number' ? v.toFixed(3) : '—';
async function loadReports() {
  const data = await api('/reports'), c = data.classification;
  const testNames={original_text:'Sabit ürün metni',ocr_stress:'Bozulmuş metin · sentetik OCR',new_ner:'Yeni Türkçe e-ticaret ürünleri',new_coru:'CORU · Latin ürün metinleri'};
  let html = `<div class="report-note">${c?.synthetic_only ? 'Başlangıç deneyleri tamamen sentetik veriyle yapılmıştır. Bu sonuçlar gerçek Türkçe fiş başarısı olarak sunulamaz.' : 'Kaynak ve veri ayrımı ayrıntıları rapor dosyalarındadır. Gerçek fiş başarısını bağımsız test setiyle değerlendirin.'}</div>`;
  if (c) {
    html += `<article class="card"><div class="card-heading"><div><h2>Harcama sınıflandırma</h2><p>Ürün ailesi bazında train / validation / test ayrımı · ${Object.values(c.split_counts).join(' / ')} kayıt</p></div><span class="model-winner">Seçilen: ${esc(c.winner)}</span></div><div class="table-wrap"><table><thead><tr><th>Model</th><th>Validation F1</th><th>Test accuracy</th><th>Precision</th><th>Recall</th><th>Macro F1</th></tr></thead><tbody>${Object.entries(c.models).map(([name,m]) => `<tr><td>${esc(name)}</td><td>${metric(m.validation.f1)}</td><td>${metric(m.test.accuracy)}</td><td>${metric(m.test.precision)}</td><td>${metric(m.test.recall)}</td><td>${metric(m.test.f1)}</td></tr>`).join('')}</tbody></table></div><p class="muted">${esc(c.taxonomy_change ? 'Mevcut model yeni kategori etiketleriyle yeniden eğitildi.' : 'Model validation macro F1 ile seçildi.')} Test kümesi eğitime katılmadı. Güven skoru, mevcutsa model olasılığıdır; kalibrasyon garantisi yoktur.</p><details><summary>Confusion matrix ve kaynak bazında sonuçlar</summary><pre>${esc(JSON.stringify({labels:c.labels,models:c.models},null,2))}</pre></details></article>`;
  }
  if(c?.additional_data){
    const d=c.additional_data;
    html+=`<article class="card" style="margin-top:24px"><div class="card-heading"><h2>Yeni kaynakların eğitime katılımı</h2><span class="muted">${c.labels.length} mevcut kategori</span></div><p>Ayakkabı → Giyim; kozmetik → Sağlık. ${d.ner_labeled_rows.toLocaleString('tr-TR')} Türkçe NER kaydının tamamı etiketlendi. Tekilleştirmeden sonra ${d.by_source['gururaser/turkish-ecommerce-ner-dataset']} NER ve ${d.by_source['Timokerr/CORU']} CORU açıklaması birleşik veride yer aldı.</p><p class="muted">NER kaynağı sentetiktir. CORU Arapça/İngilizce kaynaktır; metin modelinde Latin harfli bölümü kullanılır. Ürün adları model girdisidir; kaynak kategori etiketleri girdi olarak verilmez. ${d.cosmetics_policy_relabels} eski ürün etiketi Sağlık politikasına uyarlandı. Önce/sonra ölçümleri aynı güncel etiketleri kullanır.</p></article>`;
  }
  if(c?.deployment?.version>=6 && c?.comparisons){
    html+=`<article class="card" style="margin-top:24px"><div class="card-heading"><h2>Öğrenilen ürün bağlamı</h2><span class="muted">${c.deployment_rows_with_augmentation.toLocaleString('tr-TR')} eğitim metni ve varyantı</span></div><p>Model, kelime ve karakter örüntülerini birlikte öğrenir. Bitişik ürün adları ile ekmek bıçağı / ekmek gibi farklı bağlamlar etiketli örneklerle ayrılır.</p><div class="table-wrap"><table><thead><tr><th>Aynı test</th><th>Önce accuracy</th><th>Sonra accuracy</th><th>Önce macro F1</th><th>Sonra macro F1</th></tr></thead><tbody>${Object.entries(c.comparisons).map(([name,m])=>`<tr><td>${esc(testNames[name]||name)} · ${m.rows}</td><td>${metric(m.before.accuracy)}</td><td>${metric(m.after.accuracy)}</td><td>${metric(m.before.f1)}</td><td>${metric(m.after.f1)}</td></tr>`).join('')}</tbody></table></div><p class="muted">Test aileleri eğitime katılmadı. Bozulmuş metin kontrolü, görüntüden OCR başarısı ölçmez. Kaynak ürün etiketlerinin bağımsız insan doğrulaması bulunmuyor. Model güveni kalibrasyon garantisi taşımaz.</p></article>`;
  }
  if(c?.taxonomy_change){
    html+=`<article class="card" style="margin-top:24px"><div class="card-heading"><h2>Kategori etiketleri</h2><span class="muted">${c.labels.length} harcama kategorisi</span></div><p>${esc(c.taxonomy_change)}</p><p class="muted">Mevcut sınıflandırıcı yeni etiketlerle yeniden eğitildi. Sticker, etiket ve yapıştırıcı Kırtasiye; kitap ve öğrenim giderleri Eğitim olarak ayrılır.</p></article>`;
  }
  if(c?.same_test_comparison || c?.hulusiaa_comparison){
    const comparison=c.hulusiaa_comparison ? {...c.hulusiaa_comparison.comparisons.original_fixed_test,scope:c.hulusiaa_comparison.scope} : c.same_test_comparison;
    html+=`<article class="card" style="margin-top:24px"><div class="card-heading"><h2>Aynı sabit testte önce / sonra</h2><span class="muted">${comparison.rows} açıklama · sözlük kapalı</span></div><div class="table-wrap"><table><thead><tr><th>Model</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>Macro F1</th></tr></thead><tbody>${[['Önceki model',comparison.before],['Yeni model',comparison.after]].map(([name,m])=>`<tr><td>${name}</td><td>${metric(m.accuracy)}</td><td>${metric(m.precision)}</td><td>${metric(m.recall)}</td><td>${metric(m.f1)}</td></tr>`).join('')}</tbody></table></div><p class="muted">${esc(comparison.scope)}</p></article>`;
  }
  if(c?.hulusiaa_comparison){
    const m=c.hulusiaa_comparison.comparisons.new_product_family_test;
    html+=`<article class="card" style="margin-top:24px"><div class="card-heading"><h2>Yeni Türkçe ürün verileri</h2><span class="muted">${m.rows} ürün açıklaması · eğitimden ayrı aileler</span></div><div class="table-wrap"><table><thead><tr><th>Model</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>Macro F1</th></tr></thead><tbody>${[['Veri eklenmeden önce',m.before],['Yeniden eğitimden sonra',m.after]].map(([name,v])=>`<tr><td>${name}</td><td>${metric(v.accuracy)}</td><td>${metric(v.precision)}</td><td>${metric(v.recall)}</td><td>${metric(v.f1)}</td></tr>`).join('')}</tbody></table></div><p class="muted">${esc(c.hulusiaa_comparison.scope)}</p><div class="table-wrap"><table><thead><tr><th>Hulusiaa kaynağı</th><th>Ham kayıt</th><th>Tekil yeni açıklama</th></tr></thead><tbody>${Object.entries(c.hulusiaa_data?.sources||{}).map(([name,v])=>`<tr><td>${esc(name)}</td><td>${v.raw_rows}</td><td>${v.accepted_unique}</td></tr>`).join('')}</tbody></table></div></article>`;
  }
  if(data.reference_data){
    html+=`<article class="card" style="margin-top:24px"><div class="card-heading"><h2>Gönderilen Kaggle kaynaklarının kullanımı</h2></div><div class="table-wrap"><table><thead><tr><th>Kaynak</th><th>Tekil metin</th><th>Hazırlanan tutar</th></tr></thead><tbody>${data.reference_data.sources.map(s=>`<tr><td>${esc(s.source)}</td><td>${s.classification_unique}</td><td>${s.counts.amount_records||0}</td></tr>`).join('')}</tbody></table></div><p class="muted">Boş açıklama, rastgele cümle ve belirsiz kategori metin eğitimine alınmaz. Tutarlar kaynak/kategori/para birimi içinde normalize edilir. Hazırlanan tutarların yalnız yeterli geçmişi olan kohortları model eğitimine girer.</p></article>`;
  }
  if(data.ocr_comparison){
    const comparison=data.ocr_comparison;
    html+=`<article class="card" style="margin-top:24px"><div class="card-heading"><h2>PaddleOCR / Tesseract karşılaştırması</h2><span class="muted">Aynı ${comparison.sample_size} gerçek fiş</span></div><div class="table-wrap"><table><thead><tr><th>Motor</th><th>Doğru toplam</th><th>Doğru tarih</th><th>Satır tutarı F1</th><th>Ortalama süre</th></tr></thead><tbody>${Object.entries(comparison.engines).map(([name,m])=>`<tr><td>${name==='paddleocr'?'PaddleOCR':'Tesseract'}</td><td>${Math.round(m.total_exact_match*m.sample_size)} / ${m.sample_size}</td><td>${Math.round(m.date_exact_match*m.sample_size)} / ${m.sample_size}</td><td>${metric(m.item_amount_f1)}</td><td>${metric(m.mean_seconds)} sn</td></tr>`).join('')}</tbody></table></div><p class="muted">${esc(comparison.limitation)}</p></article>`;
  }
  if(data.ocr_finetuning){
    const f=data.ocr_finetuning;
    html+=`<article class="card" style="margin-top:24px"><div class="card-heading"><h2>Fiş OCR fine-tuning</h2><span class="muted">${f.split_counts.train} eğitim / ${f.split_counts.validation} doğrulama / ${f.split_counts.test} test kırpımı</span></div><p>Görsel omurga sabit; karakter çıktı katmanı CTC kaybıyla eğitildi. ${f.changed_parameter_values} ağırlık değeri değişti. En iyi epoch: ${f.best_epoch}.</p><div class="table-wrap"><table><thead><tr><th>Test ölçümü</th><th>Başlangıç modeli</th><th>Uyarlanmış model</th></tr></thead><tbody>${[['Tam metin doğruluğu','accuracy'],['Karakter hata oranı · CER','cer'],['Kelime hata oranı · WER','wer']].map(([label,key])=>`<tr><td>${label}</td><td>${metric(f.baseline_test[key])}</td><td>${metric(f.adapted_test[key])}</td></tr>`).join('')}</tbody></table></div><p>${f.deployment.accepted?'Uyarlanmış model doğrulama ölçütünü geçti ve otomatik kullanım için seçildi.':'Uyarlanmış model doğrulama ölçütünü geçmedi; otomatik kullanımda başlangıç modeli korunur.'}</p><p class="muted">${esc(f.limitation)}</p></article>`;
  }
  if(data.ocr_finetuning_v7?.exported_evaluation && !data.ocr_finetuning_v7.production_selected){
    const f=data.ocr_finetuning_v7;
    html+=`<article class="card" style="margin-top:24px"><h2>Yeni OCR eğitim deneyi</h2><p>${f.split_counts.train} eğitim / ${f.split_counts.validation} doğrulama / ${f.split_counts.test} gerçek kırpım.</p><p>Test CER: ${metric(f.baseline_test.cer)} → ${metric(f.adapted_test.cer)}; WER: ${metric(f.baseline_test.wer)} → ${metric(f.adapted_test.wer)}.</p><p>${f.production_selected===false?'Bu aday kabul kontrollerini geçmedi; mevcut OCR ağırlığı kullanılıyor.':'Tam fiş kontrolü ve dağıtım kararı bekleniyor.'}</p><p class="muted">${esc(f.limitation)}</p></article>`;
  }
  if(data.real_receipt_v7){
    const r=data.real_receipt_v7;
    html+=`<article class="card" style="margin-top:24px"><h2>Yeni gerçek fiş değerlendirmesi</h2><div class="table-wrap"><table><thead><tr><th>OCR ağırlığı</th><th>Doğru toplam</th><th>Doğru tarih</th><th>Satır tutarı F1</th></tr></thead><tbody>${Object.entries(r.models).map(([name,m])=>`<tr><td>${name==='current'?'Önceki':'Yeni aday'}</td><td>${m.total_correct} / ${m.cases.length}</td><td>${m.date_correct} / ${m.cases.length}</td><td>${metric(m.mean_item_amount_f1)}</td></tr>`).join('')}</tbody></table></div><p class="muted">${esc(r.limitation)}</p></article>`;
  }
  if(data.ocr_upgrade){
    const u=data.ocr_upgrade;
    html+=`<article class="card" style="margin-top:24px"><h2>Bölgesel okuma ve OCR uyarlaması</h2><div class="table-wrap"><table><thead><tr><th>Yöntem</th><th>Doğru toplam</th><th>Doğru tarih</th><th>Satır tutarı F1</th><th>Süre</th></tr></thead><tbody>${Object.entries(u.profiles).map(([name,m])=>`<tr><td>${esc(name)}</td><td>${Math.round(m.total_exact_match*m.sample_size)} / ${m.sample_size}</td><td>${Math.round(m.date_exact_match*m.sample_size)} / ${m.sample_size}</td><td>${metric(m.item_amount_f1)}</td><td>${metric(m.mean_seconds)} sn</td></tr>`).join('')}</tbody></table></div><p class="muted">${esc(u.limitation)}</p></article>`;
  }
  html += '<div class="report-grid">';
  html += data.anomaly ? `<article class="card"><h2>Anomali tespiti · Isolation Forest</h2><p>Precision ${metric(data.anomaly.test.precision)} · Recall ${metric(data.anomaly.test.recall)}<br>F1 ${metric(data.anomaly.test.f1)} · ROC-AUC ${metric(data.anomaly.test.roc_auc)}</p><p class="muted">${esc(data.anomaly.limitation)}</p></article>` : '<article class="card"><h2>Anomali değerlendirmesi bekleniyor</h2></article>';
  html += data.rag ? `<article class="card"><h2>Belge arama · ${esc(data.rag.backend)}</h2><p>Precision@3 ${metric(data.rag.precision_at_3)}<br>Recall@3 ${metric(data.rag.recall_at_3)} · MRR ${metric(data.rag.mrr)}</p><p class="muted">${esc(data.rag.limitation)}</p></article>` : '';
  html += `<article class="card"><h2>Küçük dil modeli · LoRA</h2>${data.finetuning ? `<p>${esc(data.finetuning.model)} · ${esc(data.finetuning.status)}</p><p>Test macro F1: ${metric(data.finetuning.adapted?.f1)}<br>JSON geçerlilik: ${metric(data.finetuning.adapted?.json_validity)}</p><p class="muted">${esc(data.finetuning.limitation || '')}</p><details><summary>Eğitim ve karşılaştırma ayrıntıları</summary><pre>${esc(JSON.stringify(data.finetuning,null,2))}</pre></details>` : '<p>Henüz eğitilmedi. Eğitim komutu README dosyasında.</p><p class="muted">API çağrısı ve RAG fine-tuning değildir. Eğitim tamamlanınca adaptör ve gerçek metrikler burada görünür.</p>'}</article>`;
  html += `<article class="card"><h2>Türkçe OCR değerlendirmesi</h2>${data.ocr ? `<p>CER ${metric(data.ocr.cer)} · WER ${metric(data.ocr.wer)}<br>Toplam tam eşleşme ${metric(data.ocr.total_exact_match)}<br>Tarih tam eşleşme ${metric(data.ocr.date_exact_match)}</p><p class="muted">${esc(data.ocr.limitation || '')}</p>` : '<p>Bağımsız fiş değerlendirmesi henüz çalıştırılmadı.</p><p class="muted">Görüntü ve doğrulanmış metin çiftleriyle CER, WER ve toplam eşleşmesi ölçülür.</p>'}</article></div>`;
  $('#experiments-content').innerHTML = html;
}
$('#refresh-reports').addEventListener('click', () => loadReports().catch(e => toast(e.message)));

async function init() {
  try {
    categories = await api('/categories');
    $('#category-filter').innerHTML='<option value="">Tüm kategoriler</option>'+categories.map(c => `<option>${esc(c)}</option>`).join('');
    await refresh();
  } catch(e) {toast(`Sunucuya bağlanılamadı: ${e.message}`);}
}
async function restoreSession(){
  try {await enterAccount(await api('/auth/me'));}
  catch(error){showAuth(error.message.includes('giriş')||error.message.includes('Oturum')?'':error.message);}
}
window.addEventListener('pageshow',event=>{if(event.persisted)location.reload();});
restoreSession();
