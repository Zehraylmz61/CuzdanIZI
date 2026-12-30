import numpy as np
from sklearn.ensemble import IsolationForest
from src.config import MODELS
from functools import lru_cache


@lru_cache(maxsize=1)
def reference_model(modified):
    import joblib
    return joblib.load(MODELS/'anomaly.joblib')['model']


def detect(amount_cents: int, history: list[int]):
    """Yalnızca aynı kategorinin önceki harcamalarıyla kullanıcı tabanı oluşturur."""
    if len(history) < 15:
        return {"is_anomaly": False, "status": "insufficient_history", "reason": "Bu kategoride en az 15 geçmiş kayıt gerekiyor.", "score": None, "history_count": len(history)}
    artifact=MODELS/'anomaly.joblib'
    if artifact.exists():
        logs=np.log(np.maximum(np.array(history,dtype=float),1e-8))
        center=float(np.median(logs));scale=max(float(np.median(np.abs(logs-center)))*1.4826,.20)
        point=np.array([[(np.log(max(amount_cents,1e-8))-center)/scale]])
        model=reference_model(artifact.stat().st_mtime_ns)
        flagged=bool(model.predict(point)[0]==-1)
        return {'is_anomaly':flagged,'status':'evaluated','model':'reference_kaggle_isolation_forest_v3','score':float(-model.decision_function(point)[0]),'reason':'Kategori geçmişine göre normalize edilmiş tutar olağan dışı.' if flagged else 'Kategori geçmişiyle uyumlu tutar.','history_count':len(history)}
    x = np.log1p(np.array(history, dtype=float)).reshape(-1, 1)
    model = IsolationForest(n_estimators=100, contamination=.05, random_state=42).fit(x)
    point = np.log1p([[amount_cents]])
    flagged = bool(model.predict(point)[0] == -1)
    return {"is_anomaly": flagged, "status": "evaluated", "score": float(-model.decision_function(point)[0]),
            "reason": "Kategori geçmişine göre olağan dışı tutar." if flagged else "Kategori geçmişiyle uyumlu tutar.", "history_count": len(history)}
