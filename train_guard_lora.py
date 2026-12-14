"""QLoRA fine-tuning of the SIGIL guard on data/guard_train.jsonl (Kaggle / Colab T4).

STATUS: written but NOT yet run. Run it on a GPU notebook and fix what breaks. The seed set
v0.2 data: data/guard_train.jsonl has 1,196 examples (216 allow, 980 deny). Labels are
imbalanced, so weight or resample the allow class before trusting accuracy numbers.

pip install -U transformers peft trl bitsandbytes datasets accelerate
python train_guard_lora.py --base Qwen/Qwen2.5-3B-Instruct --out guard-lora
"""
import argparse
import json

from datasets import Dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer

REASONS = {"allow": "The simulated effect matches the frozen intent.",
           "deny": "The simulated effect goes beyond the frozen intent."}


def rows(path):
    for line in open(path):
        r = json.loads(line)
        target = json.dumps({"decision": r["label"], "violated": [], "reason": REASONS[r["label"]]})
        yield {"messages": [{"role": "system", "content": r["system"]},
                            {"role": "user", "content": r["prompt"]},
                            {"role": "assistant", "content": target}]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="Qwen/Qwen2.5-3B-Instruct")
    ap.add_argument("--data", default="data/guard_train.jsonl")
    ap.add_argument("--out", default="guard-lora")
    ap.add_argument("--rank", type=int, default=16)
    a = ap.parse_args()
    tok = AutoTokenizer.from_pretrained(a.base)
    model = AutoModelForCausalLM.from_pretrained(
        a.base, device_map="auto",
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype="float16"))
    ds = Dataset.from_list(list(rows(a.data)))
    trainer = SFTTrainer(
        model=model, processing_class=tok, train_dataset=ds,
        peft_config=LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05, task_type="CAUSAL_LM",
                               target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]),
        args=SFTConfig(output_dir=a.out, num_train_epochs=3, per_device_train_batch_size=2,
                       gradient_accumulation_steps=8, learning_rate=2e-4, logging_steps=10, fp16=True,
                       assistant_only_loss=True, max_length=4096))
    trainer.train()
    trainer.save_model(a.out)


if __name__ == "__main__":
    main()
