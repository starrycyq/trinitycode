import pytest
from trinitycode.infrastructure.llm.adapters import LLMResponse


def test_LLMResponse_total_tokens_matches_sum():
    # 不变量: total_tokens 必须等于 prompt_tokens + completion_tokens；
    # 当前实现默认 0 且无 __post_init__ 校验/推导，导致 token 统计自相矛盾。
    resp = LLMResponse(content="hi", model="m", prompt_tokens=10, completion_tokens=7)
    assert resp.total_tokens == resp.prompt_tokens + resp.completion_tokens == 17


def test_LLMResponse_rejects_negative_tokens():
    # 非法输入: token 计数不能为负，构造时必须拒绝，否则成本/用量统计被污染。
    with pytest.raises(ValueError) as exc_info:
        resp = LLMResponse(content="hi", model="m", prompt_tokens=-1, completion_tokens=0)
        pytest.fail(f"负 token 被静默接受: prompt_tokens={resp.prompt_tokens}")
    assert "token" in str(exc_info.value).lower()


def test_LLMResponse_rejects_negative_cost_and_latency():
    # 非法输入: 花费与耗时为物理非负量，负值必须被拒绝而不是静默接受。
    with pytest.raises(ValueError) as exc_info:
        resp = LLMResponse(content="hi", model="m", latency_ms=-5.0, cost=-0.01)
        pytest.fail(f"负 cost/latency 被静默接受: cost={resp.cost}, latency_ms={resp.latency_ms}")
    message = str(exc_info.value).lower()
    assert "cost" in message or "latency" in message

import pytest
from trinitycode.infrastructure.llm.adapters import BaseAdapter

class _DummyAdapter(BaseAdapter):

    def generate(self, prompt, system_prompt=None):
        return 'ok'

    def generate_with_metadata(self, prompt, system_prompt=None, **kwargs):
        return {'content': 'ok'}

    async def generate_async(self, prompt, system_prompt=None, **kwargs):
        return {'content': 'ok'}

    def stream(self, prompt, system_prompt=None, **kwargs):
        yield 'ok'

@pytest.mark.parametrize('content, expected', [(None, ''), ('', ''), ('hello', 'hello'), (123, '123')])
def test_BaseAdapter_extract_content_always_returns_str(content, expected):
    result = BaseAdapter._extract_content({'choices': [{'message': {'content': content}}]})
    assert type(result) is str
    assert result == expected

def test_BaseAdapter_extract_content_reasoning_fallback_and_empty_choices():
    assert BaseAdapter._extract_content({'choices': [{'message': {'content': '', 'reasoning_content': 'think'}}]}) == 'think'
    assert BaseAdapter._extract_content({'choices': []}) == ''
    assert BaseAdapter._extract_content({}) == ''
    assert BaseAdapter._extract_content({'choices': [{'message': None}]}) == ''

def test_BaseAdapter_usage_snapshot_isolation_and_reset():
    adapter = _DummyAdapter(api_key='k', model='m')
    assert adapter.get_usage() == {'prompt_tokens': 0, 'completion_tokens': 0, 'calls': 0}
    snapshot = adapter.get_usage()
    snapshot['calls'] = 999
    assert adapter.get_usage()['calls'] == 0, 'get_usage 返回了内部字典引用'
    adapter._total_usage.update(prompt_tokens=10, completion_tokens=5, calls=2)
    assert adapter.get_usage() == {'prompt_tokens': 10, 'completion_tokens': 5, 'calls': 2}
    adapter.reset_usage()
    assert adapter.get_usage() == {'prompt_tokens': 0, 'completion_tokens': 0, 'calls': 0}