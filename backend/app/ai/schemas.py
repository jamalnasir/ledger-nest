from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.ledger.schemas import MoneyOut


class AiStatusOut(BaseModel):
    # A provider is connected: the company's own, or the server's.
    configured: bool
    # An admin has allowed AI features for the company being worked in.
    enabled: bool
    provider: str | None
    model: str | None


class ProviderOut(BaseModel):
    name: str
    label: str
    # The model used when none is named. None: a model has to be named.
    default_model: str | None
    # Whether it can read PDFs and pictures, which reading bills and receipts needs.
    reads_files: bool


class AiConnectionOut(BaseModel):
    """Where AI answers come from for this company. The key itself is never shown."""

    # company: connected here, with the company's own key. server: the provider the
    # server is set up with. none: nothing is connected.
    source: Literal["company", "server", "none"]
    provider: str | None
    model: str | None
    # The last characters of the company's key.
    api_key_hint: str | None
    providers: list[ProviderOut]


class AiConnectionIn(BaseModel):
    provider: Literal["anthropic", "openai", "gemini", "deepseek"]
    # Left empty, Claude uses its default model. The others need one named.
    model: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    # Left out when only the provider's model changes: the stored key is kept.
    api_key: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=500)]
        | None
    ) = None


class AiEnabledIn(BaseModel):
    enabled: bool


class AiTestOut(BaseModel):
    ok: bool
    # What the provider said went wrong, when it did.
    detail: str
    model: str | None


class DocumentIn(BaseModel):
    filename: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    # application/pdf, or a picture: image/png, image/jpeg, image/webp.
    media_type: str
    # The file, base64-encoded.
    data: Annotated[str, Field(min_length=1)]


class ProposedLineOut(BaseModel):
    description: str
    quantity: MoneyOut
    unit_price: MoneyOut
    # The account the model proposed, if the company has it and a line may use it.
    account_id: int | None
    tax_rate_id: int | None


class DuplicateOut(BaseModel):
    kind: Literal["bill", "expense"]
    id: int
    label: str
    # Why it looks like the same document.
    reason: str


class DocumentProposalOut(BaseModel):
    """What was read from a document. Nothing is saved: a person opens it as a draft bill
    or an expense, checks it, and saves it there.
    """

    run_id: int
    # A receipt that is already paid is an expense; anything still to pay is a bill.
    suggested_kind: Literal["bill", "expense"]
    vendor_id: int | None
    vendor_name: str | None
    document_number: str | None
    document_date: date | None
    due_date: date | None
    prices_include_tax: bool
    lines: list[ProposedLineOut]
    # As printed on the document, where it says.
    total: MoneyOut | None
    # Things to look at before saving: a currency that is not the company's, totals that
    # do not add up, something the model could not place.
    warnings: list[str]
    possible_duplicates: list[DuplicateOut]


class AccountSuggestionsIn(BaseModel):
    side: Literal["sales", "purchases"]
    descriptions: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]] = (
        Field(min_length=1, max_length=50)
    )


class AccountSuggestionOut(BaseModel):
    index: int
    account_id: int | None
    reason: str


class AccountSuggestionsOut(BaseModel):
    run_id: int
    suggestions: list[AccountSuggestionOut]


class BankSuggestionOut(BaseModel):
    run_id: int
    # match: pair the statement line with `journal_line_id`. new_entry: post an entry to
    # `account_id`. none: the model found nothing it would propose.
    action: Literal["match", "new_entry", "none"]
    journal_line_id: int | None
    account_id: int | None
    reason: str


class AiRunOut(BaseModel):
    id: int
    task: str
    status: str
    provider: str
    model: str
    user_email: str | None
    subject: str | None
    error: str | None
    input_tokens: int
    output_tokens: int
    created_at: datetime
    output: dict[str, Any] | None


class AiRunPageOut(BaseModel):
    items: list[AiRunOut]
    total: int
