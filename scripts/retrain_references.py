"""Referans veri toplama/temizleme ve yeniden eğitim için tek giriş noktası."""
from scripts.freeze_reference_baseline import main as freeze
from scripts.collect_references import main as collect
from scripts.normalize_references import main as normalize
from scripts.download_embedding import main as download
from scripts.train import train
from src.config import ROOT,MODELS


if __name__=='__main__':
    if (ROOT/'data/processed/expenses.csv').exists() and (MODELS/'classifier.joblib').exists():freeze()
    collect();normalize();download('minilm');download('e5');train()
