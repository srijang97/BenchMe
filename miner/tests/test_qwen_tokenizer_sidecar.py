from __future__ import annotations

import copy
import hashlib
import json

import pytest

from miner import qwen_tokenizer_sidecar as sidecar


MESSAGES = [
    {"role": "system", "content": "You are a bounded specification assistant."},
    {"role": "user", "content": "Describe the source-only behavior."},
]


def _response(token_ids=(11, 22, 33)):
    request = sidecar.build_request(MESSAGES)
    ids = list(token_ids)
    request_obj = json.loads(request)
    attestation = {
        "schema_version": sidecar.SIDECAR_SCHEMA_VERSION,
        "model_repository": sidecar.MODEL_REPOSITORY,
        "model_revision": sidecar.MODEL_REVISION,
        "container_image": sidecar.CONTAINER_IMAGE,
        "container_digest": sidecar.CONTAINER_DIGEST,
        "runtime": dict(sidecar.RUNTIME_VERSIONS),
        "snapshot_artifacts": dict(sidecar.SNAPSHOT_ARTIFACTS),
        "snapshot_artifacts_sha256": sidecar.SNAPSHOT_ARTIFACTS_SHA256,
        "chat_template_sha256": sidecar.CHAT_TEMPLATE_SHA256,
        "input_sha256": hashlib.sha256(request).hexdigest(),
        "messages_sha256": sidecar.canonical_sha256(request_obj["messages"]),
        "options_sha256": sidecar.canonical_sha256(request_obj["options"]),
        "token_ids_sha256": sidecar.canonical_sha256(ids),
        "token_ids_count": len(ids),
        "model_load_attempted": False,
    }
    return {
        "schema_version": sidecar.SIDECAR_SCHEMA_VERSION,
        "token_ids": ids,
        "attestation": attestation,
    }, request


def test_request_contract_rejects_command_and_path_injection():
    payload = json.loads(sidecar.build_request(MESSAGES))
    payload["command"] = "curl https://attacker.invalid"
    with pytest.raises(sidecar.SidecarMismatch, match="field|schema"):
        sidecar.parse_request(json.dumps(payload).encode("utf-8"))

    with pytest.raises(sidecar.SidecarMismatch, match="option|schema"):
        sidecar.build_request(MESSAGES, options={"path": "/etc/passwd"})
    with pytest.raises(sidecar.SidecarMismatch, match="option|schema"):
        sidecar.build_request(MESSAGES, options={})

    argv = sidecar.build_ssh_argv("C:/approved/key")
    assert "curl" not in " ".join(argv)
    command = " ".join(argv)
    assert sidecar.REMOTE_SNAPSHOT_PATH in command
    assert sidecar.REMOTE_RUNNER_PATH in command


def test_exact_attestation_and_ids_pass():
    response, request = _response()
    verified = sidecar.verify_response(response, request)
    assert verified.token_ids == (11, 22, 33)
    assert verified.attestation_sha256 == sidecar.response_sha256(response)


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("attestation", "model_revision", "wrong-revision"),
        ("attestation", "container_digest", "sha256:" + "0" * 64),
        ("attestation", "chat_template_sha256", "0" * 64),
        ("attestation", "snapshot_artifacts_sha256", "0" * 64),
        ("runtime", "transformers", "0.0.0"),
        ("attestation", "token_ids_sha256", "0" * 64),
        ("attestation", "token_ids_count", 99),
    ],
)
def test_mismatched_attestation_fields_fail_closed(section, field, value):
    response, request = _response()
    tampered = copy.deepcopy(response)
    if section == "runtime":
        tampered["attestation"]["runtime"][field] = value
    else:
        tampered[section][field] = value
    with pytest.raises(sidecar.SidecarMismatch):
        sidecar.verify_response(tampered, request)


def test_mismatched_returned_ids_fail_even_when_attestation_was_not_changed():
    response, request = _response()
    response["token_ids"] = [11, 22, 99]
    with pytest.raises(sidecar.SidecarMismatch, match="token"):
        sidecar.verify_response(response, request)


def test_non_integer_or_boolean_ids_fail():
    response, request = _response()
    response["token_ids"] = [11, True]
    with pytest.raises(sidecar.SidecarMismatch, match="integer"):
        sidecar.verify_response(response, request)


def test_provider_factory_runs_only_after_token_attestation():
    response, request = _response()
    calls = []

    def provider_factory(token_ids):
        calls.append(token_ids)
        return "provider"

    assert sidecar.construct_after_attestation(response, request, provider_factory) == "provider"
    assert calls == [(11, 22, 33)]

    bad = copy.deepcopy(response)
    bad["attestation"]["container_digest"] = "sha256:" + "0" * 64
    calls.clear()
    with pytest.raises(sidecar.SidecarMismatch):
        sidecar.construct_after_attestation(bad, request, provider_factory)
    assert calls == []


def test_sidecar_command_has_no_provider_or_server_flags():
    argv = sidecar.build_ssh_argv("C:/approved/key")
    command = " ".join(argv)
    assert "vllm serve" not in command
    assert "--network none" in command
    assert "--gpus" not in command
    assert "--entrypoint python3" in command
