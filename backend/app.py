# -*- coding: utf-8 -*-
"""WishWell 后端。

启动：
    cd backend
    python -m uvicorn app:app --host 127.0.0.1 --port 8000

环境变量：
    WISHWELL_DATA          数据目录（默认 ../data）
    WISHWELL_DB            SQLite 路径（默认 ../data/wishwell.db）
    WISHWELL_SECRET        base64 编码的 32 字节加密密钥（不设则自动生成 data/secret.key）
    WISHWELL_ADMIN_TOKEN   后台令牌（不设则自动生成 data/admin-token.txt）
    WISHWELL_ORIGINS       允许的跨域来源，逗号分隔，默认 *
    PORT                   端口（仅 python app.py 时使用）
"""
from __future__ import annotations

import hmac
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

import db
import moderation
import security

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"

MAX_TEXT = 50
SESSION_MS = security.SESSION_DAYS * 24 * 3600 * 1000
_RATE: dict[str, list[float]] = {}


# ---------------------------------------------------------------- 模型
class OpenIn(BaseModel):
    nickname: str
    password: str = ""


class WishIn(BaseModel):
    text: str
    mode: str = "student"
    preset: str = ""


class BanIn(BaseModel):
    banned: bool


# ---------------------------------------------------------------- 工具
def http_error(status: int, code: str, message: str, **extra) -> HTTPException:
    detail = {"code": code, "message": message}
    detail.update(extra)
    return HTTPException(status_code=status, detail=detail)


def unauthorized(message: str = "登录已过期，请重新进入") -> HTTPException:
    return http_error(401, "unauthorized", message)


def banned_error() -> HTTPException:
    return http_error(403, "banned", "这个身份已被限制使用，请联系管理员")


def clean_text(value: str, max_len: int, allow_newline: bool = True) -> str:
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    if allow_newline:
        text = re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", "", text)
    else:
        text = re.sub(r"[\x00-\x1f\x7f]", "", text)
    return text.strip()[:max_len]


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_hit(key: str, limit: int, window_seconds: int) -> None:
    now = time.time()
    arr = _RATE.setdefault(key, [])
    arr[:] = [t for t in arr if now - t < window_seconds]
    if len(arr) >= limit:
        raise http_error(429, "rate_limited", "尝试太频繁，请稍后再试")
    arr.append(now)
    if len(_RATE) > 20000:
        for k in list(_RATE.keys())[:5000]:
            _RATE.pop(k, None)


def clean_nickname(value: str) -> str:
    return re.sub(r"\s+", "", clean_text(value, 12, False))


def nickname_key(value: str) -> str:
    return clean_nickname(value).casefold()


def public_user(user: dict) -> dict:
    return {
        "id": user["id"],
        "nickname": user.get("nickname") or "",
        "label": user["label"],
        "has_password": bool(user.get("pin_hash")),
        "created_at": user["created_at"],
        "last_seen_at": user["last_seen_at"],
        "banned": bool(user["banned"]),
        "strikes": int(user["strikes"]),
    }


def require_user(authorization: Optional[str] = Header(None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise unauthorized()
    token = authorization[7:].strip()
    if not token:
        raise unauthorized()
    data = db.get_session(security.token_hash(token))
    if not data:
        raise unauthorized()
    return {"token": token, "session": data["session"], "user": data["user"]}


def require_admin(x_admin_token: Optional[str] = Header(None)) -> None:
    expected = security.admin_token()
    if not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise http_error(401, "admin_unauthorized", "后台令牌不正确")


def aad(user_id: int, wish_id: str) -> str:
    return f"{user_id}:{wish_id}"


def decode_wish(row: dict) -> dict:
    vault = security.Vault()
    try:
        obj = vault.decrypt_obj(row["payload"], aad(row["user_id"], row["id"]))
        text = str(obj.get("text", ""))
    except Exception:
        text = "[这条愿望暂时无法解密]"
    return {
        "id": row["id"],
        "text": text,
        "ts": row["created_at"],
        "day": row["day"],
        "nickname": row["nickname"],
        "mode": row["mode"] or "student",
        "preset": row["preset"] or "",
    }


def build_state(user: dict) -> dict:
    rows = db.list_wishes(user["id"])
    wishes = [decode_wish(r) for r in rows]
    today = db.today_cn()
    return {
        "user": public_user(user),
        "wishes": wishes,
        "today": today,
        "server_now": db.now_ms(),
        "next_reset": db.next_reset_ms(),
        "can_wish": (
            (not user["banned"])
            and user.get("last_wish_day") != today
        ),
    }


def create_session_response(user: dict) -> dict:
    token = security.new_session_token()
    db.create_session(user["id"], security.token_hash(token), db.now_ms() + SESSION_MS)
    return {"token": token, "state": build_state(user)}


# ---------------------------------------------------------------- 生命周期
@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    db.cleanup_sessions()
    security.load_key()
    security.admin_token()
    print("=" * 60)
    print("WishWell 已启动")
    print("  前端: http://127.0.0.1:8000/")
    print("  后台: http://127.0.0.1:8000/admin")
    print(f"  管理令牌: 见 {security.data_dir() / 'admin-token.txt'}（或 WISHWELL_ADMIN_TOKEN）")
    print(f"  数据目录: {security.data_dir()}")
    print("=" * 60)
    yield


app = FastAPI(title="WishWell", version="1.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

_origins = [o.strip() for o in os.environ.get("WISHWELL_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Admin-Token"],
)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "img-src 'self' data: blob:; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; "
        "font-src 'self' data:; "
        "base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'self' https://feifeigongzhu123.github.io "
        "http://127.0.0.1:8081 http://localhost:8081"
    )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# ---------------------------------------------------------------- 公开接口
@app.get("/api/health")
def health():
    return {"ok": True, "time": db.now_ms()}


@app.get("/api/meta")
def meta():
    return db.public_stats()


@app.post("/api/open")
def open_book(body: OpenIn, request: Request):
    """按昵称打开已有愿望册；没有则创建。密码可选。"""
    rate_hit("open:" + client_ip(request), 120, 600)
    nickname = clean_nickname(body.nickname)
    if not nickname:
        raise http_error(400, "nickname_required", "先写下你的昵称哦")
    if len(nickname) > 12:
        raise http_error(400, "nickname_too_long", "昵称最多 12 个字")
    rate_hit("open_nick:" + nickname.casefold(), 60, 600)

    password = clean_text(body.password, 20, False)
    if not password:
        raise http_error(400, "bad_password", "请设置密码")
    if len(password) < 4:
        raise http_error(400, "bad_password", "密码至少 4 位")
    user = db.get_user_by_nickname(nickname)

    if user:
        if int(user["banned"]):
            raise banned_error()
        if user.get("pin_hash"):
            if not security.verify_secret(password, user["pin_salt"], user["pin_hash"]):
                raise http_error(401, "bad_password", "密码不正确")
        else:
            # 旧的无密码愿望册：第一次打开时补设密码
            salt, pin_hash = security.hash_secret(password)
            db.set_pin(user["id"], salt, pin_hash)
            user = db.get_user(user["id"])
        db.touch_user(user["id"])
        return {**create_session_response(user), "created": False}

    nick_check = moderation.inspect(nickname)
    if nick_check["blocked"] or nick_check["flag"]:
        raise http_error(400, "bad_nickname", "昵称里有不和谐内容，换一个吧")
    salt, pin_hash = security.hash_secret(password)
    user_id = db.create_book(nickname, nickname, salt, pin_hash)
    if user_id is None:
        user = db.get_user_by_nickname(nickname)
        if not user:
            raise http_error(409, "open_failed", "愿望册打开失败，请重试")
        if user.get("pin_hash") and not security.verify_secret(password, user["pin_salt"], user["pin_hash"]):
            raise http_error(401, "bad_password", "密码不正确")
        return {**create_session_response(user), "created": False}
    user = db.get_user(user_id)
    db.add_moderation_event(user_id, "open", "新建密码愿望册")
    return {**create_session_response(user), "created": True}


@app.get("/api/state")
def state(auth: dict = Depends(require_user)):
    user = db.get_user(auth["user"]["id"])
    if not user:
        raise unauthorized()
    if int(user["banned"]):
        raise banned_error()
    db.touch_user(user["id"])
    return build_state(user)


@app.post("/api/wishes")
def submit_wish(body: WishIn, request: Request, auth: dict = Depends(require_user)):
    user_id = int(auth["user"]["id"])
    rate_hit("wish:" + str(user_id), 30, 60)

    user = db.get_user(user_id)
    if not user:
        raise unauthorized()
    if int(user["banned"]):
        raise banned_error()

    nickname = user.get("nickname") or ""
    if not nickname:
        raise http_error(400, "book_required", "先打开你的愿望册")

    text = clean_text(body.text, MAX_TEXT, True)
    if not text:
        raise http_error(400, "empty", "先写下愿望哦")
    if len(text) > MAX_TEXT:
        raise http_error(400, "too_long", f"愿望最多 {MAX_TEXT} 个字")

    result = moderation.inspect(text)
    if result["blocked"]:
        strikes, is_banned = db.record_strike(user_id)
        db.add_moderation_event(user_id, "blocked", result["reason"])
        raise http_error(
            422,
            "blocked",
            "愿望里有不和谐的词，换个说法吧",
            strikes=strikes,
            banned=bool(is_banned),
            max_strikes=3,
        )

    mode = body.mode if body.mode in ("student", "parent") else "student"
    preset = clean_text(body.preset or "", 24, False)
    flagged = 1 if result["flag"] else 0
    flag_reason = result["flag"]

    wish_id = uuid.uuid4().hex
    vault = security.Vault()
    payload = vault.encrypt_obj({"text": text}, aad(user_id, wish_id))
    created_at = db.now_ms()
    today = db.today_cn()

    status = db.submit_wish(
        user_id=user_id,
        wish_id=wish_id,
        payload=payload,
        day=today,
        created_at=created_at,
        mode=mode,
        preset=preset,
        flagged=flagged,
        flag_reason=flag_reason,
    )
    if status == "no_book":
        raise http_error(400, "book_required", "先打开你的愿望册")
    if status == "locked":
        raise http_error(409, "locked", "今天已经许过愿了，明天再来 ✦")
    if status == "banned":
        raise banned_error()
    if status == "missing":
        raise unauthorized()

    if flagged:
        db.add_moderation_event(user_id, "flagged", flag_reason)

    fresh = db.get_user(user_id)
    wish = {
        "id": wish_id,
        "text": text,
        "ts": created_at,
        "day": today,
        "nickname": nickname,
        "mode": mode,
        "preset": preset,
    }
    return {
        "wish": wish,
        "user": public_user(fresh),
        "today": today,
        "server_now": db.now_ms(),
        "next_reset": db.next_reset_ms(),
    }


# ---------------------------------------------------------------- 后台接口
@app.get("/api/admin/overview")
def admin_overview(_: None = Depends(require_admin)):
    return {"overview": db.admin_overview(), "events": db.admin_events(20)}


@app.get("/api/admin/users")
def admin_users(_: None = Depends(require_admin)):
    items = []
    for u in db.admin_users():
        items.append({
            "id": u["id"],
            "label": u["label"],
            "nickname": u["nickname"] or "",
            "has_password": bool(u.get("pin_hash")),
            "created_at": u["created_at"],
            "last_seen_at": u["last_seen_at"],
            "last_wish_day": u["last_wish_day"],
            "strikes": u["strikes"],
            "banned": u["banned"],
            "wish_count": u["wish_count"],
        })
    return {"items": items}


@app.get("/api/admin/wishes")
def admin_wishes(
    _: None = Depends(require_admin),
    q: str = Query("", max_length=50),
    flagged: Optional[bool] = Query(None),
    user_id: Optional[int] = Query(None),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    rows = db.admin_wish_rows(user_id=user_id, flagged=flagged)
    needle = q.strip().lower()
    items = []
    for row in rows:
        item = decode_wish(row)
        item.update({
            "user_id": row["user_id"],
            "nickname": row["nickname"],
            "label": row["label"],
            "day": row["day"],
            "flagged": int(row["flagged"]),
            "flag_reason": row["flag_reason"] or "",
            "user_banned": bool(row["banned"]),
        })
        if needle and needle not in item["text"].lower() and needle not in item["nickname"].lower() and needle not in row["label"].lower():
            continue
        items.append(item)

    total = len(items)
    return {
        "items": items[offset:offset + limit],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.delete("/api/admin/wishes/{wish_id}")
def admin_delete_wish(wish_id: str, _: None = Depends(require_admin)):
    if not re.fullmatch(r"[0-9a-f]{32}", wish_id):
        raise http_error(400, "bad_id", "无效的愿望编号")
    info = db.admin_delete_wish(wish_id)
    if not info:
        raise http_error(404, "not_found", "愿望不存在或已被删除")
    db.add_admin_log("delete_wish", f"{info['nickname']}#{wish_id}")
    return {"ok": True, "id": wish_id}


@app.post("/api/admin/users/{user_id}/ban")
def admin_ban(user_id: int, body: BanIn, _: None = Depends(require_admin)):
    user = db.get_user(user_id)
    if not user:
        raise http_error(404, "not_found", "用户不存在")
    db.set_banned(user_id, body.banned)
    db.add_admin_log("ban" if body.banned else "unban", f"{user['label']}#{user_id}")
    return {"ok": True, "banned": body.banned}


@app.post("/api/admin/users/{user_id}/reset-day")
def admin_reset_day(user_id: int, _: None = Depends(require_admin)):
    user = db.get_user(user_id)
    if not user:
        raise http_error(404, "not_found", "愿望册不存在")
    db.reset_days(user_id)
    db.add_admin_log("reset_day", f"{user['label']}#{user_id}")
    return {"ok": True}


@app.delete("/api/admin/users/{user_id}")
def admin_delete_user(user_id: int, _: None = Depends(require_admin)):
    info = db.admin_delete_user(user_id)
    if not info:
        raise http_error(404, "not_found", "愿望册不存在")
    db.add_admin_log("delete_book", f"{info['label']}#{user_id}")
    return {"ok": True, "label": info["label"]}


@app.get("/api/admin/events")
def admin_events(
    _: None = Depends(require_admin),
    limit: int = Query(100, ge=1, le=500),
):
    return {"items": db.admin_events(limit)}


# ---------------------------------------------------------------- 页面
@app.get("/")
def index_page():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/admin")
def admin_page():
    return FileResponse(FRONTEND_DIR / "admin.html")


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    return "User-agent: *\nDisallow: /admin\nDisallow: /api/admin\n"


@app.get("/favicon.ico")
def favicon():
    return Response(status_code=204)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app:app",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8000")),
        reload=False,
    )
