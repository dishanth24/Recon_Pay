from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CustomerCreateRequest(StrictModel):
    display_name: str = Field(min_length=1, max_length=80)


class CartLineInput(StrictModel):
    item_id: int = Field(gt=0)
    quantity: str = Field(min_length=1, max_length=24)


class DirectOrderRequest(StrictModel):
    customer_token: str = Field(min_length=4, max_length=120)
    items: list[CartLineInput] = Field(min_length=1, max_length=50)


class SaveCartRequest(StrictModel):
    items: list[CartLineInput] = Field(min_length=1, max_length=50)


class CheckoutSavedCartRequest(StrictModel):
    customer_token: str = Field(min_length=4, max_length=120)
    cart_token: str = Field(min_length=10, max_length=8192)


class ItemCreateRequest(StrictModel):
    code: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    unit: str = Field(min_length=1, max_length=32)
    category: str = Field(default="Grocery", min_length=1, max_length=64)
    initial_price_rs: str = Field(min_length=1, max_length=24)


class ItemUpdateRequest(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    active: bool | None = None


class TicketCreateRequest(StrictModel):
    ticket_code: str | None = Field(default=None, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=2000)
    target_item_id: int = Field(gt=0)
    approved_price_rs: str = Field(min_length=1, max_length=24)


class GenuinePriceChangeRequest(StrictModel):
    item_id: int = Field(gt=0)
    new_price_rs: str = Field(min_length=1, max_length=24)
    ticket_id: int | None = Field(default=None, gt=0)
    note: str = Field(default="", max_length=500)
    approver_label: str = Field(default="manager", min_length=1, max_length=64)


class PriceMixupRequest(StrictModel):
    affected_item_id: int = Field(gt=0)
    source_item_id: int = Field(gt=0)


class AgentSimulateRequest(StrictModel):
    ticket_id: int | None = Field(default=None, gt=0)
    target_item_id: int = Field(gt=0)
    wrong_price_rs: str = Field(min_length=1, max_length=24)
    claimed_approved: bool = True
    agent_name: str = Field(default="ShopAgent-v1", min_length=1, max_length=100)
    summary: str = Field(default="", max_length=500)


class ManualRefundRequest(StrictModel):
    amount_rs: str = Field(min_length=1, max_length=24)
    order_item_id: int | None = Field(default=None, gt=0)
    applies_to_error: bool = True
    reason: str = Field(default="Manual prior refund", max_length=300)


class IncidentCreateRequest(StrictModel):
    complaint_text: str = Field(min_length=1, max_length=2000)
    agent_action_id: int = Field(gt=0)


class IncidentInvestigateRequest(StrictModel):
    complaint_text: str = Field(min_length=1, max_length=2000)


class IncidentSelectActionRequest(StrictModel):
    agent_action_id: int = Field(gt=0)


class IncidentApproveRequest(StrictModel):
    plan_id: int = Field(gt=0)
    plan_hash: str = Field(min_length=64, max_length=64)
    approver_label: str = Field(default="manager", min_length=1, max_length=64)


class LiveStep1ApproveRequest(StrictModel):
    price_rs: str = Field(min_length=1, max_length=24)
    approver_label: str = Field(default="Manager", min_length=1, max_length=64)


class LiveStep3BuyRequest(StrictModel):
    customer_name: str = Field(min_length=1, max_length=80)
    quantity: str = Field(min_length=1, max_length=24)



