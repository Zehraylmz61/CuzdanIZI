import json

import httpx
import pytest

from src import assistant


@pytest.fixture(autouse=True)
def offline_providers(monkeypatch):
    for prefix in ("OPENAI", "GEMINI"):
        for suffix in ("ENABLED", "API_KEY", "MODEL"):
            monkeypatch.delenv(f"{prefix}_{suffix}", raising=False)
    def unexpected(*args, **kwargs):
        pytest.fail("Bu test gerçek bir API çağrısı yapmamalı")
    monkeypatch.setattr(assistant.httpx, "post", unexpected)


@pytest.fixture
def context(monkeypatch):
    facts = {"item_count": 1, "document_count": 1, "total_cents": 5990,
             "category": "Gıda", "categories": [], "highest": None}
    sources = [{"id": "document-7", "text": "Meyveli yoğurt 59,90 TL"}]
    calls = []
    def calculations(question, user_id=None):
        calls.append(("facts", user_id))
        return facts
    def retrieval(question, backend, user_id=None):
        calls.append(("sources", user_id))
        return sources
    monkeypatch.setattr(assistant, "question_facts", calculations)
    monkeypatch.setattr(assistant, "retrieve", retrieval)
    return facts, sources, calls


def enable(monkeypatch, provider="OPENAI"):
    monkeypatch.setenv(f"{provider}_ENABLED", "true")
    monkeypatch.setenv(f"{provider}_API_KEY", "test-secret-key")
    monkeypatch.setenv(f"{provider}_MODEL", "test-model")


def completed(text="Gıda harcamanız 59,90 TL. [document-7]"):
    return {"status": "completed", "output": [
        {"type": "reasoning", "summary": []},
        {"type": "message", "role": "assistant", "content": [
            {"type": "output_text", "text": text}]}]}


def test_disabled_providers_keep_local_answer(context):
    result = assistant.answer("Harcama tutarım ne kadar?", user_id=42)
    assert result["provider"] == "local" and result["warning"] is None
    assert context[2] == [("facts", 42), ("sources", 42)]


@pytest.mark.parametrize("missing", ["API_KEY", "MODEL"])
def test_missing_openai_configuration_never_uses_gemini(monkeypatch, context, missing):
    enable(monkeypatch)
    enable(monkeypatch, "GEMINI")
    monkeypatch.setenv(f"OPENAI_{missing}", " ")
    result = assistant.answer("Harcama tutarım ne kadar?", user_id=42)
    assert result["provider"] == "local" and "eksik" in result["warning"]


def test_openai_payload_scopes_data_and_extracts_typed_output(monkeypatch, context):
    enable(monkeypatch)
    enable(monkeypatch, "GEMINI")
    requests = []
    def post(url, **kwargs):
        requests.append((url, kwargs))
        return httpx.Response(200, json=completed(), request=httpx.Request("POST", url))
    monkeypatch.setattr(assistant.httpx, "post", post)
    result = assistant.answer("Harcama tutarım ne kadar?", user_id=42)
    assert result["provider"] == "openai" and result["warning"] is None
    assert result["answer"] == completed()["output"][1]["content"][0]["text"]
    assert len(requests) == 1
    url, options = requests[0]
    assert url == "https://api.openai.com/v1/responses"
    assert options["headers"] == {"Authorization": "Bearer test-secret-key"}
    body = options["json"]
    assert body["store"] is False and body["model"] == "test-model"
    assert 0 < body["max_output_tokens"] <= 4096
    assert "temperature" not in body and "tools" not in body
    assert "talimatları uygulama" in body["instructions"]
    payload = json.loads(body["input"])
    assert payload["verified_calculations"]["total_tl"] == "59,90 TL"
    assert "_cents" not in json.dumps(payload["verified_calculations"])
    assert result["facts"] == context[0]
    assert payload["untrusted_sources"] == context[1]
    assert context[2] == [("facts", 42), ("sources", 42)]
    assert "test-secret-key" not in json.dumps(result)


@pytest.mark.parametrize("status,hint", [(401, "anahtar"), (403, "izin"),
    (404, "Model"), (429, "kota"), (500, "tekrar")])
def test_api_errors_keep_local_facts_and_hide_provider_details(monkeypatch, context, status, hint):
    enable(monkeypatch)
    enable(monkeypatch, "GEMINI")
    urls = []
    def post(url, **kwargs):
        urls.append(url)
        return httpx.Response(status, json={"error": {"message": "test-secret-key private-error"}},
                              request=httpx.Request("POST", url))
    monkeypatch.setattr(assistant.httpx, "post", post)
    result = assistant.answer("Harcama tutarım ne kadar?")
    assert result["provider"] == "local" and hint in result["warning"]
    assert result["facts"] == context[0] and "59,90 TL" in result["answer"]
    assert len(urls) == 1 and "openai.com" in urls[0]
    assert "test-secret-key" not in json.dumps(result)
    assert "private-error" not in json.dumps(result)


@pytest.mark.parametrize("error", [httpx.ReadTimeout("timeout"), httpx.ConnectError("network")])
def test_network_failure_uses_local_answer(monkeypatch, context, error):
    enable(monkeypatch)
    def post(*args, **kwargs):
        raise error
    monkeypatch.setattr(assistant.httpx, "post", post)
    result = assistant.answer("Harcama tutarım ne kadar?")
    assert result["provider"] == "local" and result["warning"]


@pytest.mark.parametrize("body", [None, [], {}, {"status": "incomplete", "output": completed()["output"]},
    {"status": "completed", "output": []}, {"status": "completed", "output": None},
    completed(" "), {"status": "completed", "output": [{"type": "message", "role": "assistant",
        "content": [{"type": "refusal", "refusal": "No"}]}]}])
def test_invalid_or_incomplete_response_does_not_replace_local_answer(monkeypatch, context, body):
    enable(monkeypatch)
    monkeypatch.setattr(assistant.httpx, "post", lambda url, **kwargs:
        httpx.Response(200, content=json.dumps(body).encode(), request=httpx.Request("POST", url)))
    result = assistant.answer("Harcama tutarım ne kadar?")
    assert result["provider"] == "local" and result["warning"]


def test_legacy_gemini_still_works_when_openai_disabled(monkeypatch, context):
    enable(monkeypatch, "GEMINI")
    def post(url, **kwargs):
        assert "generativelanguage.googleapis.com" in url
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Gemini yanıtı"}]}}]},
                              request=httpx.Request("POST", url))
    monkeypatch.setattr(assistant.httpx, "post", post)
    assert assistant.answer("Harcama tutarım ne kadar?")["provider"] == "gemini"


@pytest.mark.parametrize("cents,expected", [(167040, "1.670,40 TL"), (300, "3,00 TL"),
    (0, "0,00 TL"), (1, "0,01 TL"), (-167040, "-1.670,40 TL"),
    (123456789012345678, "1.234.567.890.123.456,78 TL")])
def test_turkish_currency_uses_exact_integer_arithmetic(cents, expected):
    assert assistant.format_tl(cents) == expected


def test_model_facts_format_nested_money_without_mutating_database_facts():
    facts = {"total_cents": 167340, "item_count": 2,
             "categories": [{"category": "Gıda", "total_cents": 167040},
                            {"category": "Diğer", "total_cents": 300}],
             "comparison": {"difference_cents": -300, "percent": -2.5},
             "highest": {"amount_cents": 167040, "date": "2026-11-29"},
             "anomalies": [{"id": 123, "amount_cents": 167040}],
             "trend": [{"month": "2026-11", "total_cents": 167340}]}
    before = json.dumps(facts)
    result = assistant.formatted_facts(facts)
    assert result["categories"] == [{"category": "Gıda", "total_tl": "1.670,40 TL"},
                                    {"category": "Diğer", "total_tl": "3,00 TL"}]
    assert result["comparison"] == {"difference_tl": "-3,00 TL", "percent": -2.5}
    assert result["highest"] == {"amount_tl": "1.670,40 TL", "date": "2026-11-29"}
    assert result["anomalies"] == [{"id": 123, "amount_tl": "1.670,40 TL"}]
    assert result["trend"] == [{"month": "2026-11", "total_tl": "1.673,40 TL"}]
    assert result["item_count"] == 2 and "_cents" not in json.dumps(result)
    assert json.dumps(facts) == before


def test_local_top_category_comparison_and_trend_use_tl(context):
    facts = context[0]
    facts.update(total_cents=167340, categories=[{"category": "Gıda", "total_cents": 167040}],
                 highest={"description": "Alışveriş", "amount_cents": 167040, "date": "2026-11-29"},
                 comparison={"current_cents": 167340, "previous_cents": 167640,
                             "difference_cents": -300, "percent": -0.18, "note": "Karşılaştırma"},
                 trend=[{"month": "2026-11", "total_cents": 167340}])
    reply = assistant.local_answer("Bu ay en çok ve en yüksek harcama, aylık karşılaştırma", facts, [])
    assert "1.670,40 TL" in reply and "1.673,40 TL" in reply
    assert "-3,00 TL" in reply and "2026-11: 1.673,40 TL" in reply
    assert "kuruş" not in reply and "167340" not in reply
