import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.getenv("FINTRACK_STATE", ROOT / "runtime"))
MODELS = ROOT / "models"
REPORTS = ROOT / "reports"
CATEGORIES = ["Gıda", "Ulaşım", "Restoran", "Fatura", "Sağlık", "Eğitim", "Giyim", "Eğlence", "Ev ve temizlik", "Diğer", "Aksesuar", "Kırtasiye"]
