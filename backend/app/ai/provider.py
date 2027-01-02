"""The one place that talks to an AI model.

Features call `structured()` with a task, what to read and the shape of the answer, and
get back data in that shape. Which company's model answers is a setting: Claude, OpenAI,
Gemini and DeepSeek each have a class here, and another provider is one more class.

Nothing in this module decides anything: it returns proposals, which the rest of the
application checks against the company's own records before showing them to a person.
"""

import base64
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import anthropic

Task = Literal["read_document", "suggest_accounts", "suggest_bank_match", "assistant"]


@dataclass(frozen=True)
class FilePart:
    """A document or a picture for the model to read."""

    media_type: str
    data: bytes


@dataclass(frozen=True)
class AIResult:
    data: dict[str, Any]
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


class AIError(Exception):
    """The model gave nothing usable. `kind` says whether it declined or something broke."""

    def __init__(self, message: str, kind: Literal["refused", "failed"] = "failed") -> None:
        super().__init__(message)
        self.kind = kind


class AIProvider(Protocol):
    name: str
    model: str

    def structured(
        self,
        task: Task,
        *,
        system: str,
        text: str,
        schema: dict[str, Any],
        file: FilePart | None = None,
    ) -> AIResult: ...


IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
DOCUMENT_TYPES = {"application/pdf"}

# The providers a company can connect, with what each is called on screen.
PROVIDERS: dict[str, str] = {
    "anthropic": "Claude (Anthropic)",
    "openai": "OpenAI",
    "gemini": "Gemini (Google)",
    "deepseek": "DeepSeek",
}
# Used when no model is named. Only Claude has one: the others' model names are theirs
# to choose and change, so they are typed in when the provider is connected.
DEFAULT_MODELS: dict[str, str] = {"anthropic": "claude-opus-5-6"}


def _parse(answer: object) -> dict[str, Any]:
    try:
        data = json.loads(answer) if isinstance(answer, str) else None
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        raise AIError("The AI model's answer could not be read")
    return data


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _data_url(file: FilePart) -> str:
    return f"data:{file.media_type};base64,{base64.standard_b64encode(file.data).decode()}"


def _post_json(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    """Sends one request to a provider's fixed address and returns its JSON answer."""
    request = urllib.request.Request(  # noqa: S310 - the addresses are constants in this file
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:  # noqa: S310
            answer = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise AIError("The AI provider did not accept the API key") from exc
        if exc.code == 404:
            raise AIError("The AI provider does not know this model") from exc
        if exc.code == 429:
            raise AIError("The AI provider is busy, or the account is out of credit") from exc
        raise AIError(f"The AI provider answered with an error ({exc.code})") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise AIError("The AI provider could not be reached") from exc
    except json.JSONDecodeError as exc:
        raise AIError("The AI provider's answer could not be read") from exc
    if not isinstance(answer, dict):
        raise AIError("The AI provider's answer could not be read")
    return answer


class AnthropicProvider:
    """Claude, through Anthropic's own SDK. Without a key of the company's, the SDK takes
    the server's from the environment (`ANTHROPIC_API_KEY`).
    """

    name = "anthropic"

    def __init__(self, model: str, api_key: str | None = None, client: Any | None = None) -> None:
        self.model = model
        self._client = client or (
            anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        )

    def structured(
        self,
        task: Task,
        *,
        system: str,
        text: str,
        schema: dict[str, Any],
        file: FilePart | None = None,
    ) -> AIResult:
        content: list[dict[str, Any]] = []
        if file is not None:
            # The file goes before the question about it.
            kind = "image" if file.media_type in IMAGE_TYPES else "document"
            content.append(
                {
                    "type": kind,
                    "source": {
                        "type": "base64",
                        "media_type": file.media_type,
                        "data": base64.standard_b64encode(file.data).decode(),
                    },
                }
            )
        content.append({"type": "text", "text": text})
        messages: Any = [{"role": "user", "content": content}]
        # The answer must match the schema, so it can be checked and used as data.
        output_config: Any = {"format": {"type": "json_schema", "schema": schema}}
        try:
            response = self._client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=messages,
                output_config=output_config,
                # If the model declines on a safety check, another model gets the same
                # request inside the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as exc:
            raise AIError("The AI provider did not accept the API key") from exc
        except anthropic.PermissionDeniedError as exc:
            raise AIError("The API key may not use this model") from exc
        except anthropic.NotFoundError as exc:
            raise AIError("The AI provider does not know this model") from exc
        except anthropic.RateLimitError as exc:
            raise AIError("The AI provider is busy. Try again in a minute.") from exc
        except anthropic.APIStatusError as exc:
            raise AIError(f"The AI provider answered with an error ({exc.status_code})") from exc
        except anthropic.APIConnectionError as exc:
            raise AIError("The AI provider could not be reached") from exc

        if response.stop_reason == "refusal":
            raise AIError("The AI model declined to read this", kind="refused")
        if response.stop_reason != "end_turn":
            # Cut off, or the answer never matched the schema: nothing of it is used.
            raise AIError(f"The AI model gave no usable answer ({response.stop_reason})")
        answer = next(
            (getattr(b, "text", None) for b in reversed(response.content) if b.type == "text"),
            None,
        )
        return AIResult(
            data=_parse(answer),
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )


class OpenAIProvider:
    """OpenAI's chat completions API, with the answer held to the schema."""

    name = "openai"
    url = "https://api.openai.com/v1/chat/completions"
    # The answer is enforced against the schema by the provider.
    enforces_schema = True
    reads_files = True

    def __init__(self, model: str, api_key: str) -> None:
        self.model = model
        self._api_key = api_key

    def _user_content(self, text: str, file: FilePart | None) -> Any:
        if file is None:
            return text
        if not self.reads_files:
            raise AIError(
                f"{PROVIDERS[self.name]} cannot read files here. Connect another provider "
                "to read bills and receipts."
            )
        if file.media_type in IMAGE_TYPES:
            part: dict[str, Any] = {"type": "image_url", "image_url": {"url": _data_url(file)}}
        else:
            part = {
                "type": "file",
                "file": {"filename": "document.pdf", "file_data": _data_url(file)},
            }
        return [part, {"type": "text", "text": text}]

    def structured(
        self,
        task: Task,
        *,
        system: str,
        text: str,
        schema: dict[str, Any],
        file: FilePart | None = None,
    ) -> AIResult:
        if self.enforces_schema:
            response_format: dict[str, Any] = {
                "type": "json_schema",
                "json_schema": {"name": task, "strict": True, "schema": schema},
            }
        else:
            # Only "some JSON object" can be asked for, so the shape goes in the question
            # and the application checks what comes back.
            response_format = {"type": "json_object"}
            text += "\n\nAnswer with one JSON object that follows this JSON Schema:\n" + json.dumps(
                schema
            )
        answer = _post_json(
            self.url,
            {"Authorization": f"Bearer {self._api_key}"},
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": self._user_content(text, file)},
                ],
                "response_format": response_format,
            },
        )
        choices = answer.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else {}
        message = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(message, dict):
            raise AIError("The AI model gave no usable answer")
        if message.get("refusal"):
            raise AIError("The AI model declined to read this", kind="refused")
        if choice.get("finish_reason") not in ("stop", None):
            raise AIError(f"The AI model gave no usable answer ({choice.get('finish_reason')})")
        usage = _dict(answer.get("usage"))
        return AIResult(
            data=_parse(message.get("content")),
            model=str(answer.get("model") or self.model),
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )


class DeepSeekProvider(OpenAIProvider):
    """DeepSeek speaks the same protocol as OpenAI, for text only, and returns JSON
    without holding it to a schema.
    """

    name = "deepseek"
    url = "https://api.deepseek.com/chat/completions"
    enforces_schema = False
    reads_files = False


class GeminiProvider:
    """Google's Gemini API."""

    name = "gemini"

    def __init__(self, model: str, api_key: str) -> None:
        self.model = model
        self._api_key = api_key

    def structured(
        self,
        task: Task,
        *,
        system: str,
        text: str,
        schema: dict[str, Any],
        file: FilePart | None = None,
    ) -> AIResult:
        parts: list[dict[str, Any]] = []
        if file is not None:
            parts.append(
                {
                    "inline_data": {
                        "mime_type": file.media_type,
                        "data": base64.standard_b64encode(file.data).decode(),
                    }
                }
            )
        parts.append({"text": text})
        # The model's name goes in the address, so only a plain name is let through.
        if not self.model.replace("-", "").replace(".", "").replace("_", "").isalnum():
            raise AIError("The AI provider does not know this model")
        answer = _post_json(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            {"x-goog-api-key": self._api_key},
            {
                "system_instruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseJsonSchema": schema,
                },
            },
        )
        feedback = answer.get("promptFeedback")
        if isinstance(feedback, dict) and feedback.get("blockReason"):
            raise AIError("The AI model declined to read this", kind="refused")
        candidates = answer.get("candidates")
        candidate = candidates[0] if isinstance(candidates, list) and candidates else {}
        reason = candidate.get("finishReason") if isinstance(candidate, dict) else None
        if reason in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"):
            raise AIError("The AI model declined to read this", kind="refused")
        content = candidate.get("content") if isinstance(candidate, dict) else None
        found = content.get("parts") if isinstance(content, dict) else None
        texts = (
            [p.get("text") for p in found if isinstance(p, dict)] if isinstance(found, list) else []
        )
        if reason not in ("STOP", None) or not texts:
            raise AIError(f"The AI model gave no usable answer ({reason or 'empty'})")
        usage = _dict(answer.get("usageMetadata"))
        return AIResult(
            data=_parse("".join(t for t in texts if isinstance(t, str))),
            model=str(answer.get("modelVersion") or self.model),
            input_tokens=int(usage.get("promptTokenCount") or 0),
            output_tokens=int(usage.get("candidatesTokenCount") or 0),
        )


class FakeProvider:
    """A stand-in that calls nobody, for tests and for trying the screens without a key.

    A "document" that is itself JSON is returned as what was read from it, so a test says
    exactly what the model found. Anything else gives a fixed sample.
    """

    name = "fake"
    model = "stand-in"

    def structured(
        self,
        task: Task,
        *,
        system: str,
        text: str,
        schema: dict[str, Any],
        file: FilePart | None = None,
    ) -> AIResult:
        if file is not None and file.data.strip() == b"refuse":
            raise AIError("The AI model declined to read this", kind="refused")
        if task == "read_document":
            try:
                data = json.loads(file.data) if file else None
            except ValueError:
                data = None
            if not isinstance(data, dict):
                data = {
                    "document_type": "receipt",
                    "vendor_name": "Sample Stationers",
                    "vendor_tax_number": None,
                    "document_number": "R-1001",
                    "document_date": None,
                    "due_date": None,
                    "currency": None,
                    "prices_include_tax": True,
                    "paid": True,
                    "lines": [
                        {
                            "description": "Printer paper",
                            "quantity": "2",
                            "unit_price": "12.50",
                            "account_code": "6300",
                            "tax_rate_id": None,
                            "tax_percent": None,
                        }
                    ],
                    "subtotal": "25.00",
                    "tax_total": "0",
                    "total": "25.00",
                    "notes": None,
                }
            return AIResult(data=data, model=self.model, input_tokens=100, output_tokens=50)
        # The other tasks carry their facts in `text` as JSON; answer from those alone.
        facts = json.loads(text[text.index("{") :])
        if task == "assistant":
            asked = json.loads(text)
            known = asked["figures"]
            return AIResult(
                data={
                    "answer": f"{known['company']} has {known['currency']} {known['cash_in_bank']} "
                    f"in the bank and has made {known['profit_this_year']} this year. "
                    f"You asked: {asked['question']}",
                    "figures_used": ["cash_in_bank", "profit_this_year"],
                },
                model=self.model,
                input_tokens=200,
                output_tokens=40,
            )
        if task == "suggest_accounts":
            accounts = facts["accounts"]
            suggestions = []
            for index, description in enumerate(facts["descriptions"]):
                words = {word.lower() for word in description.split() if len(word) > 3}
                match = next(
                    (a for a in accounts if words & {w.lower() for w in a["name"].split()}), None
                )
                suggestions.append(
                    {
                        "index": index,
                        "account_code": match["code"] if match else None,
                        "reason": f"The name matches {match['name']}"
                        if match
                        else "No clear match",
                    }
                )
            return AIResult(data={"suggestions": suggestions}, model=self.model)
        candidates = facts["candidates"]
        if candidates:
            data = {
                "action": "match",
                "journal_line_id": candidates[0]["journal_line_id"],
                "account_code": None,
                "reason": "Same amount, and the closest date",
            }
        else:
            data = {
                "action": "none",
                "journal_line_id": None,
                "account_code": None,
                "reason": "Nothing in the books has this amount",
            }
        return AIResult(data=data, model=self.model)


def build_provider(name: str, model: str, api_key: str | None) -> AIProvider | None:
    """The provider with this name, or None when it is not one of them or lacks its key."""
    if name == "fake":
        return FakeProvider()
    if name == "anthropic":
        return AnthropicProvider(model or DEFAULT_MODELS["anthropic"], api_key)
    if not api_key or not model:
        return None
    if name == "openai":
        return OpenAIProvider(model, api_key)
    if name == "deepseek":
        return DeepSeekProvider(model, api_key)
    if name == "gemini":
        return GeminiProvider(model, api_key)
    return None
