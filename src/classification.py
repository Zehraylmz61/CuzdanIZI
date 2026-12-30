import joblib
import numpy as np
from sklearn.pipeline import Pipeline
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.naive_bayes import ComplementNB
from sklearn.ensemble import RandomForestClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.pipeline import FeatureUnion
from sklearn.metrics.pairwise import cosine_similarity

from src.config import MODELS,CATEGORIES
from src.text import normalize
from src.products import clean_product, product_match,receipt_alias_match


def feature_transformer(pipeline):
    return pipeline.named_steps.get('embedding') or pipeline.named_steps['tfidf']


def text_features():
    return FeatureUnion([("chars",TfidfVectorizer(preprocessor=clean_product,analyzer='char_wb',ngram_range=(2,5),sublinear_tf=True)),
                         ("words",TfidfVectorizer(preprocessor=clean_product,ngram_range=(1,2),sublinear_tf=True))],transformer_weights={'chars':.65,'words':1.0})


def candidates():
    algorithms = {
        "logistic_regression": LogisticRegression(C=8, max_iter=1500, random_state=42),
        "linear_svm": LinearSVC(C=1.5, random_state=42),
        "calibrated_svm":CalibratedClassifierCV(LinearSVC(C=1.5,random_state=42),cv=3),
        "random_forest": RandomForestClassifier(n_estimators=150, random_state=42, n_jobs=2),
        "complement_nb": ComplementNB(alpha=.3),
    }
    return {name: Pipeline([("tfidf",text_features()), ("model", algorithm)]) for name, algorithm in algorithms.items()}


class Classifier:
    def __init__(self):
        self.reload()

    def reload(self):
        self.bundle = joblib.load(MODELS / "classifier.joblib")
        if 'embedding' in self.bundle['pipeline'].named_steps:
            feature_transformer(self.bundle['pipeline']).transform(['başlangıç kontrolü'])

    def predict(self, text, use_feedback=True,merchant='',document_type='unknown',user_id=None):
        if use_feedback:
            from src.store import receipt_alias_feedback
            alias=receipt_alias_feedback(text,merchant,document_type,user_id=user_id)
            if alias:return {'category':alias['category'],'canonical_description':alias['canonical_description'],'confidence':None,'needs_review':False,'model':self.bundle['name'],'method':'merchant_alias','reason':'Bu işletme için onayladığın ürün adı kullanıldı.'}
        if use_feedback:
            from src.store import category_feedback
            corrected = category_feedback(text,user_id=user_id)
            if corrected:
                return {"category":corrected,"confidence":None,"needs_review":False,"model":self.bundle["name"],"method":"user_correction","reason":"Daha önce bu ürün için seçtiğin kategori kullanıldı."}
        if self.bundle.get('contextual'):
            return self.contextual_prediction(text,merchant,document_type)
        expanded=receipt_alias_match(text,merchant)
        if expanded:
            return self.recognized_prediction(expanded,document_type,'receipt_alias',f"Ürün kısaltması: {expanded['canonical_description']}")
        known = product_match(text)
        if known:
            return self.recognized_prediction(known,document_type,'product_catalog',f"Türkçe ürün eşleşmesi: {known['matched_product']}")
        model = self.bundle["pipeline"]
        category = str(model.predict([text])[0])
        # SVM marjı olasılık değildir. Güven yalnızca predict_proba varsa sunulur.
        probability = None
        if hasattr(model, "predict_proba"):
            probability = float(np.max(model.predict_proba([text])[0]))
        vocabulary = feature_transformer(model).transform([text])
        nonzero = vocabulary.nnz if hasattr(vocabulary,'nnz') else int(np.count_nonzero(vocabulary))
        similarity = 0.0
        if "reference_vectors" in self.bundle and nonzero:
            similarity = float(cosine_similarity(vocabulary, self.bundle["reference_vectors"]).max())
        review = nonzero == 0 or probability is None or probability < .80 or similarity < .38
        if not review and document_type=='restaurant' and category=='Gıda':
            category='Restoran'
        return {"category": None if review else category, "suggested_category":category, "confidence":probability,"similarity":similarity,
                "needs_review":review,"model":self.bundle["name"],"method":"ml" if not review else "abstained",
                "reason":"Bu ürün için yeterli kanıt yok; kategoriyi seç." if review else "Eğitilmiş model tahmini."}

    def contextual_prediction(self,text,merchant,document_type):
        from src.contextual import accepted_predictions
        labels,confidence,margin,similarity,accepted=accepted_predictions(self.bundle,[text])
        category=str(labels[0]);expanded=receipt_alias_match(text,merchant)
        known=expanded or product_match(text)
        if accepted[0]:
            # Canonical names are display metadata only. They never override
            # the category learned from the complete description.
            metadata=known if known and (known.get('category') or 'Diğer')==category else {}
            if document_type=='restaurant' and category=='Gıda':category='Restoran'
            return {**metadata,'category':category,'suggested_category':str(labels[0]),
                    'confidence':float(confidence[0]),'margin':float(margin[0]),'similarity':float(similarity[0]),
                    'needs_review':False,'model':self.bundle['name'],'method':'contextual_ml',
                    'reason':'Eğitilmiş model ürün açıklamasındaki kelime ve karakter bağlamını kullandı.'}
        # Retain existing explicit, reviewed product support when the learned
        # model abstains; fuzzy guesses do not turn into automatic categories.
        if known and not known.get('fuzzy') and (known.get('category') or 'Diğer')==category:
            result=self.recognized_prediction(known,document_type,'receipt_alias' if expanded else 'product_catalog',
                'Model kararsız; onaylı ürün eşleşmesi kullanıldı.')
            result['model_abstained']=True
            return result
        return {'category':None,'suggested_category':category,'confidence':float(confidence[0]),
                'margin':float(margin[0]),'similarity':float(similarity[0]),'needs_review':True,
                'model':self.bundle['name'],'method':'abstained','reason':'Bu ürün için yeterli kanıt yok; kategoriyi seç.'}

    def recognized_prediction(self,product,document_type,method,reason):
        # Diğer yalnızca ürün eşleşmesi varsa kullanılır. Düşük ML güveni
        # tek başına ürünün tanındığını kanıtlamaz ve bu dala girmez.
        category=product.get('category')
        if category not in CATEGORIES:
            category='Diğer'
            reason+=' Ürün tanındı; mevcut kategorilere eşlenmediği için Diğer seçildi.'
        elif document_type=='restaurant' and category=='Gıda':
            category='Restoran'
            reason+=' Adisyon içindeki yemek/içecek kalemi.'
        return {**product,'category':category,'confidence':None,'needs_review':bool(product.get('fuzzy',False)),
                'model':self.bundle['name'],'method':method,'reason':reason}
