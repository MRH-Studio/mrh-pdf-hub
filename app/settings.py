from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator


DEFAULT_TIMEZONE = "Asia/Kolkata"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Limits(Model):
    daily: int = Field(ge=1, le=10000)
    mb: int = Field(ge=1, le=200)
    pages: int = Field(ge=1, le=2000)
    concurrent: int = Field(ge=1, le=20)
    minutes: int = Field(ge=1, le=1440)
    files: int = Field(ge=2, le=50)
    aggregate_mb: int = Field(ge=1, le=500)
    storage_mb: int = Field(ge=1, le=5000)
    ai: int = Field(ge=0, le=500)
    batch: int = Field(ge=0, le=20)


class Discount(Model):
    enabled: bool = False
    kind: Literal["percent", "paise"] = "percent"
    value: int = Field(default=0, ge=0, le=10000000)
    start: datetime | None = None
    end: datetime | None = None


class Price(Model):
    paise: int = Field(gt=0, le=10000000)
    description: str = Field(max_length=240)
    enabled: bool = True
    discount: Discount = Field(default_factory=Discount)

    @model_validator(mode="after")
    def valid(self):
        d = self.discount
        if d.value > (100 if d.kind == "percent" else self.paise):
            raise ValueError("Discount exceeds the price")
        if any(t and not t.tzinfo for t in (d.start, d.end)) or (
            d.start and d.end and d.start >= d.end
        ):
            raise ValueError("Discount dates require an ordered interval with timezone")
        return self


class QueueWeights(Model):
    guest: int = Field(default=1, ge=1, le=8)
    free: int = Field(default=2, ge=1, le=8)
    premium: int = Field(default=3, ge=1, le=8)


class Site(Model):
    queue_weights: QueueWeights = Field(default_factory=QueueWeights)
    monthly: Price = Field(
        default_factory=lambda: Price(
            paise=9900, description="All 44 tools, billed monthly."
        )
    )
    yearly: Price = Field(
        default_factory=lambda: Price(
            paise=99900, description="All 44 tools, billed yearly."
        )
    )
    guest: Limits = Limits(
        daily=2,
        mb=5,
        pages=20,
        concurrent=1,
        minutes=15,
        files=5,
        aggregate_mb=15,
        storage_mb=50,
        ai=0,
        batch=0,
    )
    free: Limits = Limits(
        daily=10,
        mb=20,
        pages=200,
        concurrent=1,
        minutes=120,
        files=5,
        aggregate_mb=60,
        storage_mb=300,
        ai=0,
        batch=0,
    )
    premium: Limits = Limits(
        daily=100,
        mb=30,
        pages=500,
        concurrent=3,
        minutes=120,
        files=20,
        aggregate_mb=180,
        storage_mb=1000,
        ai=50,
        batch=20,
    )
    trials: int = Field(default=2, ge=0, le=50)
    reset_timezone: str = DEFAULT_TIMEZONE
    application_timezone: str = DEFAULT_TIMEZONE
    checkout_confirmed: bool = False
    upi_id: str = Field(default="", max_length=150)
    recipient: str = Field(default="", max_length=150)
    maintenance: bool = False
    maintenance_message: str = Field(
        default="We are performing maintenance. Please return shortly.", max_length=300
    )
    announcement: str = Field(default="", max_length=300)
    announcement_active: bool = True
    ai_enabled: bool = False
    ai_model: str = Field(default="", max_length=160)
    ai_tokens: int = Field(default=1800, ge=128, le=8192)
    ai_global_daily: int = Field(default=100, ge=1, le=10000)
    ai_global_monthly: int = Field(default=2500, ge=1, le=500000)
    ai_input_paise_per_million: int | None = Field(default=None, ge=0, le=10000000)
    ai_output_paise_per_million: int | None = Field(default=None, ge=0, le=10000000)
    support_daily: int = Field(default=10, ge=0, le=100)
    faq: str = Field(
        default="MRH PDF Hub is a product of MRHStudio. Upload a supported file and choose a tool. Payment approvals require manual bank verification.",
        max_length=12000,
    )
    guest_log_days: int = Field(default=7, ge=1, le=90)
    audit_days: int = Field(default=180, ge=7, le=730)
    policies: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_site(self):
        try:
            ZoneInfo(self.reset_timezone)
        except (KeyError, ValueError):
            raise ValueError("Choose a valid IANA reset timezone.")
        try:
            ZoneInfo(self.application_timezone)
        except (KeyError, ValueError):
            raise ValueError("Choose a valid IANA application timezone.")
        if self.checkout_confirmed and ("@" not in self.upi_id or not self.recipient):
            raise ValueError("Set the recipient and UPI ID first")
        if self.guest.ai or self.free.ai or self.guest.batch or self.free.batch:
            raise ValueError("Document AI and batch processing require Premium")
        return self


def quote(plan, date):
    discount = plan.get("discount", {})
    amount = plan["paise"]
    value = 0
    if (
        discount.get("enabled")
        and (not discount.get("start") or date >= discount["start"])
        and (not discount.get("end") or date < discount["end"])
    ):
        value = (
            discount["value"]
            if discount["kind"] == "paise"
            else amount * discount["value"] // 100
        )
    return {
        "base": amount,
        "discount": value,
        "payable": amount - value,
        "currency": "INR",
    }
