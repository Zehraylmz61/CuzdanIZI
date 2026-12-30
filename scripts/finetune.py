"""Gerçek, completion-only LoRA eğitimi. Temel model / adaptör aynı testte ölçülür."""
import argparse
import json
import random
from datetime import datetime, timezone

from src.config import MODELS, REPORTS, CATEGORIES
from src.finetuned import messages, generate, parse_output
from scripts.prepare_data import prepare


def main():
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments, set_seed
    from sklearn.metrics import accuracy_score, precision_recall_fscore_support
    from torch.utils.data import Dataset

    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="Qwen/Qwen3-0.6B")
    parser.add_argument("--epochs", type=float, default=3)
    parser.add_argument("--learning-rate", type=float, default=2e-4)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--rank", type=int, default=8)
    parser.add_argument("--alpha", type=int, default=16)
    parser.add_argument("--dropout", type=float, default=.05)
    parser.add_argument("--max-steps", type=int, default=-1)
    parser.add_argument("--limit-train", type=int, default=0)
    parser.add_argument("--max-eval", type=int, default=90)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    torch.set_num_threads(args.threads)
    set_seed(42)
    rows, fingerprint = prepare()
    def subset(split, limit=0):
        selected = [r for r in rows if r["split"] == split]
        random.Random(42).shuffle(selected)
        if limit:
            # Kategori dengesini koruyan deterministik alt örneklem.
            buckets = [[r for r in selected if r["category"] == c] for c in CATEGORIES]
            selected = [r for group in zip(*buckets) for r in group][:limit]
        return selected
    training = subset("train", args.limit_train)
    validation = subset("validation", args.max_eval)
    test = subset("test", args.max_eval)
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    tokenizer.pad_token = tokenizer.eos_token
    base = AutoModelForCausalLM.from_pretrained(args.model)
    if torch.cuda.is_available():
        base.to("cuda")

    class ExpenseDataset(Dataset):
        def __init__(self, records):
            self.examples = []
            for row in records:
                chat = messages(row["description"])
                prefix = tokenizer.apply_chat_template(chat, tokenize=True, add_generation_prompt=True, enable_thinking=False)
                completion = json.dumps({"category":row["category"]}, ensure_ascii=False) + tokenizer.eos_token
                full = prefix + tokenizer.encode(completion, add_special_tokens=False)
                if len(full) > 384:
                    continue
                self.examples.append({"input_ids":full, "attention_mask":[1]*len(full), "labels":[-100]*len(prefix)+full[len(prefix):]})
            if not self.examples:
                raise ValueError("Eğitim için uygun uzunlukta örnek yok.")
        def __len__(self):
            return len(self.examples)
        def __getitem__(self, index):
            return self.examples[index]

    def collate(batch):
        width = max(len(b["input_ids"]) for b in batch)
        return {key:torch.tensor([b[key]+[(-100 if key == "labels" else tokenizer.pad_token_id if key == "input_ids" else 0)]*(width-len(b[key])) for b in batch]) for key in ("input_ids", "attention_mask", "labels")}

    def evaluate(model):
        predictions, valid_count, samples = [], 0, []
        for row in test:
            raw = generate(model, tokenizer, row["description"])
            label, valid = parse_output(raw)
            valid_count += valid
            predictions.append(label)
            samples.append({"description":row["description"], "expected":row["category"], "predicted":label, "raw":raw})
        truth = [r["category"] for r in test]
        p,r,f,_ = precision_recall_fscore_support(truth,predictions,labels=CATEGORIES,average="macro",zero_division=0)
        return {"accuracy":accuracy_score(truth,predictions),"precision":float(p),"recall":float(r),"f1":float(f),"json_validity":valid_count/len(test),"samples":samples}

    print("Temel model test ediliyor…", flush=True)
    baseline = evaluate(base)
    config = LoraConfig(r=args.rank,lora_alpha=args.alpha,lora_dropout=args.dropout,bias="none",task_type="CAUSAL_LM",target_modules=["q_proj","v_proj"])
    model = get_peft_model(base, config)
    model.print_trainable_parameters()
    output = MODELS / "lora"
    output.mkdir(parents=True, exist_ok=True)
    arguments = TrainingArguments(output_dir=str(output / "checkpoints"),num_train_epochs=args.epochs,max_steps=args.max_steps,learning_rate=args.learning_rate,per_device_train_batch_size=args.batch_size,per_device_eval_batch_size=args.batch_size,gradient_accumulation_steps=4,weight_decay=.01,eval_strategy="epoch",save_strategy="no",logging_steps=1,report_to="none",seed=42,label_names=["labels"],use_cpu=not torch.cuda.is_available(),dataloader_pin_memory=torch.cuda.is_available())
    trainer = Trainer(model=model,args=arguments,train_dataset=ExpenseDataset(training),eval_dataset=ExpenseDataset(validation),data_collator=collate)
    trainer.train()
    model.save_pretrained(output)
    tokenizer.save_pretrained(output)
    print("Adaptör aynı test kümesinde değerlendiriliyor…", flush=True)
    adapted = evaluate(model)
    report = {"created_at":datetime.now(timezone.utc).isoformat(),"model":args.model,"status":"smoke_test" if args.max_steps > 0 or args.limit_train else "trained","dataset_sha256":fingerprint,"parameters":vars(args),"train_rows":len(training),"validation_rows":len(validation),"test_rows":len(test),"baseline":baseline,"adapted":adapted,"history":trainer.state.log_history,"limitation":"Sınırlı adım deneyi yalnızca eğitim hattını doğrular; başarılı model iddiası değildir. Sentetik veri ve küçük Qwen modelinin Türkçe kapsamı bağımsız gerçek fiş testi gerektirir."}
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "finetuning.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    archive = REPORTS / "experiments"
    archive.mkdir(exist_ok=True)
    (archive / (datetime.now(timezone.utc).strftime("lora-%Y%m%d-%H%M%S") + ".json")).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    for key in ("loss", "eval_loss"):
        logs = [r for r in trainer.state.log_history if key in r]
        if logs:
            plt.plot([r["step"] for r in logs],[r[key] for r in logs],label=key)
    plt.xlabel("Step"); plt.ylabel("Loss"); plt.legend(); plt.tight_layout(); plt.savefig(REPORTS / "finetuning-loss.png"); plt.close()
    print(json.dumps({"status":report["status"],"baseline_f1":baseline["f1"],"adapted_f1":adapted["f1"]}))


if __name__ == "__main__":
    main()
