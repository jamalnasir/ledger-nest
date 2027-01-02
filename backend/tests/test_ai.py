"""AI features: connecting a provider, reading documents, suggestions, and the record of
every call. No test calls a real provider: the stand-in answers, or the request a real
provider would be sent is captured and checked.
"""

import base64
import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.ai import provider as providers
from app.ai.provider import AIError, AnthropicProvider, FilePart, build_provider
from app.core.config import get_settings
from tests.helpers import Account, register
from tests.test_ledger import ENTRIES, TODAY, _body, _codes, _member
from tests.test_tax import _party, _rate

AI = "/api/v1/ai"
COMPANIES = "/api/v1/organisations/current/companies"
SCHEMA = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}


@pytest.fixture
def stand_in(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The server's own provider is the stand-in that calls nobody."""
    monkeypatch.setenv("AI_PROVIDER", "fake")
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()


def _allow(client: TestClient, ada: Account, allowed: bool = True) -> None:
    company = client.get(COMPANIES, headers=ada.headers).json()[0]
    body = {
        "name": company["name"],
        "base_currency": company["base_currency"],
        "ai_enabled": allowed,
    }
    response = client.put(f"{COMPANIES}/{company['id']}", json=body, headers=ada.headers)
    assert response.status_code == 200, response.text


def _document(read: dict[str, Any] | str, filename: str = "bill.pdf") -> dict[str, str]:
    """A "PDF" the stand-in reads as exactly this."""
    raw = read.encode() if isinstance(read, str) else json.dumps(read).encode()
    return {
        "filename": filename,
        "media_type": "application/pdf",
        "data": base64.b64encode(raw).decode(),
    }


def _read(**changes: Any) -> dict[str, Any]:
    return {
        "document_type": "bill",
        "vendor_name": "globex",
        "vendor_tax_number": None,
        "document_number": "INV-77",
        "document_date": str(TODAY),
        "due_date": None,
        "currency": "USD",
        "prices_include_tax": False,
        "paid": False,
        "lines": [
            {
                "description": "Paper",
                "quantity": "10",
                "unit_price": "4.50",
                "account_code": "6300",
                "tax_rate_id": None,
                "tax_percent": "5",
            },
            {
                "description": "Delivery",
                "quantity": "1",
                "unit_price": "15",
                "account_code": "9999",
                "tax_rate_id": None,
                "tax_percent": None,
            },
        ],
        "subtotal": "60.00",
        "tax_total": "2.25",
        "total": "62.25",
        "notes": None,
        **changes,
    }


def test_ai_is_off_until_connected_and_allowed(client: TestClient, stand_in: None) -> None:
    ada = register(client, "ada@example.com")
    clerk = _member(client, ada, "cal@example.com", "clerk")
    status = client.get(f"{AI}/status", headers=ada.headers).json()
    assert status == {"configured": True, "enabled": False, "provider": "fake", "model": "stand-in"}
    refused = client.post(f"{AI}/documents/read", json=_document(_read()), headers=ada.headers)
    assert refused.status_code == 409
    assert "off for this company" in refused.json()["detail"]

    _allow(client, ada)
    assert client.get(f"{AI}/status", headers=clerk.headers).json()["enabled"] is True
    # Allowing it, and seeing what was asked, are for admins.
    assert client.get(f"{AI}/runs", headers=clerk.headers).status_code == 403
    assert client.get(f"{AI}/connection", headers=clerk.headers).status_code == 403


def test_without_a_provider_nothing_is_sent(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    _allow(client, ada)
    assert client.get(f"{AI}/status", headers=ada.headers).json()["configured"] is False
    response = client.post(f"{AI}/documents/read", json=_document(_read()), headers=ada.headers)
    assert response.status_code == 409
    assert "No AI provider is connected" in response.json()["detail"]


def test_a_document_is_read_into_a_proposal(client: TestClient, stand_in: None) -> None:
    ada = register(client, "ada@example.com")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    _allow(client, ada)
    codes = _codes(client, ada)
    vat = _rate(client, ada, codes, "VAT 5%", rate="5")
    vendor = _party(client, ada, "vendor")

    assert (
        client.post(
            f"{AI}/documents/read", json=_document(_read()), headers=viewer.headers
        ).status_code
        == 403
    )
    response = client.post(f"{AI}/documents/read", json=_document(_read()), headers=ada.headers)
    assert response.status_code == 200, response.text
    proposal = response.json()
    assert (proposal["suggested_kind"], proposal["vendor_id"], proposal["vendor_name"]) == (
        "bill",
        vendor,
        "Globex",
    )
    assert (proposal["document_number"], proposal["document_date"], proposal["total"]) == (
        "INV-77",
        str(TODAY),
        "62.2500",
    )
    # The account and tax rate are the company's own; what it does not have is left empty.
    assert proposal["lines"] == [
        {
            "description": "Paper",
            "quantity": "10.0000",
            "unit_price": "4.5000",
            "account_id": codes["6300"],
            "tax_rate_id": vat,
        },
        {
            "description": "Delivery",
            "quantity": "1.0000",
            "unit_price": "15.0000",
            "account_id": None,
            "tax_rate_id": None,
        },
    ]
    assert proposal["warnings"] == []
    assert proposal["possible_duplicates"] == []
    # Nothing was saved but the record of the call.
    assert client.get("/api/v1/purchases/bills", headers=ada.headers).json()["total"] == 0
    assert client.get(ENTRIES, headers=ada.headers).json()["total"] == 0
    runs = client.get(f"{AI}/runs", headers=ada.headers).json()
    assert runs["total"] == 1
    run = runs["items"][0]
    assert (run["task"], run["status"], run["subject"], run["user_email"]) == (
        "read_document",
        "ok",
        "bill.pdf",
        ada.email,
    )
    assert run["output"]["vendor_name"] == "globex"

    # Warnings: totals that do not add up, another currency, an unknown vendor and rate.
    odd = _read(vendor_name="Nobody Ltd", currency="EUR", subtotal="99.00")
    odd["lines"][0]["tax_percent"] = "7"
    warnings = client.post(f"{AI}/documents/read", json=_document(odd), headers=ada.headers).json()[
        "warnings"
    ]
    assert len(warnings) == 4
    assert any("add up to 60.00" in w for w in warnings)
    assert any("EUR" in w for w in warnings)
    assert any("Nobody Ltd is not among your vendors" in w for w in warnings)
    assert any("7% tax" in w for w in warnings)

    # A receipt that is already paid is proposed as an expense.
    receipt = _read(document_type="receipt", paid=True, prices_include_tax=True, total="60.00")
    assert (
        client.post(f"{AI}/documents/read", json=_document(receipt), headers=ada.headers).json()[
            "suggested_kind"
        ]
        == "expense"
    )


def test_a_document_already_in_the_books_is_flagged(client: TestClient, stand_in: None) -> None:
    ada = register(client, "ada@example.com")
    _allow(client, ada)
    codes = _codes(client, ada)
    vendor = _party(client, ada, "vendor")
    line = {
        "description": "Paper",
        "quantity": "10",
        "unit_price": "4.50",
        "account_id": codes["6300"],
    }
    by_reference = client.post(
        "/api/v1/purchases/bills",
        json={
            "vendor_id": vendor,
            "bill_date": "2020-01-01",
            "reference": "INV-77",
            "lines": [line],
        },
        headers=ada.headers,
    ).json()
    by_amount = client.post(
        "/api/v1/purchases/bills",
        json={
            "vendor_id": vendor,
            "bill_date": str(TODAY),
            "post": True,
            "lines": [{**line, "unit_price": "6.225"}],
        },
        headers=ada.headers,
    ).json()
    assert by_amount["total"] == "62.2500"
    found = client.post(
        f"{AI}/documents/read", json=_document(_read()), headers=ada.headers
    ).json()["possible_duplicates"]
    assert {(d["kind"], d["id"]) for d in found} == {
        ("bill", by_reference["id"]),
        ("bill", by_amount["id"]),
    }
    reasons = {d["id"]: d["reason"] for d in found}
    assert "same reference" in reasons[by_reference["id"]]
    assert "within a week" in reasons[by_amount["id"]]


def test_bad_files_and_refusals(client: TestClient, stand_in: None) -> None:
    ada = register(client, "ada@example.com")
    _allow(client, ada)
    wrong_type = {**_document(_read()), "media_type": "application/zip"}
    assert (
        client.post(f"{AI}/documents/read", json=wrong_type, headers=ada.headers).status_code == 422
    )
    damaged = {**_document(_read()), "data": "not base64!"}
    assert client.post(f"{AI}/documents/read", json=damaged, headers=ada.headers).status_code == 422

    refused = client.post(f"{AI}/documents/read", json=_document("refuse"), headers=ada.headers)
    assert refused.status_code == 422
    assert "declined" in refused.json()["detail"]
    # The call that failed is on record too.
    run = client.get(f"{AI}/runs", headers=ada.headers).json()["items"][0]
    assert (run["status"], run["output"]) == ("refused", None)

    # Rubbish from the model never reaches the screen as data.
    rubbish = {
        "lines": [{"description": "", "quantity": "x", "unit_price": "-1"}, "nonsense"],
        "total": "lots",
    }
    proposal = client.post(f"{AI}/documents/read", json=_document(rubbish), headers=ada.headers)
    assert proposal.status_code == 200, proposal.text
    assert (proposal.json()["lines"], proposal.json()["total"]) == ([], None)


def test_accounts_and_bank_matches_are_suggested(client: TestClient, stand_in: None) -> None:
    ada = register(client, "ada@example.com")
    _allow(client, ada)
    codes = _codes(client, ada)
    suggested = client.post(
        f"{AI}/accounts/suggest",
        json={"side": "purchases", "descriptions": ["Office rent for March", "Mystery"]},
        headers=ada.headers,
    )
    assert suggested.status_code == 200, suggested.text
    assert [(s["index"], s["account_id"]) for s in suggested.json()["suggestions"]] == [
        (0, codes["6100"]),
        (1, None),
    ]

    bank = client.post(
        "/api/v1/banking/accounts",
        json={"name": "Main", "account_id": codes["1010"]},
        headers=ada.headers,
    ).json()
    entry = client.post(ENTRIES, json=_body(codes, "250", post=True), headers=ada.headers).json()
    lines_path = f"/api/v1/banking/accounts/{bank['id']}/statement-lines"
    added = client.post(
        lines_path,
        json={"line_date": str(TODAY), "description": "Card payment", "amount": "250"},
        headers=ada.headers,
    )
    assert added.status_code == 201, added.text
    line = client.get(lines_path, headers=ada.headers).json()["items"][0]
    suggestion = client.post(f"{AI}/bank-lines/{line['id']}/suggest", headers=ada.headers)
    assert suggestion.status_code == 200, suggestion.text
    assert suggestion.json()["action"] == "match"
    assert suggestion.json()["journal_line_id"] in {item["id"] for item in entry["lines"]}
    # The suggestion matched nothing by itself.
    assert client.get(lines_path, headers=ada.headers).json()["items"][0]["match"] is None


def test_a_company_connects_its_own_provider(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ada = register(client, "ada@example.com")
    eve = register(client, "eve@example.com", "Rival Ltd")
    connection = client.get(f"{AI}/connection", headers=ada.headers).json()
    assert (connection["source"], connection["provider"]) == ("none", None)
    assert [p["name"] for p in connection["providers"]] == [
        "anthropic",
        "openai",
        "gemini",
        "deepseek",
    ]

    # A provider other than Claude needs its model named, and every provider its key.
    assert (
        client.put(
            f"{AI}/connection",
            json={"provider": "openai", "api_key": "sk-test-12345678"},
            headers=ada.headers,
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"{AI}/connection",
            json={"provider": "gemini", "model": "some-model"},
            headers=ada.headers,
        ).status_code
        == 422
    )
    secret = "sk-test-abcdefgh9876"
    connected = client.put(
        f"{AI}/connection",
        json={"provider": "openai", "model": "some-model", "api_key": secret},
        headers=ada.headers,
    )
    assert connected.status_code == 200, connected.text
    assert connected.json() == {
        **connected.json(),
        "source": "company",
        "provider": "openai",
        "model": "some-model",
        "api_key_hint": "9876",
    }
    # The key is not in any answer, and not in the audit log.
    assert secret not in connected.text
    assert secret not in client.get(f"{AI}/connection", headers=ada.headers).text
    assert (
        secret
        not in client.get("/api/v1/organisations/current/audit-log", headers=ada.headers).text
    )
    # Another organisation has nothing connected.
    assert client.get(f"{AI}/connection", headers=eve.headers).json()["source"] == "none"

    # The model can change while the stored key is kept.
    kept = client.put(
        f"{AI}/connection", json={"provider": "openai", "model": "other-model"}, headers=ada.headers
    )
    assert (kept.json()["model"], kept.json()["api_key_hint"]) == ("other-model", "9876")

    sent: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    def post(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        sent.append((url, headers, body))
        content = json.dumps(
            {"suggestions": [{"index": 0, "account_code": "6200", "reason": "Power"}]}
        )
        return {
            "model": "other-model-v2",
            "choices": [{"finish_reason": "stop", "message": {"content": content}}],
            "usage": {"prompt_tokens": 40, "completion_tokens": 9},
        }

    monkeypatch.setattr(providers, "_post_json", post)
    tested = client.post(f"{AI}/connection/test", headers=ada.headers).json()
    assert tested == {"ok": True, "detail": "The provider answered.", "model": "other-model-v2"}
    url, headers, body = sent[0]
    assert url == "https://api.openai.com/v1/chat/completions"
    assert headers == {"Authorization": f"Bearer {secret}"}
    assert body["model"] == "other-model"
    assert body["response_format"]["json_schema"]["strict"] is True

    def fail(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        raise AIError("The AI provider did not accept the API key")

    monkeypatch.setattr(providers, "_post_json", fail)
    assert client.post(f"{AI}/connection/test", headers=ada.headers).json()["ok"] is False

    removed = client.delete(f"{AI}/connection", headers=ada.headers)
    assert removed.json()["source"] == "none"


def test_each_provider_is_asked_in_its_own_way(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[str, dict[str, str], dict[str, Any]]] = []
    answers: list[dict[str, Any]] = []

    def post(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        sent.append((url, headers, body))
        return answers.pop(0)

    monkeypatch.setattr(providers, "_post_json", post)
    pdf = FilePart("application/pdf", b"%PDF-1.7")
    picture = FilePart("image/png", b"png")

    # OpenAI: a picture as an image part, a PDF as a file part.
    openai = build_provider("openai", "m", "key-1")
    assert openai is not None
    answers.append({"choices": [{"finish_reason": "stop", "message": {"content": '{"a": 1}'}}]})
    assert openai.structured(
        "read_document", system="s", text="t", schema=SCHEMA, file=picture
    ).data == {"a": 1}
    assert sent[-1][2]["messages"][1]["content"][0]["type"] == "image_url"
    answers.append({"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]})
    openai.structured("read_document", system="s", text="t", schema=SCHEMA, file=pdf)
    assert sent[-1][2]["messages"][1]["content"][0]["type"] == "file"
    answers.append({"choices": [{"message": {"refusal": "No."}}]})
    with pytest.raises(AIError) as refused:
        openai.structured("suggest_accounts", system="s", text="t", schema=SCHEMA)
    assert refused.value.kind == "refused"

    # DeepSeek: text only, with the shape asked for in the question.
    deepseek = build_provider("deepseek", "m", "key-2")
    assert deepseek is not None
    answers.append({"choices": [{"finish_reason": "stop", "message": {"content": '{"b": 2}'}}]})
    assert deepseek.structured("suggest_accounts", system="s", text="t", schema=SCHEMA).data == {
        "b": 2
    }
    url, _, body = sent[-1]
    assert url == "https://api.deepseek.com/chat/completions"
    assert body["response_format"] == {"type": "json_object"}
    assert "JSON Schema" in body["messages"][1]["content"]
    with pytest.raises(AIError, match="cannot read files"):
        deepseek.structured("read_document", system="s", text="t", schema=SCHEMA, file=pdf)

    # Gemini: the key in a header, the file inline, the schema in the generation settings.
    gemini = build_provider("gemini", "gem-1.5", "key-3")
    assert gemini is not None
    answers.append(
        {
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"c": 3}'}]}}],
            "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 2},
        }
    )
    result = gemini.structured("read_document", system="s", text="t", schema=SCHEMA, file=pdf)
    assert (result.data, result.input_tokens, result.output_tokens) == ({"c": 3}, 7, 2)
    url, headers, body = sent[-1]
    assert url.endswith("/models/gem-1.5:generateContent")
    assert headers == {"x-goog-api-key": "key-3"}
    assert body["contents"][0]["parts"][0]["inline_data"]["mime_type"] == "application/pdf"
    assert body["generationConfig"]["responseJsonSchema"] == SCHEMA
    answers.append({"promptFeedback": {"blockReason": "SAFETY"}})
    with pytest.raises(AIError) as blocked:
        gemini.structured("suggest_accounts", system="s", text="t", schema=SCHEMA)
    assert blocked.value.kind == "refused"
    with pytest.raises(AIError, match="does not know this model"):
        providers.GeminiProvider("../evil", "k").structured(
            "suggest_accounts", system="s", text="t", schema=SCHEMA
        )

    # Without a key or a model there is no provider.
    assert build_provider("openai", "", "key") is None
    assert build_provider("gemini", "m", None) is None
    assert build_provider("unknown", "m", "key") is None


def test_claude_is_asked_through_its_sdk() -> None:
    calls: list[dict[str, Any]] = []

    def create(**kwargs: Any) -> Any:
        calls.append(kwargs)
        return SimpleNamespace(
            stop_reason=stop_reasons.pop(0),
            model="claude-opus-5-6",
            content=[
                SimpleNamespace(type="thinking"),
                SimpleNamespace(type="text", text='{"ok": true}'),
            ],
            usage=SimpleNamespace(input_tokens=12, output_tokens=3),
        )

    stop_reasons = ["end_turn", "refusal", "schema_enforcement_failed"]
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    claude = AnthropicProvider("claude-opus-5-6", client=client)
    result = claude.structured(
        "read_document",
        system="rules",
        text="read it",
        schema=SCHEMA,
        file=FilePart("application/pdf", b"%PDF"),
    )
    assert (result.data, result.input_tokens) == ({"ok": True}, 12)
    call = calls[0]
    assert call["model"] == "claude-opus-5-6"
    assert call["system"] == "rules"
    assert call["output_config"] == {"format": {"type": "json_schema", "schema": SCHEMA}}
    assert call["fallbacks"] == "default"
    # The document comes before the question, and no thinking or sampling setting is sent.
    assert [block["type"] for block in call["messages"][0]["content"]] == ["document", "text"]
    assert call["messages"][0]["content"][0]["source"]["media_type"] == "application/pdf"
    assert not {"thinking", "temperature", "top_p"} & set(call)

    with pytest.raises(AIError) as refused:
        claude.structured("suggest_accounts", system="s", text="t", schema=SCHEMA)
    assert refused.value.kind == "refused"
    with pytest.raises(AIError, match="no usable answer"):
        claude.structured("suggest_accounts", system="s", text="t", schema=SCHEMA)
