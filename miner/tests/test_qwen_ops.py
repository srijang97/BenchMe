"""Static, hermetic contract tests for the private Qwen GH200 operations bundle.

These tests never execute an operations script and never contact Docker, SSH,
Lambda, a model endpoint, or the network.  A local ``bash -n`` parse is the
only optional subprocess check.
"""

from __future__ import annotations

import json
import copy
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
OPS = ROOT / "ops" / "qwen"
RUNBOOK = ROOT / "docs" / "miner" / "qwen-lambda-runbook.md"
SCRIPT_NAMES = (
    "build_vllm_gh200.sh",
    "run_vllm_gh200.sh",
    "preflight_vllm_gh200.sh",
    "stop_vllm_gh200.sh",
    "restart_vllm_gh200.sh",
    "collect_evidence_vllm_gh200.sh",
)
EVIDENCE_SCRIPT_NAMES = (
    "build_vllm_gh200.sh",
    "run_vllm_gh200.sh",
    "preflight_vllm_gh200.sh",
    "collect_evidence_vllm_gh200.sh",
)


def _script(name: str) -> str:
    return (OPS / name).read_text(encoding="utf-8")


def _collector_runtime_probe() -> str:
    source = _script("collect_evidence_vllm_gh200.sh")
    marker = "python3 -c '"
    assert marker in source, "collector runtime probe is not implemented"
    start = source.index(marker) + len(marker)
    end = source.index("\n'\n)", start)
    return source[start:end]


def _run_collector_runtime_probe(payload: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", _collector_runtime_probe()],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )


EXPECTED_MODEL_ARGS = [
    "Qwen/Qwen3.8-27B",
    "--revision",
    "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
    "--served-model-name",
    "benchme-qwen3.8-27b-bf16",
    "--host",
    "0.0.0.0",
    "--port",
    "8000",
    "--dtype",
    "bfloat16",
    "--language-model-only",
    "--max-model-len",
    "131072",
    "--max-num-seqs",
    "8",
    "--gpu-memory-utilization",
    "0.92",
    "--enable-prefix-caching",
    "--reasoning-parser",
    "qwen3",
    "--enable-auto-tool-choice",
    "--tool-call-parser",
    "qwen3_coder",
    "--enable-per-request-metrics",
]
EXPECTED_RUNTIME_ARGS = ["serve", *EXPECTED_MODEL_ARGS]
EXPECTED_IMAGE_ID = "sha256:" + "0" * 64
EXPECTED_REPO_DIGEST = "benchme/vllm-gh200@sha256:" + "1" * 64


def _safe_runtime_inspect() -> dict[str, object]:
    return {
        "container": {
            "Id": "container-id-123",
            "Name": "/benchme-qwen38",
            "Image": EXPECTED_IMAGE_ID,
            "State": {"Status": "running", "StartedAt": "2026-08-20T20:00:00Z"},
            "Config": {
                "Image": "benchme/vllm-gh200:0.27.1-6e448d0",
                "Entrypoint": ["/usr/local/bin/vllm", "serve"],
                "Cmd": copy.deepcopy(EXPECTED_MODEL_ARGS),
                "Env": ["PATH=/usr/local/bin"],
            },
            "HostConfig": {
                "IpcMode": "host",
                "Binds": ["/opt/benchme/hf-cache:/root/.cache/huggingface"],
                "PortBindings": {
                    "8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8000"}]
                },
                "DeviceRequests": [
                    {
                        "Driver": "",
                        "Count": -1,
                        "DeviceIDs": None,
                        "Capabilities": [["gpu"]],
                        "Options": {},
                    }
                ],
            },
            "Path": "/usr/local/bin/vllm",
            "Args": copy.deepcopy(EXPECTED_RUNTIME_ARGS),
        },
        "image": {
            "Id": EXPECTED_IMAGE_ID,
            "Architecture": "arm64",
            "Os": "linux",
            "RepoTags": ["benchme/vllm-gh200:0.27.1-6e448d0"],
            "RepoDigests": [EXPECTED_REPO_DIGEST],
        },
    }


def _all_artifacts() -> str:
    parts = [(OPS / name).read_text(encoding="utf-8") for name in SCRIPT_NAMES]
    parts.append(RUNBOOK.read_text(encoding="utf-8"))
    return "\n".join(parts)


def test_task8_artifacts_exist_with_the_owned_file_map():
    expected = [*(OPS / name for name in SCRIPT_NAMES), RUNBOOK]
    missing = [str(path.relative_to(ROOT)) for path in expected if not path.is_file()]

    assert not missing, f"missing Task 8 artifacts: {missing}"


def test_every_operations_script_is_fail_closed_and_private():
    for name in SCRIPT_NAMES:
        source = _script(name)
        assert source.startswith("#!/usr/bin/env bash\n")
        assert "set -euo pipefail" in source
        assert "umask 077" in source


def test_every_operations_script_requires_root_before_mutation():
    for name in SCRIPT_NAMES:
        source = _script(name)
        guard = "if (( EUID != 0 )); then"

        assert guard in source, name
        guard_at = source.index(guard)
        assert guard_at < source.index("umask 077"), name
        assert "sudo -n bash" in source[guard_at : source.index("fi", guard_at) + 2], name
        assert source.index("exit 1", guard_at) < source.index("umask 077"), name


def test_runbook_uses_noninteractive_privileged_script_invocations():
    text = RUNBOOK.read_text(encoding="utf-8")
    script_lines = [
        line
        for line in text.splitlines()
        if line.lstrip().startswith("ssh ") and "/opt/benchme/ops/qwen/" in line and ".sh" in line
    ]

    assert {name for name in SCRIPT_NAMES if any(name in line for line in script_lines)} == set(SCRIPT_NAMES)
    assert len(script_lines) == 9
    for line in script_lines:
        match = re.search(r"/opt/benchme/ops/qwen/([a-z0-9_]+\.sh)", line)
        assert match, line
        expected = f"sudo -n bash /opt/benchme/ops/qwen/{match.group(1)}"
        assert expected in line, line


def test_evidence_scripts_require_numeric_sudo_gid_before_mutation():
    for name in EVIDENCE_SCRIPT_NAMES:
        source = _script(name)
        validation = 'if [[ ! "${SUDO_GID:-}" =~ ^[0-9]+$ ]]; then'

        assert validation in source, name
        validation_at = source.index(validation)
        assert validation_at < source.index("umask 077"), name
        assert validation_at < source.index("mkdir -p", validation_at), name
        assert "sudo -n bash" in source[validation_at : source.index("fi", validation_at) + 2], name


def test_evidence_permissions_are_group_scoped_and_logs_stay_private():
    for name in EVIDENCE_SCRIPT_NAMES:
        source = _script(name)
        allowlisted_variables = (
            ("RUNTIME_FILE", "DISK_FILE")
            if name == "collect_evidence_vllm_gh200.sh"
            else ("EVIDENCE_FILE",)
        )

        for fragment in (
            'chown root:"$SUDO_GID" "$EVIDENCE_DIR"',
            'chmod 0750 "$EVIDENCE_DIR"',
        ):
            assert fragment in source, (name, fragment)

        for variable in allowlisted_variables:
            chown = f'chown root:"$SUDO_GID" "${variable}"'
            chmod = f'chmod 0640 "${variable}"'
            reserve = f'reserve_file "${variable}"'
            assert chown in source, (name, chown)
            assert chmod in source, (name, chmod)
            assert source.index(reserve) < source.index(chmod), name

    build = _script("build_vllm_gh200.sh")
    assert 'chmod 0600 "$BUILD_LOG"' in build
    assert 'chmod 0640 "$BUILD_LOG"' not in build


def test_runbook_documents_group_scoped_evidence_retrieval():
    text = RUNBOOK.read_text(encoding="utf-8")

    for fragment in (
        "SUDO_GID",
        "root:<SUDO_GID>",
        "0750",
        "0640",
        "0600",
        "group-scoped",
        "Do not copy `.log` files",
    ):
        assert fragment in text, fragment


def test_build_script_has_exact_pins_checkout_attestation_and_build_recipe():
    source = _script("build_vllm_gh200.sh")

    for fragment in (
        'VLLM_TAG="v0.27.1"',
        'VLLM_COMMIT="6e448d0ea9bf3d88d898b65449ca6dc2aec170ac"',
        "https://github.com/vllm-project/vllm.git",
        'git -C "$VLLM_SOURCE_DIR" checkout --detach "$VLLM_COMMIT"',
        'git -C "$VLLM_SOURCE_DIR" rev-parse HEAD',
        'refs/tags/$VLLM_TAG^{commit}',
        "sudo env DOCKER_BUILDKIT=1 docker build .",
        "--file docker/Dockerfile",
        "--target vllm-openai",
        "--platform linux/arm64",
        "--tag benchme/vllm-gh200:0.27.1-6e448d0",
        "--build-arg max_jobs=66",
        "--build-arg nvcc_threads=2",
        "--build-arg BUILD_BASE_IMAGE=pytorch/manylinuxaarch64-builder:cuda13.0",
        "--build-arg 'torch_cuda_arch_list=9.0 10.0+PTX'",
        'record source_tag "$VLLM_TAG"',
        'record source_commit "$VLLM_COMMIT"',
        "record image_id",
        "record repo_digest",
        "record started_at_utc",
        "record ended_at_utc",
        "record recipe_sha256",
    ):
        assert fragment in source, fragment

    assert "CUDA_BUILDER_IMAGE=\"pytorch/manylinuxaarch64-builder:cuda13.0\"" in source
    assert "--gpus all" in source
    assert "580.105.08" in source
    assert "nvcc --version" in source
    assert "uname -m" in source
    assert "uname -srv" in source
    assert "docker version" in source
    assert "CUDA 12" not in source
    assert "cuda12" not in source.lower()


def test_build_script_attests_and_passes_declared_manylinux_build_os():
    source = _script("build_vllm_gh200.sh")
    build_start = source.index("sudo env DOCKER_BUILDKIT=1 docker build .")
    build_end = source.index("2>&1 | tee \"$BUILD_LOG\"", build_start)
    build = source[build_start:build_end]

    assert 'readonly BUILD_OS="manylinux"' in source
    assert 'record build_os "$BUILD_OS"' in source
    assert '--build-arg BUILD_OS="$BUILD_OS"' in build
    assert "--build-arg BUILD_OS=manylinux" not in build


def test_build_script_disables_and_records_upstream_wheel_size_gate():
    source = _script("build_vllm_gh200.sh")
    build_start = source.index("sudo env DOCKER_BUILDKIT=1 docker build .")
    build_end = source.index('2>&1 | tee "$BUILD_LOG"', build_start)
    build = source[build_start:build_end]

    assert 'readonly RUN_WHEEL_CHECK="false"' in source
    assert 'record run_wheel_check "$RUN_WHEEL_CHECK"' in source
    assert '--build-arg RUN_WHEEL_CHECK="$RUN_WHEEL_CHECK"' in build
    assert "--build-arg RUN_WHEEL_CHECK=true" not in build


def test_runbook_documents_private_image_wheel_gate_exception():
    text = RUNBOOK.read_text(encoding="utf-8")

    for fragment in (
        "RUN_WHEEL_CHECK=false",
        "private",
        "not uploaded to PyPI",
        "500 MiB",
        "checksum",
        "source tag/commit",
        "image ID",
    ):
        assert fragment in text, fragment


def test_runbook_pairs_manylinux_build_os_with_pinned_arm64_builder():
    text = RUNBOOK.read_text(encoding="utf-8")
    compatibility = text.split("## Frozen recipe and compatibility gate", 1)[1].split("## ", 1)[0]
    table_rows = [
        [cell.strip().strip("`").lower() for cell in line.strip().strip("|").split("|")]
        for line in compatibility.splitlines()
        if line.lstrip().startswith("|")
    ]

    assert ["build os", "manylinux"] in table_rows
    assert re.search(
        r"manylinux[\s\S]{0,300}pytorch/manylinuxaarch64-builder:cuda13\.0",
        compatibility,
    )


def test_build_sets_buildkit_inside_sudo_environment():
    source = _script("build_vllm_gh200.sh")

    assert "sudo env DOCKER_BUILDKIT=1 docker build ." in source
    assert "DOCKER_BUILDKIT=1 sudo docker build ." not in source


def test_collect_evidence_handles_absent_cache_without_fail_fast():
    source = _script("collect_evidence_vllm_gh200.sh")

    for fragment in (
        'readonly HF_CACHE_DIR="/opt/benchme/hf-cache"',
        'if [[ -d "$HF_CACHE_DIR" ]]; then',
        'record_disk cache_state "present"',
        'record_disk df_cache "$(df -h "$HF_CACHE_DIR")"',
        'record_disk du_cache "$(du -sh "$HF_CACHE_DIR")"',
        'record_disk cache_state "absent"',
        'record_disk df_cache "absent"',
        'record_disk du_cache "absent"',
        'STATUS="success"',
    ):
        assert fragment in source, fragment

    assert "df -h /opt/benchme/hf-cache" not in source
    assert "du -sh /opt/benchme/hf-cache" not in source
    assert source.index('if [[ -d "$HF_CACHE_DIR" ]]; then') < source.index('STATUS="success"')


def test_run_launch_uses_declared_pinned_variables_without_literal_duplicates():
    source = _script("run_vllm_gh200.sh")
    start = source.index("CONTAINER_ID=")
    end = source.index("record container_id", start)
    launch = source[start:end]

    for fragment in (
        '"$IMAGE_REF"',
        '"$MODEL"',
        '--served-model-name "$SERVED_MODEL_NAME"',
        '--mount type=bind,src="$SNAPSHOT_HOST_PATH",dst="$SNAPSHOT_CONTAINER_PATH",readonly',
        '--mount type=bind,src="$BLOB_HOST_PATH",dst="$BLOB_CONTAINER_PATH",readonly',
    ):
        assert fragment in launch, fragment

    for literal in (
        "benchme/vllm-gh200@sha256:",
        "Qwen/Qwen3.8-27B",
        "--revision",
        "benchme-qwen3.8-27b-bf16",
    ):
        assert literal not in launch, literal


def test_run_script_has_exact_private_bf16_qwen_recipe_and_cli_gate():
    source = _script("run_vllm_gh200.sh")

    for fragment in (
        'CONTAINER_NAME="benchme-qwen38"',
        'IMAGE_TAG="benchme/vllm-gh200:0.27.1-6e448d0"',
        'IMAGE_DIGEST="sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9"',
        'IMAGE_REF="benchme/vllm-gh200@$IMAGE_DIGEST"',
        'SNAPSHOT_CONTAINER_PATH="/opt/benchme/qwen-snapshot"',
        'MODEL="$MODEL_CONTAINER_PATH"',
        'MODEL_REVISION="1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"',
        'SERVED_MODEL_NAME="benchme-qwen3.8-27b-bf16"',
        "--gpus all",
        "--ipc=host",
        "--publish 127.0.0.1:8000:8000",
        '--mount type=bind,src="$SNAPSHOT_HOST_PATH",dst="$SNAPSHOT_CONTAINER_PATH",readonly',
        '--mount type=bind,src="$BLOB_HOST_PATH",dst="$BLOB_CONTAINER_PATH",readonly',
        "--env HF_HUB_OFFLINE=1",
        "--env TRANSFORMERS_OFFLINE=1",
        "--env HF_DATASETS_OFFLINE=1",
        "--host 0.0.0.0 --port 8000",
        "--dtype bfloat16",
        "--language-model-only",
        "--max-model-len 131072",
        "--max-num-seqs 8",
        "--gpu-memory-utilization 0.92",
        "--enable-prefix-caching",
        "--reasoning-parser qwen3",
        "--enable-auto-tool-choice",
        "--tool-call-parser qwen3_coder",
        "--enable-per-request-metrics",
        "serve --help=all",
        "--entrypoint vllm",
        "--language-model-only",
        "--reasoning-parser",
        "--enable-per-request-metrics",
        "container inspect",
        "already exists",
        "docker stop",
        "docker rm",
    ):
        assert fragment in source, fragment

    launch_start = source.index("CONTAINER_ID=")
    launch_end = source.index('record container_id "$CONTAINER_ID"', launch_start)
    launch = source[launch_start:launch_end]
    assert "--structured-outputs-config.enable_in_reasoning=True" not in launch

    for forbidden in (
        "--quantization",
        "--load-format",
        "--fp8",
        "fp8",
        "--speculative-config",
        "mtp",
        "sglang",
    ):
        assert forbidden not in source.lower(), forbidden


def test_v6_launcher_binds_direct_revision_snapshot_read_only_and_freezes_manifest_before_start():
    source = _script("run_vllm_gh200.sh")

    for fragment in (
        'IMAGE_DIGEST="sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9"',
        'IMAGE_REF="benchme/vllm-gh200@$IMAGE_DIGEST"',
        'MODEL="$MODEL_CONTAINER_PATH"',
        'SNAPSHOT_HOST_PATH="/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/snapshots/$MODEL_REVISION"',
        'BLOB_HOST_PATH="/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/blobs"',
        'SNAPSHOT_CONTAINER_PATH="/opt/benchme/qwen-snapshot"',
        'BLOB_CONTAINER_PATH="/opt/blobs"',
        'python3 "$SNAPSHOT_MANIFEST_RUNNER"',
        '--mount type=bind,src="$SNAPSHOT_HOST_PATH",dst="$SNAPSHOT_CONTAINER_PATH",readonly',
        '--mount type=bind,src="$BLOB_HOST_PATH",dst="$BLOB_CONTAINER_PATH",readonly',
        '--env HF_HUB_OFFLINE=1',
        '--env TRANSFORMERS_OFFLINE=1',
        '--env HF_DATASETS_OFFLINE=1',
        '"$IMAGE_REF"',
        '"$MODEL"',
        'ACTIVE_MANIFEST_FILE=',
    ):
        assert fragment in source, fragment
    assert '--revision "$MODEL_REVISION"' not in source
    assert '--volume /opt/benchme/hf-cache:/root/.cache/huggingface' not in source


def test_v6_runtime_attestor_is_a_fixed_private_post_start_gate():
    source = _script("attest_vllm_gh200.sh")
    assert 'if [[ ! "${SUDO_GID:-}" =~ ^[0-9]+$ ]]; then' in source
    assert '\\${SUDO_GID:-}' not in source
    for fragment in (
        'IMAGE_REF="benchme/vllm-gh200@$IMAGE_DIGEST"',
        'ACTIVE_MANIFEST_FILE="/opt/benchme/qwen-evidence/active-snapshot-manifest.json"',
        'docker image inspect --format',
        'docker container inspect --format',
        'curl --fail --silent --show-error --max-time 30 http://127.0.0.1:8000/version',
        'curl --fail --silent --show-error --max-time 30 http://127.0.0.1:8000/v1/models',
        'docker exec "$CONTAINER_NAME" readlink -f "$MODEL_CONTAINER_PATH"',
        'qwen_runtime_attestation.py',
        'qwen-runtime-attestation-v1',
    ):
        assert fragment in source, fragment
    assert "docker run" not in source
    assert '"--model"' not in source


def test_preflight_gates_request_full_grouped_help_before_flag_checks():
    for name in ("preflight_vllm_gh200.sh", "run_vllm_gh200.sh"):
        source = _script(name)
        full_help = '"$IMAGE_REF" serve --help=all 2>&1'
        required_flags = "for REQUIRED_FLAG in"

        assert full_help in source, name
        assert source.index(full_help) < source.index(required_flags), name
        assert '"--language-model-only"' in source[source.index(required_flags) :], name
        assert '"$IMAGE_REF" serve --help 2>&1' not in source, name


def test_help_gate_matches_pinned_live_parent_child_distinction():
    pinned_full_help = "\n".join(
        (
            "--enable-per-request-metrics",
            "--reasoning-parser",
            "--language-model-only",
            "--structured-outputs-config STRUCTURED_OUTPUTS_CONFIG",
            "--enable-auto-tool-choice",
            "--tool-call-parser",
        )
    )
    expected_help_needles = [
        "--language-model-only",
        "--reasoning-parser",
        "--enable-per-request-metrics",
        "--structured-outputs-config",
        "--enable-auto-tool-choice",
        "--tool-call-parser",
    ]

    for name in ("preflight_vllm_gh200.sh", "run_vllm_gh200.sh"):
        source = _script(name)
        required_block = source.split("for REQUIRED_FLAG in", 1)[1].split("; do", 1)[0]
        actual_help_needles = re.findall(r'"(--[^"\\]+)"', required_block)

        assert actual_help_needles == expected_help_needles, name
        assert all(needle in pinned_full_help for needle in actual_help_needles), name
        assert "--structured-outputs-config.enable-in-reasoning" not in pinned_full_help
        assert "--structured-outputs-config.enable_in_reasoning" not in pinned_full_help


def test_structured_outputs_parser_probe_validates_exact_dotted_launch_form_without_model():
    for name in ("preflight_vllm_gh200.sh", "run_vllm_gh200.sh"):
        source = _script(name)

        assert "STRUCTURED_OUTPUTS_PROBE=" in source, name
        probe_start = source.index("STRUCTURED_OUTPUTS_PROBE=")
        probe_end = source.index('record structured_outputs_parser "$STRUCTURED_OUTPUTS_PROBE"', probe_start)
        probe = source[probe_start:probe_end]

        for fragment in (
            "docker run --rm --pull=never --network none --gpus all",
            "--entrypoint python3",
            "from vllm.config.structured_outputs import StructuredOutputsConfig",
            "from vllm.entrypoints.openai.cli_args import make_arg_parser",
            "make_arg_parser(FlexibleArgumentParser())",
            "parser.parse_args([])",
            "isinstance(config, StructuredOutputsConfig)",
            "config.enable_in_reasoning is not False",
            "print(config)",
            "print(config.enable_in_reasoning)",
        ):
            assert fragment in probe, (name, fragment)

        assert "--structured-outputs-config.enable_in_reasoning=True" not in probe

        for forbidden in (
            '"$MODEL"',
            "--volume",
            "hf-cache",
            "--detach",
            '"{\\"enable_in_reasoning\\": true}"',
        ):
            assert forbidden not in probe, (name, forbidden)

        if name == "run_vllm_gh200.sh":
            assert probe_start < source.index("sudo install -d -m 700 /opt/benchme/hf-cache")


def test_qwen3_tool_parser_canary_is_exact_no_model_and_precedes_launch():
    for name in ("preflight_vllm_gh200.sh", "run_vllm_gh200.sh"):
        source = _script(name)
        assert "TOOL_ARGUMENT_PROBE=" in source, name
        probe_start = source.index("TOOL_ARGUMENT_PROBE=")
        probe_end = source.index(
            'record tool_parser_canary_sha256 "$TOOL_PARSER_CANARY_SHA256"',
            probe_start,
        )
        probe = source[probe_start:probe_end]

        for fragment in (
            "docker run --rm --pull=never --network none --gpus all",
            "--entrypoint python3",
            "import hashlib",
            "import json",
            "from vllm.parser.qwen3 import _qwen3_arg_converter",
            'xml_payload = """<parameter=content>',
            'expected = "    indented\\n\\ntrailing-newline\\n"',
            "json.loads(_qwen3_arg_converter(xml_payload, partial=False))",
            'converted_args != {"content": expected}',
            'parser_module={_qwen3_arg_converter.__module__}',
            'print("parser_alias=qwen3_coder")',
            'hashlib.sha256(converted.encode("utf-8")).hexdigest()',
            'TOOL_PARSER_CANARY_SHA256" =~ ^[0-9a-f]{64}$',
            'record tool_parser_module "$TOOL_PARSER_MODULE"',
            'record tool_parser_alias "$TOOL_PARSER_ALIAS"',
        ):
            assert fragment in probe, (name, fragment)

        for forbidden in ('"$MODEL"', "--volume", "hf-cache", "--detach"):
            assert forbidden not in probe, (name, forbidden)

        if name == "run_vllm_gh200.sh":
            assert probe_start < source.index("sudo install -d -m 700 /opt/benchme/hf-cache")
        else:
            assert probe_start < source.index('STATUS="success"')


def test_collector_runtime_attestation_accepts_safe_running_container():
    result = _run_collector_runtime_probe(_safe_runtime_inspect())

    assert result.returncode == 0, result.stderr
    attestation = json.loads(result.stdout)
    assert attestation["structured_outputs_enable_in_reasoning"] is False
    assert attestation["tool_choice_mode"] == "auto"
    assert attestation["tool_call_parser"] == "qwen3_coder"
    assert attestation["state"] == "running"
    assert attestation["image"] == "benchme/vllm-gh200:0.27.1-6e448d0"
    assert attestation["container_id"] == "container-id-123"
    assert attestation["started_at"] == "2026-08-20T20:00:00Z"
    assert attestation["launch_arguments"] == [
        "vllm",
        *EXPECTED_RUNTIME_ARGS,
    ]
    assert attestation["image_id"] == EXPECTED_IMAGE_ID
    assert attestation["repo_digest"] == EXPECTED_REPO_DIGEST
    assert attestation["docker_options"] == {
        "gpus": "all",
        "ipc": "host",
        "publish": "127.0.0.1:8000:8000",
        "volume": "/opt/benchme/hf-cache:/root/.cache/huggingface",
    }


def test_collector_runtime_attestation_rejects_unsafe_true_runtime_args():
    payload = _safe_runtime_inspect()
    payload["container"]["Args"] = [
        *EXPECTED_RUNTIME_ARGS,
        "--structured-outputs-config.enable_in_reasoning=True",
    ]

    result = _run_collector_runtime_probe(payload)

    assert result.returncode != 0
    assert "unsafe structured-output argument" in result.stderr


def test_collector_runtime_attestation_rejects_absent_runtime_evidence():
    result = _run_collector_runtime_probe(
        {"container": None, "image": _safe_runtime_inspect()["image"]}
    )

    assert result.returncode != 0
    assert "unavailable" in result.stderr.lower()


def test_collector_records_false_only_after_runtime_attestation():
    source = _script("collect_evidence_vllm_gh200.sh")

    assert "'" not in _collector_runtime_probe()
    assert 'record structured_outputs_enable_in_reasoning "unavailable"' in source
    assert 'record structured_outputs_enable_in_reasoning "false"' in source
    assert 'record tool_choice_mode "unavailable"' in source
    assert 'record tool_call_parser "unavailable"' in source
    assert 'record tool_choice_mode "$RUNTIME_TOOL_CHOICE_MODE"' in source
    assert 'record tool_call_parser "$RUNTIME_TOOL_CALL_PARSER"' in source
    assert source.index('record structured_outputs_enable_in_reasoning "false"') > source.index(
        "RUNTIME_ATTESTATION="
    )


@pytest.mark.parametrize(
    ("label", "mutator"),
    [
        (
            "missing auto tool choice",
            lambda payload: payload["container"]["Args"].remove("--enable-auto-tool-choice"),
        ),
        (
            "wrong tool parser",
            lambda payload: payload["container"]["Args"].__setitem__(24, "qwen2_coder"),
        ),
        (
            "reordered tool flags",
            lambda payload: payload["container"]["Args"].__setitem__(
                slice(22, 25),
                ["--tool-call-parser", "qwen3_coder", "--enable-auto-tool-choice"],
            ),
        ),
    ],
)
def test_collector_runtime_attestation_requires_exact_ordered_native_tool_flags(label: str, mutator):
    payload = _safe_runtime_inspect()
    mutator(payload)

    result = _run_collector_runtime_probe(payload)

    assert result.returncode != 0, label
    assert "command mismatch" in result.stderr or "unexpected runtime argument" in result.stderr, label


@pytest.mark.parametrize(
    ("label", "mutator", "expected_error"),
    [
        ("model", lambda payload: payload["container"]["Args"].__setitem__(0, "Other/model"), "command mismatch"),
        ("revision", lambda payload: payload["container"]["Args"].__setitem__(2, "other-revision"), "command mismatch"),
        ("served model", lambda payload: payload["container"]["Args"].__setitem__(4, "other-alias"), "command mismatch"),
        ("host bind", lambda payload: payload["container"]["Args"].__setitem__(6, "127.0.0.2"), "command mismatch"),
        ("port bind", lambda payload: payload["container"]["Args"].__setitem__(8, "9000"), "command mismatch"),
        ("dtype", lambda payload: payload["container"]["Args"].__setitem__(10, "float16"), "command mismatch"),
        ("language-only", lambda payload: payload["container"]["Args"].__setitem__(11, "--multimodal"), "command mismatch"),
        ("max model length", lambda payload: payload["container"]["Args"].__setitem__(13, "65536"), "command mismatch"),
        ("max sequences", lambda payload: payload["container"]["Args"].__setitem__(15, "4"), "command mismatch"),
        ("GPU utilization", lambda payload: payload["container"]["Args"].__setitem__(17, "0.91"), "command mismatch"),
        ("prefix caching", lambda payload: payload["container"]["Args"].__setitem__(18, "--no-prefix-caching"), "command mismatch"),
        ("reasoning parser", lambda payload: payload["container"]["Args"].__setitem__(20, "qwen2"), "command mismatch"),
        ("metrics", lambda payload: payload["container"]["Args"].__setitem__(24, "--no-metrics"), "command mismatch"),
        (
            "configured command",
            lambda payload: payload["container"]["Config"]["Cmd"].__setitem__(13, "65536"),
            "command mismatch",
        ),
        ("IPC", lambda payload: payload["container"]["HostConfig"].__setitem__("IpcMode", "private"), "Docker option mismatch"),
        (
            "volume",
            lambda payload: payload["container"]["HostConfig"].__setitem__(
                "Binds", ["/tmp/cache:/root/.cache/huggingface"]
            ),
            "Docker option mismatch",
        ),
        (
            "private bind",
            lambda payload: payload["container"]["HostConfig"]["PortBindings"]["8000/tcp"][0].__setitem__(
                "HostIp", "0.0.0.0"
            ),
            "Docker option mismatch",
        ),
        (
            "GPU allocation",
            lambda payload: payload["container"]["HostConfig"]["DeviceRequests"][0].__setitem__(
                "Count", 1
            ),
            "Docker option mismatch",
        ),
        (
            "GPU driver nvidia",
            lambda payload: payload["container"]["HostConfig"]["DeviceRequests"][0].__setitem__(
                "Driver", "nvidia"
            ),
            "Docker option mismatch",
        ),
        (
            "GPU driver arbitrary",
            lambda payload: payload["container"]["HostConfig"]["DeviceRequests"][0].__setitem__(
                "Driver", "custom-driver"
            ),
            "Docker option mismatch",
        ),
        (
            "GPU capabilities",
            lambda payload: payload["container"]["HostConfig"]["DeviceRequests"][0].__setitem__(
                "Capabilities", ["gpu"]
            ),
            "Docker option mismatch",
        ),
    ],
)
def test_collector_runtime_attestation_rejects_pinned_drift(label: str, mutator, expected_error: str):
    payload = _safe_runtime_inspect()
    mutator(payload)

    result = _run_collector_runtime_probe(payload)

    assert result.returncode != 0, label
    assert expected_error in result.stderr, label


@pytest.mark.parametrize(
    ("label", "mutator", "expected_error"),
    [
        ("container name", lambda payload: payload["container"].__setitem__("Name", "/other"), "identity mismatch"),
        ("container image ID", lambda payload: payload["container"].__setitem__("Image", "sha256:" + "2" * 64), "container image ID mismatch"),
        ("authoritative image ID", lambda payload: payload["image"].__setitem__("Id", "sha256:" + "3" * 64), "container image ID mismatch"),
        (
            "authoritative image digest",
            lambda payload: payload["image"].__setitem__(
                "RepoDigests", ["other/image@sha256:" + "4" * 64]
            ),
            "authoritative image digest evidence unavailable",
        ),
    ],
)
def test_collector_runtime_attestation_rejects_identity_drift(label: str, mutator, expected_error: str):
    payload = _safe_runtime_inspect()
    mutator(payload)

    result = _run_collector_runtime_probe(payload)

    assert result.returncode != 0, label
    assert expected_error in result.stderr, label


def test_collector_runtime_attestation_rejects_unexpected_extra_argument_without_echoing_it():
    payload = _safe_runtime_inspect()
    payload["container"]["Args"].append("--unexpected-switch=value")

    result = _run_collector_runtime_probe(payload)

    assert result.returncode != 0
    assert "unexpected runtime argument" in result.stderr
    assert "unexpected-switch" not in result.stderr
    assert "unexpected-switch" not in result.stdout


def test_collector_runtime_attestation_rejects_secret_argument_without_echoing_secret():
    payload = _safe_runtime_inspect()
    secret = "--api-key=sk-secret-value"
    payload["container"]["Args"].append(secret)

    result = _run_collector_runtime_probe(payload)

    assert result.returncode != 0
    assert "unexpected runtime argument" in result.stderr
    assert secret not in result.stderr
    assert secret not in result.stdout


def test_runbook_documents_false_structured_outputs_recovery_contract():
    text = RUNBOOK.read_text(encoding="utf-8")

    for fragment in (
        "https://github.com/vllm-project/vllm/issues/50948",
        "https://github.com/vllm-project/vllm/pull/50955",
        "grammar starts at token one",
        "content=null",
        "structured_outputs_enable_in_reasoning=false",
        "enable_in_reasoning=False",
        "sudo docker stop --time 30 benchme-qwen38",
        "sudo docker rm benchme-qwen38",
        "sudo -n bash /opt/benchme/ops/qwen/preflight_vllm_gh200.sh",
        "sudo -n bash /opt/benchme/ops/qwen/run_vllm_gh200.sh",
        "Do not patch or upgrade vLLM during this experiment",
    ):
        assert fragment in text, fragment


def test_runbook_documents_runtime_identity_and_sanitized_command_evidence():
    text = RUNBOOK.read_text(encoding="utf-8")

    for fragment in (
        "runtime_launch_arguments",
        "container image ID",
        "RepoDigests",
        "Qwen/Qwen3.8-27B",
        "--served-model-name benchme-qwen3.8-27b-bf16",
        "--dtype bfloat16",
        "--max-model-len 131072",
        "--max-num-seqs 8",
        "--gpu-memory-utilization 0.92",
        "--publish 127.0.0.1:8000:8000",
        "--ipc=host",
        "--gpus all",
        'DeviceRequests[0].Driver=""',
        "--enable-per-request-metrics",
        "--enable-auto-tool-choice",
        "--tool-call-parser qwen3_coder",
        "tool_choice_mode",
        "tool_call_parser",
        "Task 2",
        "Task 3",
        "f8e1bfe7b25d5ca8eecd3e55ddb15bf1afb7aa94dd681f7ec3f53f43ea1beb0d",
        "unexpected runtime argument",
        "never echoes rejected command arguments",
    ):
        assert fragment in text, fragment


def test_preflight_and_evidence_scripts_are_read_only_and_redaction_safe():
    preflight = _script("preflight_vllm_gh200.sh")
    collect = _script("collect_evidence_vllm_gh200.sh")

    for source in (preflight, collect):
        assert "docker run" not in source.lower() or "serve --help" in source
        assert "docker image inspect" in source
        assert "docker container inspect" in source
        assert "--format" in source
        assert "Config.Env" not in source
        assert "docker inspect --format '{{json" not in source
        assert "printenv" not in source
        assert "/proc/" not in source
        assert "record started_at_utc" in source
        assert "record ended_at_utc" in source
        assert "record recipe_sha256" in source
        assert "record image_id" in source
        assert "record repo_digest" in source
        assert "record driver_version" in source
        assert "record cuda_version" in source
        assert "record docker_version" in source
        assert "record kernel" in source
        assert "record arch" in source
        assert "set -o noclobber" in source


def test_lifecycle_scripts_refuse_implicit_replacement_and_remove_only_named_container():
    stop = _script("stop_vllm_gh200.sh")
    restart = _script("restart_vllm_gh200.sh")

    assert "docker container inspect \"$CONTAINER_NAME\"" in stop
    assert "docker stop --time 30 \"$CONTAINER_NAME\"" in stop
    assert "docker rm \"$CONTAINER_NAME\"" not in stop
    assert '"$SCRIPT_DIR/stop_vllm_gh200.sh"' in restart
    assert 'sudo docker rm "$CONTAINER_NAME"' in restart
    assert "docker rm -f" not in restart
    assert "rm -rf" not in restart


def test_scripts_never_copy_the_benchme_repository_or_use_public_bindings():
    for name in SCRIPT_NAMES:
        source = _script(name)
        lowered = source.lower()
        assert "scp" not in lowered
        assert "rsync" not in lowered
        assert "miner/" not in lowered
        assert "benchme.git" not in lowered
        assert "--publish 0.0.0.0" not in lowered

        clone_lines = [line for line in lowered.splitlines() if "git clone" in line]
        assert all("vllm_repository" in line for line in clone_lines)
        if clone_lines:
            assert "https://github.com/vllm-project/vllm.git" in lowered


def test_runbook_has_operator_commands_and_explicit_safety_boundaries():
    text = RUNBOOK.read_text(encoding="utf-8")

    for fragment in (
        "build_vllm_gh200.sh",
        "run_vllm_gh200.sh",
        "preflight_vllm_gh200.sh",
        "stop_vllm_gh200.sh",
        "restart_vllm_gh200.sh",
        "collect_evidence_vllm_gh200.sh",
        '$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"',
        'ssh -i $env:LAMBDA_SSH_KEY -N -L 18000:127.0.0.1:8000 "ubuntu@$env:LAMBDA_HOST"',
        "/version",
        "/v1/models",
        "/metrics",
        "docker logs",
        "nvidia-smi",
        "df -h",
        "firewall",
        "loopback",
        "pytorch/manylinuxaarch64-builder:cuda13.0",
        "580.105.08",
        "12.8",
        "does not force",
        "2.29 USD/hour",
        "ephemeral",
        "termination loses",
        "never copy the BenchMe repository",
        "Do not delete the HF cache",
        "build-*.txt",
        "preflight-*.txt",
        "server-*.txt",
        "runtime-*.txt",
        "disk-*.txt",
        "No FP8",
        "No quantization",
        "No MTP",
        "No speculative decoding",
        "No SGLang",
        "Native Qwen3 tool calling",
        "No shell, MCP",
    ):
        assert fragment in text, fragment

    assert "LAMBDA_SSH_KEY" in text
    assert "LAMBDA_HOST" in text
    assert "scp" in text
    assert "qwen-evidence" in text
    assert "miner/out/inference" in text
    assert "--rm" in text
    assert "docker rm benchme-qwen38" in text

    for line in text.splitlines():
        if re.search(r"(?i)\b(?:curl|invoke-(?:webrequest|restmethod))\b", line):
            assert "127.0.0.1" in line, line

    evidence_copy_lines = [line for line in text.splitlines() if re.search(r"(?i)\b(?:scp|rsync)\b", line)]
    assert evidence_copy_lines
    assert all("qwen-evidence" in line for line in evidence_copy_lines)
    assert all("BenchMe" not in line and "miner/" not in line for line in evidence_copy_lines)


def test_no_literal_instance_ip_private_key_material_token_or_host_is_tracked():
    text = _all_artifacts()

    ips = re.findall(r"(?<![\w])(?:\d{1,3}\.){3}\d{1,3}(?![\w])", text)
    assert set(ips) <= {"127.0.0.1", "0.0.0.0"}
    assert not re.search(r"(?i)(?:id_(?:rsa|ed25519)|[A-Za-z0-9_.-]+\.pem|BEGIN [A-Z ]*PRIVATE KEY)", text)
    assert not re.search(r"(?i)(?:hf_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9]{20,})", text)
    assert not re.search(r"(?i)Authorization\s*:\s*Bearer\s+\S+", text)
    assert not re.search(r"(?i)ubuntu@(?:[A-Za-z0-9.-]+\.[A-Za-z]{2,}|\d{1,3}(?:\.\d{1,3}){3})", text)


@pytest.mark.parametrize("name", SCRIPT_NAMES)
def test_scripts_parse_with_bash_when_bash_is_available(name: str):
    candidates = [
        shutil.which("bash"),
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
    ]
    bash = None
    for candidate in candidates:
        if not candidate:
            continue
        probe = subprocess.run(
            [candidate, "-c", "exit 0"],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode == 0:
            bash = candidate
            break
    if bash is None:
        pytest.skip("bash is not installed locally; static source checks still apply")

    result = subprocess.run(
        [bash, "-n", str(OPS / name)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
