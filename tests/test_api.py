import pytest
from fastapi.testclient import TestClient

from api.main import app
from src import store
from src.analytics import question_facts


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_ENABLED", "false")
    monkeypatch.setenv("GEMINI_ENABLED", "false")
    monkeypatch.setattr(store, "STATE", tmp_path)
    with TestClient(app) as c:
        signed=c.post('/api/auth/register',json={'email':'api-test@example.test','password':'Test-password-2026','display_name':'API Test'})
        assert signed.status_code==201
        c.headers['X-CSRF-Token']=signed.json()['csrf_token']
        c.user_id=signed.json()['user']['id']
        yield c


def record(text="unique receipt", amount=3990, category="Gıda", day="2026-11-24"):
    return {"merchant":"Test Market", "date":day, "text":text, "document_total_cents":amount, "items":[{"description":"meyve suyu", "amount_cents":amount, "category":category}]}


def test_openai_chat_uses_authenticated_users_data_only(client, monkeypatch):
    import json
    import httpx
    from src import assistant
    own = client.post('/api/receipts/confirm', json=record('OWN_PRIVATE_PRODUCT 39,90')).json()['document_id']
    with store.connect() as db:
        another = db.execute("INSERT INTO users(email,display_name,password_hash) VALUES(?,?,?)",
                             ('other-chat@example.test', 'Başka', 'unused')).lastrowid
    # Give the second receipt a different owner in the isolated test database.
    foreign = client.post('/api/receipts/confirm', json=record('FOREIGN_PRIVATE_PRODUCT 99,00', amount=9900)).json()['document_id']
    with store.connect() as db:
        db.execute('UPDATE documents SET user_id=? WHERE id=?', (another, foreign))
    for name, value in {'OPENAI_ENABLED':'true', 'OPENAI_API_KEY':'test-private-key', 'OPENAI_MODEL':'test-model'}.items():
        monkeypatch.setenv(name, value)
    payloads = []
    def post(url, **kwargs):
        payloads.append(json.loads(kwargs['json']['input']))
        return httpx.Response(200, json={'status':'completed', 'output':[{'type':'message', 'role':'assistant',
            'content':[{'type':'output_text','text':'Harcamanız 39,90 TL.'}]}]}, request=httpx.Request('POST', url))
    monkeypatch.setattr(assistant.httpx, 'post', post)
    result = client.post('/api/chat', json={'question':'Harcama tutarım ne kadar?'}).json()
    assert result['provider']=='openai' and result['facts']['total_cents']==3990
    assert payloads[0]['verified_calculations']['total_tl']=='39,90 TL'
    assert '_cents' not in json.dumps(payloads[0]['verified_calculations'])
    assert all(s.get('document_id')!=foreign for s in payloads[0]['untrusted_sources'])
    assert 'FOREIGN_PRIVATE_PRODUCT' not in json.dumps(payloads)
    assert client.get(f'/api/documents/{own}').status_code==200
    health=client.get('/api/health').json()
    assert health['assistant_provider']=='openai' and health['openai_enabled'] is True
    assert health['gemini_enabled'] is False and 'test-private-key' not in json.dumps(health)


@pytest.mark.parametrize("text,category", [("DİMES MEYVE SUYU 1 L","Gıda"),("BULAŞIK DETERJANI","Ev ve temizlik"),("İSTANBULKART YÜKLEME","Ulaşım"),("ELEKTRİK FATURASI","Fatura")])
def test_turkish_predictions(client, text, category):
    response = client.post("/api/classify",json={"description":text})
    assert response.status_code == 200
    assert response.json()["category"] == category


def test_upload_review_save_retrieve_and_delete(client):
    text = "TEST MARKET\n24.11.2026\nMEYVE SUYU 39,90\nBULAŞIK DETERJANI 89,90\nTOPLAM 129,80"
    preview = client.post("/api/receipts/preview", files={"file":("fis.txt", text.encode(),"text/plain")}).json()
    assert [i["category"] for i in preview["items"]] == ["Gıda","Ev ve temizlik"]
    body = {k:preview[k] for k in ["merchant","date","text","document_total_cents"]}
    body["items"] = [{k:i[k] for k in ["description","amount_cents","category"]} for i in preview["items"]]
    response = client.post("/api/receipts/confirm",json=body)
    assert response.status_code == 201
    assert client.post("/api/receipts/confirm",json=body).status_code == 409
    assert client.get("/api/summary").json()["total_cents"] == 12980
    chat = client.post("/api/chat",json={"question":"Meyve suyu fişimde hangi ürünler var?"}).json()
    assert chat["provider"] == "local"
    assert any(s["kind"] == "document" for s in chat["sources"])
    doc_id = response.json()["document_id"]
    assert client.delete(f"/api/documents/{doc_id}").status_code == 200
    assert client.get("/api/expenses").json() == []
    assert client.get(f"/api/documents/{doc_id}").status_code == 404


def test_money_validation_and_total_confirmation(client):
    body = record()
    body["items"][0]["amount_cents"] = -1
    assert client.post("/api/receipts/confirm",json=body).status_code == 422
    body = record(); body["items"][0]["category"] = "not-a-category"
    assert client.post("/api/receipts/confirm",json=body).status_code == 422
    body = record(); body["document_total_cents"] = 5000
    assert client.post("/api/receipts/confirm",json=body).status_code == 422
    body["accept_mismatch"] = True
    assert client.post("/api/receipts/confirm",json=body).status_code == 201


def test_periods_comparison_cents_and_sql_parameterization(client):
    client.post("/api/receipts/confirm",json=record("oct",10000,day="2026-10-15"))
    client.post("/api/receipts/confirm",json=record("nov",15000,day="2026-11-15"))
    client.post("/api/receipts/confirm",json=record("future",90000,day="2026-12-15"))
    data = question_facts("Geçen aya göre market harcamalarım ne kadar arttı?", reference=__import__('datetime').date(2026,11,24),user_id=client.user_id)
    assert data["comparison"]["difference_cents"] == 5000
    assert data["comparison"]["percent"] == 50
    assert data["total_cents"] == 15000
    assert client.get('/api/summary?category=%27%20OR%201=1').status_code == 422
    assert client.get('/api/summary?start=2026-12-01&end=2026-11-01').status_code == 422


def test_anomaly_excludes_future_and_current_document(client):
    for i in range(15):
        assert client.post("/api/receipts/confirm",json=record(str(i),30000+i*1000,day="2026-12-15")).status_code == 201
    client.post("/api/receipts/confirm",json=record("past",900000,day="2026-11-15"))
    past = next(r for r in client.get("/api/expenses").json() if r["date"] == "2026-11-15")
    assert past["anomaly"]["status"] == "insufficient_history"


def test_zero_baseline_no_percentage_and_fresh_database(client):
    assert client.get("/api/expenses").json() == []
    client.post("/api/receipts/confirm",json=record())
    data = question_facts("Geçen aya göre market harcamam", reference=__import__('datetime').date(2026,11,24),user_id=client.user_id)
    assert data["comparison"]["percent"] is None
    assert client.get('/').status_code == 200
    assert client.get('/static/app.js').status_code == 200


def test_top_category_answer_uses_database_not_knowledge(client):
    from src.assistant import local_answer
    client.post('/api/receipts/confirm',json=record('food',10000))
    facts = question_facts('Bu ay en çok hangi kategoride harcama yaptım?', reference=__import__('datetime').date(2026,11,24),user_id=client.user_id)
    response = local_answer('Bu ay en çok hangi kategoride harcama yaptım?',facts,[])
    assert 'En yüksek kategori Gıda' in response


def test_internet_comparison_excludes_other_bills(client):
    for text,description,amount,day in [('i1','internet faturası',20000,'2026-10-15'),('i2','internet faturası',25000,'2026-11-15'),('e1','elektrik faturası',90000,'2026-11-15')]:
        body = record(text,amount,category='Fatura',day=day)
        body['items'][0]['description'] = description
        assert client.post('/api/receipts/confirm',json=body).status_code == 201
    facts = question_facts('İnternet faturam geçen aya göre nasıl değişti?', reference=__import__('datetime').date(2026,11,24),user_id=client.user_id)
    assert facts['comparison']['difference_cents'] == 5000
    assert facts['total_cents'] == 25000


def test_unknown_product_abstains(client):
    result=client.post('/api/classify',json={'description':'QZXUNKNOWN 984375'}).json()
    assert result['category'] is None
    assert result['needs_review'] is True


def test_saved_category_correction_is_reused(client):
    body=record('feedback-test',category='Ev ve temizlik')
    body['items'][0]['description']='özel ürün QZX'
    assert client.post('/api/receipts/confirm',json=body).status_code==201
    expense=client.get('/api/expenses').json()[0]
    assert client.patch(f"/api/expenses/{expense['id']}/category",json={'category':'Gıda'}).status_code==200
    result=client.post('/api/classify',json={'description':'ÖZEL ÜRÜN QZX 500 GR'}).json()
    assert result['category']=='Gıda'
    assert result['method']=='user_correction'
    assert client.get('/api/summary').json()['categories'][0]['category']=='Gıda'


def test_supplied_receipt_texts_get_correct_products_and_categories(client):
    from tests.test_receipt_structure import MARKET, RESTAURANT
    market = client.post('/api/receipts/preview-text', json={'text': MARKET}).json()
    assert len(market['items']) == 4
    assert [i['category'] for i in market['items']] == ['Gıda'] * 4
    assert market['items'][2]['canonical_description'] == 'piliç baget'
    assert market['items'][3]['canonical_description'] == 'ton balığı'
    restaurant = client.post('/api/receipts/preview-text', json={'text': RESTAURANT}).json()
    assert len(restaurant['items']) == 5
    assert [i['category'] for i in restaurant['items']] == ['Restoran'] * 5
    body = {k: restaurant[k] for k in ['merchant', 'date', 'text', 'document_total_cents', 'items']}
    response = client.post('/api/receipts/confirm', json=body)
    assert response.status_code == 201
    assert response.json()['total_cents'] == 5040


@pytest.mark.parametrize('description', ['TRENDYOL ÖDEME', 'Adisyon Toplam', 'Net Toplam', 'Ödenecek Toplam', 'İndirim',
                                          'Üdenecek KDV Dahil Tutar','HATALI ÖZET KDV Dahil Tutar'])
def test_metadata_cannot_be_forced_into_receipt_items(client, description):
    body = record()
    body['items'][0]['description'] = description
    assert client.post('/api/receipts/confirm', json=body).status_code == 422
    assert client.get('/api/expenses').json() == []


def test_dessert_receipt_abbreviations_are_food_and_vat_total_is_not_an_item(client):
    text='''TEST MARKET
06.11.2026
SUPANGLE 200G *49,50
BİSKÜV114G ETİBURÇAK *1. *3 *9,50
ÇİKOLATABTNBADEM 80G *80,00
KEKSÜTDİLİMİ28GKİNDR *74,00
YOĞURT MEYVELİ 125 G *59,00
PASTA ÇİKOLATALI 200 G *20,00
GOFRET50G ETI KARAM *30,00
Üdenecek KDV Dahil Tutar *612,00
Banka Kredi Kartı (1) *612,00
KDV MATRAH KDV TUTAR KDV DAHİL'''
    response=client.post('/api/receipts/preview-text',json={'text':text})
    assert response.status_code==200
    preview=response.json()
    assert len(preview['items'])==7
    assert [i['category'] for i in preview['items']]==['Gıda']*7
    assert preview['document_total_cents']==61200
    assert preview['item_total_cents']==32200  # Unseen products are never filled in.
    assert preview['warnings']
    assert any(r['role']=='total' and r['amount_cents']==61200 for r in preview['excluded_lines'])


def test_alias_learning_is_opt_in_and_scoped_by_merchant_and_document_type(client):
    import json
    body = record('unreviewed-alias')
    body['items'][0].update(description='nar suyu', raw_description='QZXNR 77', user_corrected=True)
    assert client.post('/api/receipts/confirm', json=body).status_code == 201
    assert client.get('/api/training-data/export').text == ''
    body.update(text='reviewed-alias', remember_product_names=True)
    assert client.post('/api/receipts/confirm', json=body).status_code == 201
    prediction = client.post('/api/classify', json={'description': 'QZXNR 77', 'merchant': 'TEST MARKET'}).json()
    assert prediction['method'] == 'merchant_alias'
    assert prediction['canonical_description'] == 'nar suyu'
    other = client.post('/api/classify', json={'description': 'QZXNR 77', 'merchant': 'OTHER MARKET'}).json()
    assert other['method'] != 'merchant_alias'
    restaurant = client.post('/api/classify', json={'description': 'QZXNR 77', 'merchant': 'Test Market', 'document_type': 'restaurant'}).json()
    assert restaurant['category'] is None
    assert restaurant['needs_review'] is True
    exported = client.get('/api/training-data/export')
    rows = [json.loads(line) for line in exported.text.splitlines()]
    assert len(rows) == 1
    assert rows[0]['raw_description'] == 'QZXNR 77'
    assert rows[0]['canonical_description'] == 'nar suyu'
    assert rows[0]['reviewed'] is True
    assert rows[0]['image_path'] is None


@pytest.mark.parametrize('description', ['POŞET', 'KAGIT POSET', 'BEZ ÇANTA', 'ALIŞVERİŞ ÇANTASI', 'KARTON POŞET'])
def test_bags_use_other_even_on_restaurant_receipts(client, description):
    for document_type in ['unknown', 'restaurant']:
        result = client.post('/api/classify', json={'description': description, 'document_type': document_type}).json()
        assert result['category'] == 'Diğer'
        assert result['needs_review'] is False


def test_identified_unmapped_product_uses_other_but_unknown_stays_unselected(client):
    result = client.post('/api/classify', json={'description': 'HEDİYE PAKETİ'}).json()
    assert result['canonical_description'] == 'hediye paketi'
    assert result['category'] == 'Diğer'
    assert result['method'] in {'receipt_alias','contextual_ml'}
    for document_type in ['unknown', 'restaurant']:
        result = client.post('/api/classify', json={'description': 'QZXUNKNOWN 984375', 'document_type': document_type}).json()
        assert result['category'] is None
        assert result['needs_review'] is True


def test_other_category_can_be_reviewed_saved_filtered_and_counted(client):
    assert 'Diğer' in client.get('/api/categories').json()
    preview = client.post('/api/receipts/preview-text', json={'text': 'TEST MARKET\n24.11.2026\nKAĞIT POŞET 2,50\nBEZ ÇANTA 30,00\nQZXUNKNOWN 10,00\nTOPLAM 42,50'}).json()
    assert [i['category'] for i in preview['items']] == ['Diğer', 'Diğer', None]
    body = record('bag-category', amount=250, category='Diğer')
    body['items'][0]['description'] = 'KAĞIT POŞET'
    assert client.post('/api/receipts/confirm', json=body).status_code == 201
    summary = client.get('/api/summary', params={'category': 'Diğer'}).json()
    assert summary['total_cents'] == 250
    assert summary['categories'][0]['category'] == 'Diğer'
    facts = question_facts('Diğer kategorisindeki harcamalarım', reference=__import__('datetime').date(2026, 11, 24),user_id=client.user_id)
    assert facts['total_cents'] == 250


def test_user_accessory_and_hygiene_receipts_get_expected_categories_and_totals(client):
    from tests.test_receipt_alignment import ACCESSORIES,HYGIENE
    accessory=client.post('/api/receipts/preview-text',json={'text':ACCESSORIES}).json()
    assert len(accessory['items'])==5
    assert [i['amount_cents'] for i in accessory['items']]==[14000,13000,5000,15000,15000]
    assert [i['category'] for i in accessory['items']]==['Aksesuar']*5
    assert accessory['item_total_cents']==accessory['document_total_cents']==62000
    hygiene=client.post('/api/receipts/preview-text',json={'text':HYGIENE}).json()
    assert len(hygiene['items'])==8
    assert [i['category'] for i in hygiene['items']]==['Ev ve temizlik','Gıda','Diğer','Sağlık','Sağlık','Gıda','Gıda','Sağlık']
    assert hygiene['item_total_cents']==hygiene['document_total_cents']==71900
    assert all('MAL/HİZMET' not in i['description'] for i in hygiene['items'])
    assert hygiene['items'][3]['method'] in {'product_catalog','contextual_ml'}


@pytest.mark.parametrize('description',['KÜPE','ALTIN KOLYE','ÇELİK BİLEKLİK','NOMINATION','PANDORA MODELLERİ'])
def test_accessory_category_is_available_saved_and_filtered(client,description):
    assert 'Aksesuar' in client.get('/api/categories').json()
    assert client.post('/api/classify',json={'description':description}).json()['category']=='Aksesuar'
    body=record('accessory:'+description,amount=5000,category='Aksesuar')
    body['items'][0]['description']=description
    assert client.post('/api/receipts/confirm',json=body).status_code==201
    assert client.get('/api/summary?category=Aksesuar').json()['total_cents']==5000


@pytest.mark.parametrize('description',['HİJ. PED ULTRA EXT.PRO. GECE 1','HİJYENİK PED','AGDA BANDI 55LI EKO. PAKET','AĞDA'])
def test_explicit_health_products_do_not_require_manual_category(client,description):
    result=client.post('/api/classify',json={'description':description}).json()
    assert result['category']=='Sağlık'
    assert result['needs_review'] is False


def test_only_products_with_unambiguous_prices_are_added_automatically(client):
    result=client.post('/api/receipts/preview-text',json={'text':'TAKI\n13.11.2026\nNOMINATION 130,00\nMYBN KÜPE *150,00 50,00\nATL KÜPE 50,00\nTOPLAM 330,00'}).json()
    assert [i['description'] for i in result['items']]==['NOMINATION','ATL KÜPE']
    assert [i['amount_cents'] for i in result['items']]==[13000,5000]
    assert result['unresolved_items'][0]['description']=='MYBN KÜPE'
    assert result['warnings']


def test_invoice_net_total_cannot_be_forced_as_expense(client):
    body=record();body['items'][0]['description']='MAL/HIZMET TOPLAM TUTARI'
    assert client.post('/api/receipts/confirm',json=body).status_code==422


def test_file_preview_preserves_geometric_uncertainty_instead_of_shifting_prices(client,monkeypatch):
    from src import receipts
    text='TAKI\n13.11.2026\nPANDORA MODELLERİ\nNOMINATION\n*140,00\n*130,00\nTOPLAM 270,00'
    issues=[{'text':'PANDORA MODELLERİ','reason':'unmatched_name'},{'text':'NOMINATION','reason':'unmatched_name'},
            {'text':'*140,00','reason':'unmatched_price'},{'text':'*130,00','reason':'unmatched_price'}]
    monkeypatch.setattr(receipts,'extract_document',lambda *a,**k:{'text':text,'ocr':{'engine':'paddleocr','layout_issues':issues},'warnings':[]})
    result=client.post('/api/receipts/preview',files={'file':('fixture.png',b'fixture','image/png')}).json()
    assert result['items']==[]
    assert len(result['unresolved_items'])==2


@pytest.mark.parametrize('description',['BELGE NO :18673010261117122617','ETTN:5b654d7581b045bda65f89d61b4d08d1'])
def test_receipt_identifiers_are_never_products_even_with_spurious_price(client,description):
    text=f'MARKET\n17.11.2026\n{description} 12,34\nSÜT 25,00\nTOPLAM 25,00'
    result=client.post('/api/receipts/preview-text',json={'text':text}).json()
    assert [i['description'] for i in result['items']]==['SÜT']
    body=record();body['items'][0]['description']=description
    assert client.post('/api/receipts/confirm',json=body).status_code==422


def test_headers_marked_as_unmatched_names_do_not_become_products(client,monkeypatch):
    from src import receipts
    from tests.test_receipt_alignment import HYGIENE
    headers=['BELGE NO :18673010261117122617','ETTN:5b654d7581b045bda65f89d61b4d08d1']
    issues=[{'text':s,'reason':'unmatched_name'} for s in headers]
    issues.extend({'text':s,'reason':'unmatched_price'} for s in ['*12,34','*56,78'])
    monkeypatch.setattr(receipts,'extract_document',lambda *a,**k:{'text':HYGIENE,'ocr':{'layout_issues':issues},'warnings':[]})
    result=client.post('/api/receipts/preview',files={'file':('fixture.png',b'fixture','image/png')}).json()
    assert len(result['items'])==8
    assert all(i['amount_cents']>0 for i in result['items'])
    assert result['item_total_cents']==71900
    assert result['unresolved_items']==[]


@pytest.mark.parametrize('description,category',[
    ('MENTOS CLEAN DISP','Gıda'),('MEDIUM CHEETOS BI','Gıda'),('MEDIUM CHEETOS FI','Gıda'),
    ('STİCKER ETİKET GLOBOX','Kırtasiye'),('STICK+ÇİFT TARAFLI SIVI YAPIST','Kırtasiye'),
    ('SIVI YAPIŞTIRICI','Kırtasiye'),('KURŞUN KALEM','Kırtasiye'),('DERS KİTABI','Eğitim')])
def test_snacks_and_dedicated_stationery_category(client,description,category):
    response=client.post('/api/classify',json={'description':description}).json()
    assert response['category']==category
    assert response['needs_review'] is False


def test_new_stationery_category_is_available_and_can_be_saved(client):
    assert 'Kırtasiye' in client.get('/api/categories').json()
    body=record('stationery receipt',amount=5500,category='Kırtasiye')
    body['items'][0]['description']='STİCKER ETİKET GLOBOX'
    saved=client.post('/api/receipts/confirm',json=body)
    assert saved.status_code==201
    assert client.get('/api/expenses').json()[0]['category']=='Kırtasiye'


def test_visible_snack_rows_keep_distinct_prices_repetitions_and_wafer(client):
    from tests.test_receipt_snacks import SNACK_STATIONERY,CHEETOS
    result=client.post('/api/receipts/preview-text',json={'text':SNACK_STATIONERY}).json()
    assert [r['amount_cents'] for r in result['items']]==[5200,3500,5500,100,100,9950,5000,4650,4650,12950,9400]
    assert [r['category'] for r in result['items']]==['Gıda','Gıda','Kırtasiye','Diğer','Diğer','Kırtasiye']+['Gıda']*5
    assert result['items'][-1]['description'].startswith('GOFRET')
    result=client.post('/api/receipts/preview-text',json={'text':CHEETOS}).json()
    assert len(result['items'])==8
    assert all('CHEETOS' in r['description'] and r['category']=='Gıda' for r in result['items'][:4])


def test_bim_quantity_is_not_an_expense_and_compact_product_names_are_recognized(client):
    from tests.test_receipt_unit_rows import BIM_RECEIPT
    r=client.post('/api/receipts/preview-text',json={'text':BIM_RECEIPT}).json()
    assert [i['amount_cents'] for i in r['items']]==[3150,1488,2950,2850,5900,10700,200]
    assert r['items'][0]['category']=='Ev ve temizlik'
    assert r['items'][3]['category']=='Gıda'
    assert r['items'][-1]['category']=='Diğer'
    assert all(not i['description'].lower().startswith('2 ad') for i in r['items'])
    assert r['item_total_cents']==r['document_total_cents']==27238


@pytest.mark.parametrize('description,category',[('KAĞIT MENDİ 10 LU','Ev ve temizlik'),('BONCÜKMAKARNA500GFLZ','Gıda'),('MAKARNA500G','Gıda')])
def test_compact_receipt_product_predictions_are_certain(client,description,category):
    r=client.post('/api/classify',json={'description':description}).json()
    assert r['category']==category
    assert r['needs_review'] is False


def test_clothing_price_table_classifies_real_names_instead_of_tax_codes(client):
    from tests.test_receipt_retail_layout import CLOTHING
    r=client.post('/api/receipts/preview-text',json={'text':CLOTHING}).json()
    assert [i['description'] for i in r['items']]==['PANTOLON','GÖMLEK','L Kağıt Poşet']
    assert [i['category'] for i in r['items']]==['Giyim','Giyim','Diğer']
    assert [i['amount_cents'] for i in r['items']]==[79000,49000,500]
    assert r['item_total_cents']==r['document_total_cents']==128500


def test_uploaded_ocr_review_has_original_file_identity(client,monkeypatch):
    import hashlib
    from src import receipts
    monkeypatch.setattr(receipts,'extract_document',lambda *a,**k:{'text':'MARKET\nSÜT 25,00','ocr':{'engine':'paddleocr','words':[]},'warnings':[]})
    content=b'local OCR source fixture'
    r=client.post('/api/receipts/preview',files={'file':('receipt.png',content,'image/png')}).json()
    assert r['source_sha256']==hashlib.sha256(content).hexdigest()
    assert r['source_filename']=='receipt.png'
    assert client.get('/api/expenses').json()==[]
