"""The local model: its status, and the settings a fine-tune would use. Nothing here trains by itself; training is run by a person
on this machine from the exported files, and a tuned model is only switched on after it beats the current one on the held-out pairs."""
import httpx

from app.config import settings

# Starting values for a 3B model on a 16 GB Apple-silicon Mac with MLX LoRA (low-rank adapters). Estimates, to be tuned on the first run.
PARAMETERS = [
    ("base_model", "Qwen/Qwen2.5-3B-Instruct", "The small model that is adapted. Same family as the one running now."),
    ("method", "LoRA (small adapter files)", "Only a few million extra weights are trained; the base model is unchanged and the adapter can be switched off."),
    ("train_on", "Approved FAQ answers + approved notes", "Approved name-free answers and the lessons' own text, as pairs from fixed templates."),
    ("loss_on", "Answer only", "The question is not learned, only how to answer (mask_prompt)."),
    ("lora_layers", "16", "How many of the model's top layers get adapters (num_layers)."),
    ("batch_size", "2", "Examples per step. Small, to fit in 16 GB beside the web, API and database."),
    ("learning_rate", "1e-5", "Step size. Low on purpose: a small, careful nudge."),
    ("epochs", "3", "Passes over the data. Steps = epochs x pairs / batch size."),
    ("max_seq_length", "1024", "Longest example in tokens."),
    ("held_out", "Every 10th pair", "Never trained on; the tuned model is compared with the current one on these."),
    ("promote_if", "Better on held-out, still grounded", "Answers must stay inside the cited passages and not get worse; otherwise the adapter is not used."),
]


def status() -> dict:
    out = {"model": settings.local_llm_model, "url": settings.local_llm_url, "reachable": False, "installed": []}
    try:
        r = httpx.get(f"{settings.local_llm_url}/api/tags", timeout=2)
        out["installed"] = [m["name"] for m in r.json().get("models", [])]
        out["reachable"] = True
    except (httpx.HTTPError, ValueError):
        pass
    return out


def command(steps: int) -> str:
    return ("mlx_lm.lora --model Qwen/Qwen2.5-3B-Instruct --train --fine-tune-type lora --data ./training-data --mask-prompt "
            f"--num-layers 16 --batch-size 2 --learning-rate 1e-5 --iters {steps} --max-seq-length 1024 --adapter-path ./assistant-adapter")
