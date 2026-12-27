import os
import re
from datetime import timedelta
from zoneinfo import ZoneInfo
from typing import Literal

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from PIL import Image
from pydantic import Field
from pymongo.errors import DuplicateKeyError

from .identity import admin, mail, user_required
from .settings import Model, quote
from .store import audit, check, clean, config, db, now, private_path, transaction, uid

router = APIRouter(prefix="/api")


class PlanChoice(Model):
    plan: Literal["monthly", "yearly"]


def plans():
    cfg = config()
    return {
        "plans": [
            {
                "id": "free",
                "name": "Free",
                "base": 0,
                "discount": 0,
                "payable": 0,
                "currency": "INR",
                "enabled": True,
                "description": "14 essential PDF tools.",
                "limits": cfg["free"],
            }
        ]
        + [
            {
                "id": p,
                "name": "Premium " + p.title(),
                "enabled": cfg[p]["enabled"],
                "description": cfg[p]["description"],
                "limits": cfg["premium"],
                **quote(cfg[p], now()),
            }
            for p in ("monthly", "yearly")
        ],
        "checkout": bool(cfg["checkout_confirmed"] and cfg.get("qr")),
        "trials": cfg["trials"],
    }


@router.get("/plans")
def list_plans():
    return plans()


class ManualUPI:
    def snapshot(self, plan, cfg):
        check(
            cfg["checkout_confirmed"]
            and cfg.get("qr")
            and cfg["recipient"]
            and cfg["upi_id"],
            "Checkout opens after MRHStudio confirms its prices and payment QR.",
            503,
        )
        check(cfg[plan]["enabled"], "This plan is currently unavailable.", 409)
        amount = quote(cfg[plan], now())
        check(
            amount["payable"] > 0,
            "This offer cannot be purchased using manual UPI.",
            409,
        )
        return {
            "provider": "manual-upi",
            "plan": plan,
            "description": cfg[plan]["description"],
            "limits_snapshot": cfg["premium"],
            **amount,
            "upi_id": cfg["upi_id"],
            "recipient": cfg["recipient"],
            "qr": cfg["qr"],
        }


PROVIDERS = {"manual-upi": ManualUPI()}


@router.post("/orders", status_code=201)
def new_order(data: PlanChoice, request: Request):
    user = user_required(request)
    from .identity import limit

    limit("checkout:" + user["_id"], 12, 3600)
    record = PROVIDERS["manual-upi"].snapshot(data.plan, config())
    identifier = uid()
    db.orders.insert_one(
        {
            "_id": identifier,
            "owner": user["_id"],
            "created": now(),
            "expires": now() + timedelta(minutes=45),
            "status": "Awaiting Payment",
            **record,
        }
    )
    return {"id": identifier}


def order_row(identifier, request):
    user = user_required(request)
    row = db.orders.find_one({"_id": identifier, "owner": user["_id"]})
    check(row, "Order not found.", 404)
    if row["status"] == "Awaiting Payment" and row["expires"] <= now():
        db.orders.update_one(
            {"_id": identifier, "status": "Awaiting Payment"},
            {"$set": {"status": "Expired"}},
        )
        row["status"] = "Expired"
    return row


@router.get("/orders/{identifier}")
def view_order(identifier: str, request: Request):
    return clean(
        order_row(identifier, request),
        "_id status plan description base discount payable currency recipient upi_id created expires reason approved utr",
    )


@router.get("/orders/{identifier}/qr")
def order_qr(identifier: str, request: Request):
    return FileResponse(
        private_path(order_row(identifier, request)["qr"]), media_type="image/png"
    )


def save_image(upload, relative):
    from .engine import verified_image

    check(
        upload.size and upload.size <= 5000000,
        "Choose a JPG, WebP or PNG up to 5 MB.",
        413,
    )
    path = private_path(relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    source = path.with_suffix(".upload")
    try:
        with source.open("xb") as out:
            while block := upload.file.read(65536):
                out.write(block)
        verified_image(source).save(path, "PNG")
        check(path.stat().st_size <= 12000000, "Image dimensions are too large.", 413)
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError, HTTPException):
        path.unlink(missing_ok=True)
        check(False, "Invalid or oversized payment image.", 422)
    finally:
        source.unlink(missing_ok=True)
    return relative


@router.post("/orders/{identifier}/proof")
def proof(
    identifier: str,
    request: Request,
    screenshot: UploadFile,
    utr: str = Form(...),
):
    row = order_row(identifier, request)
    reference = utr.strip().upper()
    check(
        re.fullmatch("[A-Z0-9]{8,35}", reference),
        "Enter a valid UTR or transaction reference.",
    )
    check(
        row["status"] == "Awaiting Payment",
        "This order cannot accept a submission.",
        409,
    )
    relative = save_image(
        screenshot, f"Payments/{row['owner']}/payment-proofs/{identifier}/{uid()}.png"
    )
    user = user_required(request)

    def apply(s):
        update = db.orders.update_one(
            {
                "_id": identifier,
                "status": "Awaiting Payment",
                "expires": {"$gt": now()},
            },
            {
                "$set": {
                    "status": "Pending Verification",
                    "utr": reference,
                    "proof": relative,
                    "submitted": now(),
                }
            },
            session=s,
        )
        check(
            update.modified_count,
            "This payment order has expired or was submitted.",
            409,
        )
        mail(
            user["email"],
            "Payment submitted",
            f"Order {identifier} is pending manual verification.",
            s,
        )
        mail(
            os.getenv("OWNER_EMAIL"),
            "UPI payment awaiting review",
            f"Order {identifier} is ready for bank verification.",
            s,
        )

    try:
        transaction(apply)
    except DuplicateKeyError:
        private_path(relative).unlink(missing_ok=True)
        check(False, "That transaction reference has already been submitted.", 409)
    except Exception:
        if not db.orders.find_one({"_id": identifier, "proof": relative}):
            private_path(relative).unlink(missing_ok=True)
        raise
    return {"message": "Payment submitted for manual verification."}


class Review(Model):
    action: Literal["review", "approve", "reject", "refund"]
    reason: str = Field(min_length=3, max_length=1000)
    bank_verified: bool = False
    bank_amount_paise: int = Field(default=0, ge=0)
    bank_utr: str = Field(default="", max_length=50)
    bank_recipient: str = Field(default="", max_length=150)


@router.post("/admin/orders/{identifier}/review")
def review(identifier: str, data: Review, request: Request):
    actor = admin(request)

    def apply(s):
        row = db.orders.find_one({"_id": identifier}, session=s)
        check(row, "Unknown order.", 404)
        if row["status"] == "Approved" and data.action == "approve":
            return {"message": "Payment previously approved."}
        previous = row["status"]
        allowed = (
            ("Approved",)
            if data.action == "refund"
            else ("Pending Verification", "Under Review")
        )
        check(previous in allowed, "Invalid payment state transition.", 409)
        status = {
            "approve": "Approved",
            "reject": "Rejected",
            "review": "Under Review",
            "refund": "Refunded",
        }[data.action]
        update = {"status": status, "reason": data.reason}
        if data.action == "approve":
            check(
                row.get("proof")
                and data.bank_verified
                and data.bank_amount_paise == row["payable"]
                and data.bank_utr.strip().upper() == row["utr"]
                and data.bank_recipient.casefold() == row["upi_id"].casefold(),
                "Verify the received bank amount, recipient and UTR.",
            )
            user = db.users.find_one({"_id": row["owner"]}, session=s)
            check(user, "This account is unavailable.", 409)
            at = now()
            start = max(at, user.get("expires", at))
            end = start + (
                relativedelta(months=1)
                if row["plan"] == "monthly"
                else relativedelta(years=1)
            )
            update.update(
                approved=at, period_start=start, period_end=end, reviewer=actor
            )
            db.subscriptions.insert_one(
                {
                    "_id": identifier,
                    "owner": user["_id"],
                    "plan": row["plan"],
                    "start": start,
                    "end": end,
                    "approved": at,
                },
                session=s,
            )
            db.users.update_one(
                {"_id": user["_id"]},
                {"$set": {"plan": row["plan"], "activated": at, "expires": end}},
                session=s,
            )
        if data.action == "refund":
            check(data.bank_verified, "Confirm that the bank refund was completed.")
            db.refunds.insert_one(
                {
                    "_id": identifier,
                    "at": now(),
                    "reason": data.reason,
                    "owner": row["owner"],
                    "paise": row["payable"],
                },
                session=s,
            )
        db.orders.update_one(
            {"_id": identifier, "status": previous}, {"$set": update}, session=s
        )
        audit(
            "Payment " + status,
            actor,
            {"order": identifier, "previous": previous, "reason": data.reason},
            s,
        )
        user = db.users.find_one({"_id": row["owner"]}, session=s)
        if user:
            mail(
                user["email"],
                "Payment update Â· " + status,
                f"Order {identifier}: {status}. {data.reason}",
                s,
            )
        return {"message": status}

    return transaction(apply)


@router.get("/admin/orders/{identifier}/proof")
def view_proof(identifier: str, request: Request):
    admin(request)
    row = db.orders.find_one({"_id": identifier})
    check(row and row.get("proof"), "Proof not found.", 404)
    return FileResponse(private_path(row["proof"]), media_type="image/png")


@router.get("/admin/payment-qr")
def configured_qr(request: Request):
    admin(request)
    path = config().get("qr")
    check(path, "Upload a payment QR first.", 404)
    return FileResponse(private_path(path), media_type="image/png")


@router.post("/admin/payment-qr")
def upload_qr(request: Request, image: UploadFile):
    actor = admin(request)
    path = save_image(image, "Payments/payment-qr/" + uid() + ".png")

    def apply(s):
        previous = db.settings.find_one({"_id": "site"}, {"revision": 1}, session=s)
        current = previous.get("revision", 0)
        expected = request.headers.get("if-match")
        check(expected is None or expected == str(current), "Settings changed. Reload before saving.", 409)
        db.settings.update_one(
            {"_id": "site"},
            {"$set": {"qr": path, "checkout_confirmed": False}, "$inc": {"revision": 1}},
            session=s,
        )
        audit("Payment QR replaced", actor, session=s)
        return current + 1

    try:
        revision = transaction(apply)
    except HTTPException:
        private_path(path).unlink(missing_ok=True)
        raise
    return {"revision": revision, "message": "QR saved. Review prices and confirm checkout in Settings."}


@router.get("/orders/{identifier}/receipt")
def receipt(identifier: str, request: Request):
    from reportlab.pdfgen.canvas import Canvas

    row = order_row(identifier, request)
    check(
        row["status"] in ("Approved", "Refunded"),
        "A verified payment is required.",
        409,
    )
    file = private_path(f"Receipts/{row['owner']}/{identifier}.pdf")
    file.parent.mkdir(exist_ok=True, parents=True)
    if not file.exists():
        temp = file.with_suffix("." + uid() + ".tmp")
        zone = ZoneInfo(config()["application_timezone"])
        c = Canvas(str(temp))
        c.setTitle("MRH PDF Hub payment receipt")
        c.setFont("Helvetica-Bold", 22)
        c.drawString(52, 765, "MRH PDF Hub")
        c.setFont("Helvetica", 12)
        for i, line in enumerate(
            [
                "MRHStudio | Verified payment receipt",
                "Order " + identifier,
                "Premium " + row["plan"],
                "Paid INR %.2f" % (row["payable"] / 100),
                "UTR " + row["utr"],
                "Recipient " + row["recipient"],
                "Verified " + row["approved"].astimezone(zone).date().isoformat(),
                "Period "
                + row["period_start"].astimezone(zone).date().isoformat()
                + " to "
                + row["period_end"].astimezone(zone).date().isoformat(),
            ]
        ):
            c.drawString(52, 720 - i * 26, line)
        c.save()
        temp.replace(file)
    return FileResponse(file, filename="MRH-receipt-" + identifier + ".pdf")
