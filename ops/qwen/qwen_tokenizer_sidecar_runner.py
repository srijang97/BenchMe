"""Fixed offline Qwen tokenizer runner; copied as one reviewed file only.

This script intentionally has no command-line contract.  It accepts canonical
JSON on stdin, reads only the pinned tokenizer snapshot mounted at the fixed
container path, and never imports or constructs a model.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
from pathlib import Path
import sys


SCHEMA = "qwen-offline-tokenizer-sidecar-v1"
REPOSITORY = "Qwen/Qwen3.8-27B"
REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
IMAGE = "benchme/vllm-gh200@sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9"
IMAGE_DIGEST = "sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9"
ROOT = Path("/hf-snapshot")
RUNTIME = {"python": "3.12.13", "transformers": "5.15.1", "tokenizers": "0.22.2", "vllm": "0.27.1"}
ARTIFACTS = {
    "chat_template.jinja": "c3cf9e34abf4f9e36c2d72165aa9c132d3e2a725b6c2586aaa3a8af9d7a81041",
    "config.json": "191e0af232104ed8b65258cf3fb2b842e288008baca7633c11b82a1ac7203aab",
    "generation_config.json": "e70c136c1b78ddc1fb0905bac8e733a4dc448d4f852a5dd75143fffc70be550e",
    "merges.txt": "a9d356d7bdf1ef4949e3e748e95b8e10ad9d4e2e838eddc38a0a7b6b94d1db8d",
    "tokenizer.json": "0997f410c57a1f4e53b09e4be8f4a172d90edd9564368fb0847030937229b9f3",
    "tokenizer_config.json": "b11349aafa7cdc6a320767cf7ceb29ed82f7eda5d65e8e0819e76f0ce947bf27",
    "vocab.json": "ce99b4cb2983d118806ce0a8b777a35b093e2000a503ebde25853284c9dfa003",
}
ARTIFACTS_SHA256 = "3ae59b9fed1447ef8a98a82f49c18d32485c92057f0aea38611a94d4d1745905"
CHAT_TEMPLATE_SHA256 = "c3cf9e34abf4f9e36c2d72165aa9c132d3e2a725b6c2586aaa3a8af9d7a81041"
OPTIONS = {
    "tokenize": True,
    "add_generation_prompt": True,
    "enable_thinking": False,
    "return_dict": False,
}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def fail(message):
    raise RuntimeError(message)


def parse_request(raw):
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("invalid canonical sidecar JSON") from exc
    if not isinstance(payload, dict) or set(payload) != {"schema_version", "messages", "options"}:
        fail("request fields are not exact")
    if payload["schema_version"] != SCHEMA:
        fail("request schema mismatch")
    if not isinstance(payload["messages"], list) or not payload["messages"]:
        fail("messages are invalid")
    for message in payload["messages"]:
        if not isinstance(message, dict) or set(message) != {"role", "content"}:
            fail("message fields are invalid")
        if not isinstance(message["role"], str) or not isinstance(message["content"], str):
            fail("message values are invalid")
        if message["role"] not in {"system", "user", "assistant", "tool"}:
            fail("message role is not allowed")
    if payload["options"] != OPTIONS or any(type(value) is not bool for value in payload["options"].values()):
        fail("options mismatch")
    if raw != canonical(payload):
        fail("request is not canonical")
    return payload


def main():
    if len(sys.argv) != 1:
        fail("no command-line arguments are accepted")
    raw = sys.stdin.buffer.read()
    request = parse_request(raw)
    files = {}
    for name, expected in ARTIFACTS.items():
        path = ROOT / name
        if not path.is_file():
            fail("required tokenizer artifact is unavailable")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            fail("tokenizer artifact hash mismatch")
        files[name] = actual
    if digest(files) != ARTIFACTS_SHA256:
        fail("tokenizer artifact manifest mismatch")
    from transformers import AutoTokenizer
    import tokenizers
    import transformers

    runtime = {
        "python": platform.python_version(),
        "transformers": transformers.__version__,
        "tokenizers": tokenizers.__version__,
        "vllm": "0.27.1",
    }
    if runtime != RUNTIME:
        fail("tokenizer runtime version mismatch")
    # This is the sole library operation in the runner.  AutoTokenizer does
    # not load model weights; no AutoModel/vLLM/model API is imported here.
    tokenizer = AutoTokenizer.from_pretrained(
        str(ROOT), local_files_only=True, trust_remote_code=False, use_fast=True
    )
    template = tokenizer.chat_template
    if not isinstance(template, str) or hashlib.sha256(template.encode("utf-8")).hexdigest() != CHAT_TEMPLATE_SHA256:
        fail("chat template hash mismatch")
    token_ids = tokenizer.apply_chat_template(request["messages"], **request["options"])
    if not isinstance(token_ids, (list, tuple)) or any(type(item) is not int or item < 0 for item in token_ids):
        fail("tokenizer did not return non-negative integer IDs")
    ids = list(token_ids)
    attestation = {
        "schema_version": SCHEMA,
        "model_repository": REPOSITORY,
        "model_revision": REVISION,
        "container_image": IMAGE,
        "container_digest": IMAGE_DIGEST,
        "runtime": runtime,
        "snapshot_artifacts": files,
        "snapshot_artifacts_sha256": ARTIFACTS_SHA256,
        "chat_template_sha256": CHAT_TEMPLATE_SHA256,
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "messages_sha256": digest(request["messages"]),
        "options_sha256": digest(request["options"]),
        "token_ids_sha256": digest(ids),
        "token_ids_count": len(ids),
        "model_load_attempted": False,
    }
    response = {"schema_version": SCHEMA, "token_ids": ids, "attestation": attestation}
    sys.stdout.write(canonical(response).decode("utf-8"))


if __name__ == "__main__":
    main()
