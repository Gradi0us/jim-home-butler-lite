"""Download the base model that the Jim Lite adapter was trained on into models/base."""
from huggingface_hub import snapshot_download

snapshot_download("Qwen/Qwen3-0.6B", local_dir="models/base")
print("Base model ready in models/base")
