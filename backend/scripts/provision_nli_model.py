"""Explicit, operator-reviewed Hugging Face NLI provisioning; never called by API."""
import argparse
import hashlib
import json
from pathlib import Path
import re

MODEL = "MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli"
LABELS = {"0":"entailment","1":"neutral","2":"contradiction"}
FILES = {"config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json",
         "special_tokens_map.json", "sentencepiece.bpe.model", "added_tokens.json", "README.md", "LICENSE"}


def sha256_file(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def build_manifest(directory, revision):
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Provide a reviewed full lowercase 40-character revision.")
    files = {p.name: sha256_file(p) for p in directory.iterdir() if p.name in FILES and p.is_file() and not p.is_symlink()}
    if not {"config.json","model.safetensors"} <= files.keys() or not {"tokenizer.json","sentencepiece.bpe.model"} & files.keys():
        raise ValueError("Required safe weights, config or tokenizer missing.")
    config = json.loads((directory/"config.json").read_text(encoding="utf-8"))
    if config.get("id2label") != LABELS or config.get("model_type") != "xlm-roberta" or config.get("auto_map"):
        raise ValueError("Model config/label order differs from the reviewed classifier.")
    return {"model": MODEL, "revision": revision, "id2label": LABELS, "files": files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True, help="Full reviewed model commit SHA (not main or a tag)")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.revision):
        parser.error("Provide a full lowercase 40-character revision.")
    directory = args.output.expanduser().resolve()
    if directory.exists() and any(directory.iterdir()):
        parser.error("Choose a new, empty output directory.")
    from huggingface_hub import HfApi, snapshot_download
    if HfApi().model_info(MODEL, revision=args.revision).sha != args.revision:
        parser.error("Repository revision does not match.")
    directory.mkdir(parents=True, exist_ok=True)
    snapshot_download(repo_id=MODEL, revision=args.revision, local_dir=directory,
                      allow_patterns=sorted(FILES), max_workers=2)
    manifest = build_manifest(directory, args.revision)
    (directory/"originx-nli.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print(f"Provisioned reviewed local candidate: {directory}")
    print(f"Set EVIDENCE_NLI_MODEL_DIR={directory}. Run actual inference/evaluation before claiming model capability.")


if __name__ == "__main__":
    main()
