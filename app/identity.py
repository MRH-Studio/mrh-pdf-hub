import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import threading
from datetime import timedelta
from zoneinfo import ZoneInfo
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet
from fastapi import APIRouter, Request, Response
from pydantic import Field
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from .settings import Model
from .store import ORIGIN, audit, check, config, db, digest, now, transaction, uid

router = APIRouter(prefix="/api")
hasher = PasswordHasher()
# Serialize the memory-hard operations on the small host without changing Argon2 parameters.
hash_lock = threading.Lock()


def hash_password(password):
    with hash_lock:
        return hasher.hash(password)


DUMMY = hash_password(secrets.token_urlsafe(32))
COOKIE = "mrh_session"


def cipher():
    key = os.getenv("DATA_KEY", "")
    check(key, "Server encryption key needs configuration.", 503)
    return Fernet(key.encode())


def seal(data):
    return cipher().encrypt(json.dumps(data).encode()).decode()


def unseal(token):
    return json.loads(cipher().decrypt(token.encode()))


def ip_id(request):
    address = request.client.host if request.client else "local"
    if os.getenv("TRUST_TUNNEL_CLIENT_IP") == "1" and request.headers.get(
        "x-mrh-client-ip"
    ):
        try:
            if address in socket.gethostbyname_ex("proxy")[2]:
                address = str(ipaddress.ip_address(request.headers["x-mrh-client-ip"]))
        except (OSError, ValueError):
            pass
    secret = os.getenv("DATA_KEY")
    check(secret, "Server encryption key needs configuration.", 503)
    return hmac.new(
        secret.encode(), ("guest-ip:" + address).encode(), hashlib.sha256
    ).hexdigest()


def limit(key, maximum, seconds, session=None):
    bucket = int(now().timestamp()) // seconds
    row = db.rates.find_one_and_update(
        {"_id": key + ":" + str(bucket)},
        {
            "$inc": {"count": 1},
            "$setOnInsert": {"expires": now() + timedelta(seconds=seconds * 2)},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
        session=session,
    )
    check(row["count"] <= maximum, "Request limit reached. Try again later.", 429)


def identity(request):
    token = request.cookies.get(COOKIE, "")
    session = (
        db.sessions.find_one({"_id": digest(token), "expires": {"$gt": now()}})
        if token
        else None
    )
    if not session:
        return None, None
    user = (
        db.users.find_one({"_id": session["owner"], "blocked": {"$ne": True}})
        if session.get("user")
        else None
    )
    if session.get("user") and (
        not user or session.get("version") != user.get("version", 0)
    ):
        return None, None
    return session, user


def user_required(request):
    user = identity(request)[1]
    check(user, "Log in to continue.", 401)
    return user


def issue(response, user=None):
    raw = secrets.token_urlsafe(40)
    row = {
        "_id": digest(raw),
        "user": bool(user),
        "owner": user["_id"] if user else uid(),
        "expires": now() + timedelta(days=7),
        "version": user.get("version", 0) if user else 0,
    }
    db.sessions.insert_one(row)
    response.set_cookie(
        COOKIE,
        raw,
        httponly=True,
        secure=ORIGIN.startswith("https://"),
        samesite="lax",
        path="/",
        max_age=604800,
    )
    return row


def principal(request, response=None):
    session, user = identity(request)
    if not session and response is not None:
        session = issue(response)
    check(session, "Start a new session.", 401)
    return session["owner"], user


def mail(to, subject, body, session=None, key=None):
    check(to, "Email recipient needs configuration.", 503)
    db.outbox.update_one(
        {"_id": key or uid()},
        {
            "$setOnInsert": {
                "to": to,
                "subject": subject,
                "body": seal(body),
                "state": "queued",
                "attempts": 0,
                "next": now(),
                "created": now(),
            }
        },
        upsert=True,
        session=session,
    )


def token_for(user, purpose, session):
    token = secrets.token_urlsafe(40)
    db.tokens.delete_many({"owner": user["_id"], "purpose": purpose}, session=session)
    db.tokens.insert_one(
        {
            "_id": digest(token),
            "owner": user["_id"],
            "purpose": purpose,
            "expires": now() + timedelta(minutes=45),
        },
        session=session,
    )
    return token


def recovery(user, action, reason, ip, session):
    zone = ZoneInfo(config()["application_timezone"])
    details = {"email": user["email"], "reason": reason, "ip_identifier": ip}
    audit(action, user["_id"], details, session)
    mail(
        os.getenv("OWNER_EMAIL"),
        "MRH PDF Hub · " + action,
        f"User {user['_id']} ({user['email']})\n{action}\nReason: {reason}\nIP identifier: {ip}\n{zone}: {now().astimezone(zone).isoformat()}",
        session,
    )


class Credentials(Model):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


NewPassword = Annotated[str, Field(min_length=12, max_length=256)]


class Register(Credentials):
    password: NewPassword
    name: str = Field(min_length=1, max_length=100)
    confirm: str = Field(max_length=256)


class Recovery(Model):
    email: str = Field(max_length=254)
    reason: str = Field(min_length=3, max_length=500)


class Token(Model):
    token: str = Field(min_length=20, max_length=180)


class Reset(Token):
    password: NewPassword
    confirm: str = Field(max_length=256)


class Change(Model):
    current: str = Field(max_length=256)
    password: NewPassword
    confirm: str = Field(max_length=256)


def password_ok(hash_value, value):
    try:
        with hash_lock:
            return hasher.verify(hash_value, value)
    except VerificationError:
        return False


@router.post("/auth/signup")
def signup(data: Register, request: Request):
    limit("signup:" + ip_id(request), 8, 3600)
    email = data.email.strip().casefold()
    check(
        re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email), "Enter a valid email address."
    )
    check(data.name.strip(), "Enter your full name.")
    check(data.password == data.confirm, "Passwords must match.")
    check(
        os.getenv("SMTP_USER") and os.getenv("SMTP_PASSWORD"),
        "Email verification is unavailable until Gmail is configured.",
        503,
    )
    user = {
        "_id": uid(),
        "name": data.name.strip(),
        "email": email,
        "hash": hash_password(data.password),
        "verified": False,
        "blocked": False,
        "created": now(),
        "version": 0,
        "trials_used": 0,
        "trials_held": 0,
        "active": 0,
    }

    def create(s):
        db.users.insert_one(user.copy(), session=s)
        token = token_for(user, "verify", s)
        mail(
            email,
            "Verify your MRH PDF Hub account",
            f"Verify your email within 45 minutes:\n{ORIGIN}/verify#token={token}",
            s,
        )

    try:
        transaction(create)
    except DuplicateKeyError:
        existing = db.users.find_one({"email": email, "verified": False})
        if existing:

            def resend(s):
                # Bind the new verification email to the registration that requested it.
                # A verified account must never be modified by signup.
                pending = db.users.update_one(
                    {"_id": existing["_id"], "verified": False},
                    {"$set": {"name": user["name"], "hash": user["hash"]}},
                    session=s,
                )
                if not pending.matched_count:
                    return
                token = token_for(existing, "verify", s)
                mail(
                    email,
                    "Verify your MRH PDF Hub account",
                    f"{ORIGIN}/verify#token={token}",
                    s,
                )

            transaction(resend)
    return {
        "message": "If this address is eligible, a verification email has been queued."
    }


@router.post("/auth/verify")
def verify(data: Token):
    def apply(s):
        token = db.tokens.find_one_and_delete(
            {"_id": digest(data.token), "purpose": "verify", "expires": {"$gt": now()}},
            session=s,
        )
        check(token, "This verification link is invalid or expired.")
        result = db.users.update_one(
            {"_id": token["owner"], "verified": False}, {"$set": {"verified": True}}, session=s
        )
        check(result.modified_count, "This verification link is invalid or expired.")

    transaction(apply)
    return {"message": "Email verified. You can log in now."}


@router.post("/auth/resend-verification")
def resend_verification(data: Credentials, request: Request):
    limit("verify-resend:" + ip_id(request), 5, 3600)
    user = db.users.find_one({"email": data.email.strip().casefold()})
    valid = password_ok(user["hash"] if user else DUMMY, data.password)
    if valid and user and not user.get("verified") and not user.get("blocked"):
        def resend(s):
            pending = db.users.find_one(
                {"_id": user["_id"], "hash": user["hash"], "verified": False,
                 "blocked": {"$ne": True}}, session=s
            )
            if pending:
                token = token_for(pending, "verify", s)
                mail(pending["email"], "Verify your MRH PDF Hub account",
                     f"Verify your email within 45 minutes:\n{ORIGIN}/verify#token={token}", s)

        transaction(resend)
    return {"message": "If your account is eligible, a new verification email has been queued."}


@router.post("/auth/login")
def login(data: Credentials, request: Request, response: Response):
    limit("login:" + ip_id(request), 25, 900)
    user = db.users.find_one({"email": data.email.strip().casefold()})
    valid = password_ok(user["hash"] if user else DUMMY, data.password)
    check(
        valid and user and user.get("verified") and not user.get("blocked"),
        "Login failed. Check your credentials and email verification.",
        401,
    )
    old = request.cookies.get(COOKIE)
    if old:
        db.sessions.delete_one({"_id": digest(old)})
    issue(response, user)
    return {"message": "Logged in."}


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    db.sessions.delete_one({"_id": digest(request.cookies.get(COOKIE, ""))})
    response.delete_cookie(COOKIE, path="/")
    return {"message": "Logged out."}


@router.post("/auth/forgot")
def forgot(data: Recovery, request: Request):
    ip = ip_id(request)
    limit("recovery:" + ip, 5, 3600)
    user = db.users.find_one(
        {
            "email": data.email.strip().casefold(),
            "verified": True,
            "blocked": {"$ne": True},
        }
    )
    if user:

        def create(s):
            token = token_for(user, "reset", s)
            db.tokens.update_one(
                {"_id": digest(token)}, {"$set": {"reason": data.reason}}, session=s
            )
            mail(
                user["email"],
                "Reset your MRH PDF Hub password",
                f"Reset within 45 minutes:\n{ORIGIN}/reset#token={token}",
                s,
            )
            recovery(user, "Recovery requested", data.reason, ip, s)

        transaction(create)
    return {
        "message": "If an eligible account exists, recovery instructions have been queued."
    }


@router.post("/auth/reset")
def reset(data: Reset, request: Request):
    ip = ip_id(request)
    limit("reset:" + ip, 15, 3600)
    check(data.password == data.confirm, "Passwords must match.")
    hashed = hash_password(data.password)

    def apply(s):
        token = db.tokens.find_one_and_delete(
            {"_id": digest(data.token), "purpose": "reset", "expires": {"$gt": now()}},
            session=s,
        )
        check(token, "This reset link is invalid or expired.")
        user = db.users.find_one_and_update(
            {"_id": token["owner"]},
            {"$set": {"hash": hashed}, "$inc": {"version": 1}},
            session=s,
        )
        check(user, "This account is unavailable.")
        recovery(user, "Recovery completed", token["reason"], ip, s)
        mail(
            user["email"],
            "Your password was reset",
            "Your password has changed. Log in again on your devices.",
            s,
        )

    transaction(apply)
    return {"message": "Password reset. Log in with your new password."}


@router.post("/account/password")
def change_password(data: Change, request: Request):
    user = user_required(request)
    ip = ip_id(request)
    limit("change:" + ip, 10, 3600)
    check(
        data.password == data.confirm and password_ok(user["hash"], data.current),
        "Check the current password and new password confirmation.",
    )
    hashed = hash_password(data.password)

    def change(s):
        result = db.users.update_one(
            {"_id": user["_id"], "hash": user["hash"]},
            {"$set": {"hash": hashed}, "$inc": {"version": 1}},
            session=s,
        )
        check(result.modified_count, "Account changed. Log in again.", 409)
        db.tokens.delete_many({"owner": user["_id"], "purpose": "reset"}, session=s)
        recovery(user, "Authenticated password change", "Account settings", ip, s)
        mail(
            user["email"],
            "Password changed",
            "Your password was changed through account settings.",
            s,
        )

    transaction(change)
    return {"message": "Password changed. Log in again."}


class Profile(Model):
    name: str = Field(min_length=1, max_length=100)


@router.post("/account/profile")
def update_profile(data: Profile, request: Request):
    user = user_required(request)
    db.users.update_one({"_id": user["_id"]}, {"$set": {"name": data.name}})
    return {"message": "Profile saved."}


class DeleteAccount(Model):
    password: str = Field(max_length=256)


@router.post("/account/delete")
def delete_account(data: DeleteAccount, request: Request, response: Response):
    user = user_required(request)
    check(password_ok(user["hash"], data.password), "Incorrect password.", 403)

    def remove(s):
        for name in ("tokens", "workflows", "sessions"):
            db[name].delete_many({"owner": user["_id"]}, session=s)
        db.users.delete_one({"_id": user["_id"]}, session=s)
        audit("Account deleted", user["_id"], session=s)

    transaction(remove)
    response.delete_cookie(COOKIE)
    return {"message": "Account deleted."}


def admin(request):
    if hasattr(request.state, "verified_owner"):
        return request.state.verified_owner
    _, user = identity(request)
    check(user and user.get("verified") is True, "Owner access required.", 403)
    email = user["email"].casefold()
    owners = {
        v.strip().casefold()
        for v in os.getenv("ADMIN_EMAILS", "").split(",")
        if v.strip()
    }
    check(email in owners, "Owner access required.", 403)
    check(
        db.admin_users.find_one({"_id": email, "enabled": True, "role": "super_admin"}),
        "Initialize the authorized owner role.",
        403,
    )
    request.state.verified_owner = email
    return email
