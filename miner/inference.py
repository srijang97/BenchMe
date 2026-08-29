"""Provider-neutral inference contracts and recipe utilities."""

from dataclasses import dataclass, field
from collections.abc import Mapping as MappingABC
import hashlib
import json
import math
from pathlib import Path
from types import MappingProxyType
from typing import Any, Dict, Mapping, Optional, Tuple


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: Optional[int] = None
    reasoning_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    content_tokens: Optional[int] = None
    unassigned_tokens: Optional[int] = None
    accounting_status: Optional[str] = None


@dataclass(frozen=True)
class TimingMetrics:
    queue_ms: Optional[float] = None
    server_ttft_ms: Optional[float] = None
    client_ttft_ms: Optional[float] = None
    decode_ms: Optional[float] = None
    mean_itl_ms: Optional[float] = None
    tokens_per_second: Optional[float] = None


@dataclass(frozen=True)
class InferenceProvenance:
    provider: str
    served_model_alias: Optional[str] = None
    model_repository: Optional[str] = None
    model_revision: Optional[str] = None
    experiment_id: Optional[str] = None
    run_id: Optional[str] = None
    request_id: Optional[str] = None
    recipe_hash: Optional[str] = None
    telemetry_ref: Optional[str] = None


@dataclass
class LLMResult:
    text: str
    tool_events: int
    cost_usd: float
    elapsed_ms: float
    num_turns: int
    rc: int
    ok: bool
    failure: Optional[str]
    reason: Optional[str] = None
    parsed_json: Optional[Any] = None
    finish_reason: Optional[str] = None
    reasoning_text: Optional[str] = None
    usage: TokenUsage = field(default_factory=TokenUsage)
    timing: TimingMetrics = field(default_factory=TimingMetrics)
    provenance: Optional[InferenceProvenance] = None
    attempts: Tuple[Dict[str, Any], ...] = ()


def _validate_json_mapping_keys(value: Any) -> None:
    if isinstance(value, MappingABC):
        for key, child in value.items():
            if not isinstance(key, str):
                raise TypeError('canonical JSON object keys must be strings')
            _validate_json_mapping_keys(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            _validate_json_mapping_keys(child)


def canonical_json_bytes(value: Any) -> bytes:
    _validate_json_mapping_keys(value)
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


@dataclass(frozen=True)
class InferenceRecipe:
    identity: Mapping[str, Any]
    engine: Mapping[str, Any]
    server: Mapping[str, Any]
    sampling: Mapping[str, Any]
    retry: Mapping[str, Any]
    cost: Mapping[str, Any]
    recipe_hash: str
    schema_version: int = 1
    prompt: Mapping[str, Any] = field(
        default_factory=lambda: MappingProxyType(
            {"preserve_thinking": None, "system_instruction": None}
        )
    )

    def __getitem__(self, key: str) -> Any:
        try:
            return getattr(self, key)
        except AttributeError:
            raise KeyError(key) from None


Recipe = InferenceRecipe
FrozenRecipe = InferenceRecipe


_RECIPE_FIELDS = {
    'identity': {
        'provider',
        'model_repository',
        'model_revision',
        'served_model_alias',
        'precision',
        'quantization',
    },
    'engine': {'name', 'version'},
    'server': {'base_url_env', 'api', 'structured_output'},
    'sampling': {
        'temperature',
        'top_p',
        'top_k',
        'min_p',
        'presence_penalty',
        'repetition_penalty',
        'enable_thinking',
        'reasoning_effort',
        'max_tokens',
    },
    'retry': {'max_attempts', 'connect_timeout_seconds', 'read_timeout_seconds'},
    'cost': {'lambda_usd_per_hour'},
}


def _invalid_recipe(message: str) -> None:
    raise ValueError(f'invalid inference recipe: {message}')


def _require_object(value: Any, name: str) -> dict:
    return _require_object_with_fields(value, name, _RECIPE_FIELDS[name])


def _require_object_with_fields(value: Any, name: str, expected: set[str]) -> dict:
    if not isinstance(value, dict):
        _invalid_recipe(f'{name} must be an object')
    actual = set(value)
    missing = expected - actual
    extra = actual - expected
    if missing:
        _invalid_recipe(f'{name} is missing fields: {sorted(missing)}')
    if extra:
        _invalid_recipe(f'{name} has unknown fields: {sorted(extra)}')
    return value


def _require_nonempty_string(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _invalid_recipe(f'{name} must be a non-empty string')
    return value


def _require_number(value: Any, name: str, *, minimum: Optional[float] = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _invalid_recipe(f'{name} must be a finite number')
    if not math.isfinite(float(value)):
        _invalid_recipe(f'{name} must be a finite number')
    if minimum is not None and value < minimum:
        _invalid_recipe(f'{name} must be at least {minimum}')
    return float(value)


def _require_positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        _invalid_recipe(f'{name} must be a positive integer')
    return value


def _require_unit_interval(value: Any, name: str) -> float:
    number = _require_number(value, name, minimum=0.0)
    if number > 1.0:
        _invalid_recipe(f'{name} must be at most 1.0')
    return number


def _require_positive_number(value: Any, name: str) -> float:
    number = _require_number(value, name, minimum=0.0)
    if number <= 0.0:
        _invalid_recipe(f'{name} must be greater than 0.0')
    return number


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(child) for key, child in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(child) for child in value)
    return value


def _reject_duplicate_keys(pairs: Any) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON object key: {key!r}')
        result[key] = value
    return result


def _contains_key(value: Any, target: str) -> bool:
    if isinstance(value, dict):
        return target in value or any(_contains_key(child, target) for child in value.values())
    if isinstance(value, list):
        return any(_contains_key(child, target) for child in value)
    return False


def load_recipe(path: Any) -> InferenceRecipe:
    recipe_path = Path(path)
    try:
        payload = json.loads(
            recipe_path.read_text(encoding='utf-8'),
            object_pairs_hook=_reject_duplicate_keys,
        )
    except (OSError, UnicodeError, ValueError) as exc:
        _invalid_recipe(f'cannot read {recipe_path}: {exc}')
    if not isinstance(payload, dict):
        _invalid_recipe('top level must be an object')

    recipe_hash = canonical_sha256(payload)
    schema_marker = payload.get('schema_version')
    is_v2 = 'schema_version' in payload
    if is_v2:
        if isinstance(schema_marker, bool) or schema_marker != 2:
            _invalid_recipe('schema_version must be 2 for versioned recipes')
        if _contains_key(payload, 'thinking_token_budget'):
            _invalid_recipe('thinking_token_budget is not supported')
        expected_sections = set(_RECIPE_FIELDS) | {'schema_version', 'prompt'}
    else:
        expected_sections = set(_RECIPE_FIELDS)
    actual_sections = set(payload)
    missing_sections = expected_sections - actual_sections
    extra_sections = actual_sections - expected_sections
    if missing_sections:
        _invalid_recipe(f'missing sections: {sorted(missing_sections)}')
    if extra_sections:
        _invalid_recipe(f'unknown sections: {sorted(extra_sections)}')

    identity = _require_object(payload['identity'], 'identity')
    _require_nonempty_string(identity['provider'], 'identity.provider')
    _require_nonempty_string(identity['model_repository'], 'identity.model_repository')
    _require_nonempty_string(identity['model_revision'], 'identity.model_revision')
    _require_nonempty_string(identity['served_model_alias'], 'identity.served_model_alias')
    _require_nonempty_string(identity['precision'], 'identity.precision')
    if identity['quantization'] is not None:
        _invalid_recipe('identity.quantization must be null for the baseline recipe')

    engine = _require_object(payload['engine'], 'engine')
    _require_nonempty_string(engine['name'], 'engine.name')
    _require_nonempty_string(engine['version'], 'engine.version')

    server_expected = set(_RECIPE_FIELDS['server'])
    if is_v2:
        server_expected |= {'structured_outputs_enable_in_reasoning', 'return_token_ids'}
    server = _require_object_with_fields(payload['server'], 'server', server_expected)
    if server['base_url_env'] != 'BENCHME_QWEN_BASE_URL':
        _invalid_recipe('server.base_url_env must be BENCHME_QWEN_BASE_URL')
    if server['api'] != 'openai-compatible':
        _invalid_recipe('server.api must be openai-compatible')
    if server['structured_output'] != 'json_schema':
        _invalid_recipe('server.structured_output must be json_schema')
    if is_v2:
        if server['structured_outputs_enable_in_reasoning'] is not False:
            _invalid_recipe('server.structured_outputs_enable_in_reasoning must be false')
        if server['return_token_ids'] is not True:
            _invalid_recipe('server.return_token_ids must be true')

    sampling = _require_object(payload['sampling'], 'sampling')
    _require_number(sampling['temperature'], 'sampling.temperature', minimum=0.0)
    _require_unit_interval(sampling['top_p'], 'sampling.top_p')
    _require_unit_interval(sampling['min_p'], 'sampling.min_p')
    _require_number(sampling['presence_penalty'], 'sampling.presence_penalty')
    _require_number(sampling['repetition_penalty'], 'sampling.repetition_penalty', minimum=0.0)
    _require_positive_int(sampling['top_k'], 'sampling.top_k')
    _require_positive_int(sampling['max_tokens'], 'sampling.max_tokens')
    if not isinstance(sampling['enable_thinking'], bool):
        _invalid_recipe('sampling.enable_thinking must be a boolean')
    if sampling['reasoning_effort'] is not None:
        _require_nonempty_string(sampling['reasoning_effort'], 'sampling.reasoning_effort')
    if is_v2:
        allowed_efforts = {'xhigh', 'medium', 'low'}
        if sampling['enable_thinking'] and sampling['reasoning_effort'] not in allowed_efforts:
            _invalid_recipe('sampling.reasoning_effort must be xhigh, medium, or low for thinking')
        if not sampling['enable_thinking'] and sampling['reasoning_effort'] is not None:
            _invalid_recipe('sampling.reasoning_effort must be null for non-thinking')

    prompt = {'preserve_thinking': None, 'system_instruction': None}
    if is_v2:
        prompt = _require_object_with_fields(
            payload['prompt'], 'prompt', {'preserve_thinking', 'system_instruction'}
        )
        if not isinstance(prompt['preserve_thinking'], bool):
            _invalid_recipe('prompt.preserve_thinking must be a boolean')
        if prompt['system_instruction'] is not None:
            _require_nonempty_string(prompt['system_instruction'], 'prompt.system_instruction')

    retry = _require_object(payload['retry'], 'retry')
    _require_positive_int(retry['max_attempts'], 'retry.max_attempts')
    _require_positive_int(retry['connect_timeout_seconds'], 'retry.connect_timeout_seconds')
    _require_positive_int(retry['read_timeout_seconds'], 'retry.read_timeout_seconds')

    cost = _require_object(payload['cost'], 'cost')
    _require_positive_number(cost['lambda_usd_per_hour'], 'cost.lambda_usd_per_hour')

    frozen_sections = {
        section: _freeze(payload[section])
        for section in _RECIPE_FIELDS
    }
    return InferenceRecipe(
        identity=frozen_sections['identity'],
        engine=frozen_sections['engine'],
        server=frozen_sections['server'],
        sampling=frozen_sections['sampling'],
        retry=frozen_sections['retry'],
        cost=frozen_sections['cost'],
        recipe_hash=recipe_hash,
        schema_version=2 if is_v2 else 1,
        prompt=_freeze(prompt),
    )
