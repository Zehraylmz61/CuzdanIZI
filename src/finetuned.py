import json
from functools import lru_cache

from src.config import MODELS, CATEGORIES


def messages(description):
    return [{"role": "system", "content": "Türkçe harcama açıklamasını sınıflandır. Yalnızca JSON üret: {\"category\": \"kategori\"}. Geçerli kategoriler: " + ", ".join(CATEGORIES)}, {"role": "user", "content": description}]


def generate(model, tokenizer, description):
    encoded = tokenizer.apply_chat_template(messages(description), tokenize=True, add_generation_prompt=True, enable_thinking=False, return_tensors="pt", return_dict=True).to(model.device)
    model.eval()
    import torch
    with torch.no_grad():
        result = model.generate(**encoded, max_new_tokens=40, do_sample=False, temperature=None, top_p=None, top_k=None, pad_token_id=tokenizer.pad_token_id)
    return tokenizer.decode(result[0, encoded["input_ids"].shape[1]:], skip_special_tokens=True).strip()


def parse_output(raw):
    # Serbest metinden JSON koparmak yerine şemaya tam uyumu değerlendir.
    try:
        obj = json.loads(raw)
        valid = isinstance(obj, dict) and set(obj) == {"category"} and obj["category"] in CATEGORIES
        return obj["category"] if valid else "INVALID", valid
    except (ValueError, TypeError):
        return "INVALID", False


@lru_cache(maxsize=1)
def load():
    from peft import PeftConfig, PeftModel
    from transformers import AutoTokenizer, AutoModelForCausalLM
    path = MODELS / "lora"
    config = PeftConfig.from_pretrained(path)
    tokenizer = AutoTokenizer.from_pretrained(path)
    base = AutoModelForCausalLM.from_pretrained(config.base_model_name_or_path)
    return PeftModel.from_pretrained(base, path), tokenizer


def predict(description):
    model, tokenizer = load()
    raw = generate(model, tokenizer, description)
    label, valid = parse_output(raw)
    return {"category": label if valid else None, "confidence": None, "needs_review": True, "json_valid": valid, "raw": raw, "model": "qwen-lora"}
