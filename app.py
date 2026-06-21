import os
import json
import base64
import hashlib
from datetime import datetime
from typing import Optional, List
from dataclasses import dataclass

from litestar import Litestar, get, post, put, delete, Request, Response
from litestar.static_files import create_static_files_router
from litestar.datastructures import UploadFile
from litestar.config.cors import CORSConfig
from litestar.middleware.session import SessionMiddleware
from litestar.middleware.session.client_side import (
    CookieBackendConfig,
    ClientSideSessionBackend,
)
from litestar.middleware.base import DefineMiddleware

from database import init_db, get_conn
from transaction_fsm import (
    TransactionStatus,
    validate_transition,
    can_transition,
    STATUS_LABELS,
    TransactionStateError,
)


UPLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


CATEGORIES = ["电器", "家具", "书籍", "衣服", "玩具", "运动", "厨具", "数码", "其他"]
CONDITIONS = ["全新", "几乎全新", "轻微使用", "有明显使用痕迹", "功能完好但外观旧"]


def hash_password(pwd: str) -> str:
    return hashlib.sha256(pwd.encode()).hexdigest()


def _sanitize(v):
    if isinstance(v, datetime):
        return v.isoformat(sep=" ", timespec="seconds")
    if isinstance(v, bytes):
        try:
            return v.decode("utf-8")
        except Exception:
            return base64.b64encode(v).decode("ascii")
    if isinstance(v, dict):
        return {k: _sanitize(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_sanitize(x) for x in v]
    return v


def _clean(data):
    """双重 json 转换，保证 msgspec 能序列化"""
    return json.loads(json.dumps(_sanitize(data), default=str))


def row_to_dict(row) -> Optional[dict]:
    if not row:
        return None
    return _sanitize(dict(row))


def rows_to_list(rows) -> list:
    return [row_to_dict(r) for r in rows]


def get_current_user(request: Request) -> Optional[dict]:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    with get_conn() as conn:
        c = conn.cursor()
        c.execute(
            "SELECT id, username, nickname, created_at FROM users WHERE id = ?",
            (user_id,),
        )
        row = c.fetchone()
        return row_to_dict(row)


def require_auth(request: Request) -> dict:
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录")
    return user


class HTTPException(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail


def _handle_http_exception(req: Request, exc: HTTPException) -> Response:
    return Response(
        content={"detail": exc.detail},
        status_code=exc.status_code,
        media_type="application/json",
    )


def _handle_state_exception(req: Request, exc: TransactionStateError) -> Response:
    return Response(
        content={"detail": str(exc)},
        status_code=400,
        media_type="application/json",
    )


def _handle_generic_exception(req: Request, exc: Exception) -> Response:
    return Response(
        content={"detail": str(exc)},
        status_code=500,
        media_type="application/json",
    )


@get("/api/auth/me")
async def api_auth_me(request: Request) -> dict:
    user = get_current_user(request)
    return {"user": user}


@post("/api/auth/login")
async def api_auth_login(request: Request, data: dict) -> dict:
    username = data.get("username", "").strip()
    password = data.get("password", "")
    if not username or not password:
        raise HTTPException(400, "请填写用户名和密码")

    pwd_hash = hash_password(password)
    with get_conn() as conn:
        c = conn.cursor()
        c.execute(
            "SELECT id, username, nickname FROM users WHERE username = ? AND password = ?",
            (username, pwd_hash),
        )
        row = c.fetchone()
        if not row:
            raise HTTPException(401, "用户名或密码错误")
        request.session["user_id"] = row["id"]
        return {"user": row_to_dict(row)}


@post("/api/auth/logout")
async def api_auth_logout(request: Request) -> dict:
    request.session.pop("user_id", None)
    return {"ok": True}


@post("/api/auth/register")
async def api_auth_register(request: Request, data: dict) -> dict:
    username = data.get("username", "").strip()
    nickname = data.get("nickname", "").strip()
    password = data.get("password", "")
    if not username or not nickname or not password:
        raise HTTPException(400, "请填写完整信息")
    if len(password) < 6:
        raise HTTPException(400, "密码至少6位")

    pwd_hash = hash_password(password)
    try:
        with get_conn() as conn:
            c = conn.cursor()
            c.execute(
                "INSERT INTO users (username, nickname, password) VALUES (?, ?, ?)",
                (username, nickname, pwd_hash),
            )
            new_id = c.lastrowid
            request.session["user_id"] = new_id
            return {"user": {"id": new_id, "username": username, "nickname": nickname}}
    except Exception as e:
        if "UNIQUE" in str(e):
            raise HTTPException(400, "用户名已存在")
        raise


@get("/api/items")
async def api_items_list(
    request: Request,
    category: Optional[str] = None,
    condition: Optional[str] = None,
    keyword: Optional[str] = None,
    status: Optional[str] = "available",
    owner_id: Optional[int] = None,
) -> dict:
    sql = """
        SELECT i.*, u.nickname as owner_name,
               (SELECT COUNT(*) FROM favorites f WHERE f.item_id = i.id) as favorite_count
        FROM items i
        JOIN users u ON i.owner_id = u.id
        WHERE 1=1
    """
    params: list = []
    if status:
        sql += " AND i.status = ?"
        params.append(status)
    if category:
        sql += " AND i.category = ?"
        params.append(category)
    if condition:
        sql += " AND i.condition = ?"
        params.append(condition)
    if keyword:
        kw = f"%{keyword}%"
        sql += " AND (i.title LIKE ? OR i.description LIKE ? OR i.want_exchange LIKE ?)"
        params.extend([kw, kw, kw])
    if owner_id:
        sql += " AND i.owner_id = ?"
        params.append(owner_id)

    sql += " ORDER BY i.created_at DESC"

    with get_conn() as conn:
        c = conn.cursor()
        c.execute(sql, params)
        items = rows_to_list(c.fetchall())
    return {"items": items}


@get("/api/items/{item_id:int}")
async def api_item_detail(request: Request, item_id: int) -> dict:
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT i.*, u.nickname as owner_name
            FROM items i JOIN users u ON i.owner_id = u.id
            WHERE i.id = ?
        """, (item_id,))
        item = row_to_dict(c.fetchone())
        if not item:
            raise HTTPException(404, "物品不存在")

        is_favorited = False
        user = get_current_user(request)
        if user:
            c.execute(
                "SELECT 1 FROM favorites WHERE user_id = ? AND item_id = ?",
                (user["id"], item_id),
            )
            is_favorited = c.fetchone() is not None

    item["is_favorited"] = is_favorited
    return {"item": item}


@post("/api/items", media_type="multipart/form-data")
async def api_item_create(request: Request) -> dict:
    user = require_auth(request)
    form = await request.form()

    def _get(k, default=""):
        v = form.get(k)
        if v is None:
            return default
        if hasattr(v, "decode"):
            try:
                return v.decode("utf-8")
            except Exception:
                return str(v)
        if isinstance(v, UploadFile):
            return default
        return str(v)

    title = _get("title").strip()
    description = _get("description").strip()
    category = _get("category").strip()
    condition = _get("condition").strip()
    trade_type = _get("trade_type").strip()
    price = _get("price", None)
    want_exchange = _get("want_exchange").strip()

    if not title or not description or not category or not condition or not trade_type:
        raise HTTPException(400, "请填写完整信息")
    if category not in CATEGORIES:
        raise HTTPException(400, "分类不合法")
    if condition not in CONDITIONS:
        raise HTTPException(400, "成色不合法")
    if trade_type not in ("sell", "exchange", "both"):
        raise HTTPException(400, "交易类型不合法")

    price_val = None
    if trade_type in ("sell", "both"):
        try:
            price_val = float(price) if price else None
        except (TypeError, ValueError):
            raise HTTPException(400, "价格格式错误")
        if price_val is None or price_val < 0:
            raise HTTPException(400, "请填写合法价格")

    if trade_type in ("exchange", "both"):
        if not want_exchange:
            raise HTTPException(400, "请说明想换什么")

    images_list = []
    try:
        files = form.getlist("images")
    except Exception:
        files = []
    for i, f in enumerate((files or [])[:5]):
        if isinstance(f, UploadFile):
            filename = f"{user['id']}_{int(datetime.now().timestamp())}_{i}.jpg"
            filepath = os.path.join(UPLOAD_DIR, filename)
            content = await f.read()
            if content:
                with open(filepath, "wb") as fp:
                    fp.write(content)
                images_list.append(filename)

    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            INSERT INTO items (owner_id, title, description, category, condition,
                               price, want_exchange, trade_type, images)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user["id"], title, description, category, condition,
            price_val, want_exchange if want_exchange else None,
            trade_type, json.dumps(images_list) if images_list else None,
        ))
        item_id = c.lastrowid
        c.execute("""
            SELECT i.*, u.nickname as owner_name
            FROM items i JOIN users u ON i.owner_id = u.id
            WHERE i.id = ?
        """, (item_id,))
        item = row_to_dict(c.fetchone())

    return {"item": item}


@get("/api/meta")
async def api_meta(request: Request) -> dict:
    return {
        "categories": CATEGORIES,
        "conditions": CONDITIONS,
        "status_labels": dict(STATUS_LABELS),
    }


@post("/api/items/{item_id:int}/favorite")
async def api_item_favorite(request: Request, item_id: int) -> dict:
    user = require_auth(request)
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("SELECT 1 FROM items WHERE id = ?", (item_id,))
        if not c.fetchone():
            raise HTTPException(404, "物品不存在")
        try:
            c.execute(
                "INSERT INTO favorites (user_id, item_id) VALUES (?, ?)",
                (user["id"], item_id),
            )
            return {"favorited": True}
        except Exception as e:
            if "UNIQUE" in str(e):
                c.execute(
                    "DELETE FROM favorites WHERE user_id = ? AND item_id = ?",
                    (user["id"], item_id),
                )
                return {"favorited": False}
            raise


@get("/api/favorites")
async def api_favorites_list(request: Request) -> dict:
    user = require_auth(request)
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT i.*, u.nickname as owner_name
            FROM favorites f
            JOIN items i ON f.item_id = i.id
            JOIN users u ON i.owner_id = u.id
            WHERE f.user_id = ?
            ORDER BY f.created_at DESC
        """, (user["id"],))
        items = rows_to_list(c.fetchall())
    return {"items": items}


@get("/api/messages")
async def api_messages_list(
    request: Request,
    other_id: Optional[int] = None,
    item_id: Optional[int] = None,
) -> dict:
    user = require_auth(request)
    with get_conn() as conn:
        c = conn.cursor()

        if other_id:
            sql = """
                SELECT m.*,
                       us.nickname as sender_name,
                       ur.nickname as receiver_name
                FROM messages m
                JOIN users us ON m.sender_id = us.id
                JOIN users ur ON m.receiver_id = ur.id
                WHERE (m.sender_id = ? AND m.receiver_id = ?)
                   OR (m.sender_id = ? AND m.receiver_id = ?)
            """
            params = [user["id"], other_id, other_id, user["id"]]
            if item_id:
                sql += " AND m.item_id = ?"
                params.append(item_id)
            sql += " ORDER BY m.created_at ASC"
            c.execute(sql, params)
            messages = rows_to_list(c.fetchall())

            c.execute("""
                UPDATE messages SET read = 1
                WHERE receiver_id = ? AND sender_id = ?
            """, (user["id"], other_id))

            return {"messages": messages}

        else:
            c.execute("""
                SELECT
                    CASE WHEN m.sender_id = ? THEN m.receiver_id ELSE m.sender_id END as other_id,
                    u.nickname as other_name,
                    COUNT(*) as msg_count,
                    MAX(m.created_at) as last_time
                FROM messages m
                JOIN users u ON u.id = CASE WHEN m.sender_id = ? THEN m.receiver_id ELSE m.sender_id END
                WHERE m.sender_id = ? OR m.receiver_id = ?
                GROUP BY other_id
                ORDER BY last_time DESC
            """, (user["id"], user["id"], user["id"], user["id"]))
            conversations = rows_to_list(c.fetchall())
            return {"conversations": conversations}


@post("/api/messages")
async def api_message_send(request: Request, data: dict) -> dict:
    user = require_auth(request)
    receiver_id = data.get("receiver_id")
    content = (data.get("content") or "").strip()
    item_id = data.get("item_id")

    if not receiver_id or not content:
        raise HTTPException(400, "请填写完整信息")
    if int(receiver_id) == user["id"]:
        raise HTTPException(400, "不能给自己发消息")

    with get_conn() as conn:
        c = conn.cursor()
        c.execute("SELECT 1 FROM users WHERE id = ?", (receiver_id,))
        if not c.fetchone():
            raise HTTPException(404, "用户不存在")

        c.execute("""
            INSERT INTO messages (sender_id, receiver_id, item_id, content)
            VALUES (?, ?, ?, ?)
        """, (user["id"], receiver_id, item_id, content))
        msg_id = c.lastrowid
        c.execute("""
            SELECT m.*, us.nickname as sender_name, ur.nickname as receiver_name
            FROM messages m
            JOIN users us ON m.sender_id = us.id
            JOIN users ur ON m.receiver_id = ur.id
            WHERE m.id = ?
        """, (msg_id,))
        msg = row_to_dict(c.fetchone())
    return {"message": msg}


@post("/api/transactions")
async def api_transaction_create(request: Request, data: dict) -> dict:
    user = require_auth(request)
    item_id = data.get("item_id")
    trade_type = (data.get("trade_type") or "").strip()
    offer_price = data.get("offer_price")
    offer_exchange = (data.get("offer_exchange") or "").strip()

    if not item_id or not trade_type:
        raise HTTPException(400, "请填写完整信息")
    if trade_type not in ("sell", "exchange"):
        raise HTTPException(400, "交易类型不合法")

    with get_conn() as conn:
        c = conn.cursor()
        c.execute("SELECT * FROM items WHERE id = ?", (item_id,))
        item = row_to_dict(c.fetchone())
        if not item:
            raise HTTPException(404, "物品不存在")
        if item["owner_id"] == user["id"]:
            raise HTTPException(400, "不能对自己的物品下单")
        if item["status"] != "available":
            raise HTTPException(400, "物品已下架或已交易")

        if trade_type == "sell" and item["trade_type"] not in ("sell", "both"):
            raise HTTPException(400, "卖家不接受直接购买")
        if trade_type == "exchange" and item["trade_type"] not in ("exchange", "both"):
            raise HTTPException(400, "卖家不接受换物")

        price_val = None
        if trade_type == "sell":
            try:
                price_val = float(offer_price) if offer_price is not None else item["price"]
            except (TypeError, ValueError):
                raise HTTPException(400, "价格格式错误")

        if trade_type == "exchange" and not offer_exchange:
            raise HTTPException(400, "请说明用什么换")

        c.execute("""
            SELECT 1 FROM transactions
            WHERE item_id = ? AND buyer_id = ? AND status IN ('pending_confirm', 'confirmed')
        """, (item_id, user["id"]))
        if c.fetchone():
            raise HTTPException(400, "已有进行中的交易")

        c.execute("""
            INSERT INTO transactions
                (item_id, buyer_id, seller_id, trade_type, offer_price, offer_exchange, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            item_id, user["id"], item["owner_id"], trade_type,
            price_val, offer_exchange if offer_exchange else None,
            TransactionStatus.PENDING_CONFIRM,
        ))
        tx_id = c.lastrowid
        c.execute("""
            SELECT t.*, i.title as item_title,
                   ub.nickname as buyer_name, us.nickname as seller_name
            FROM transactions t
            JOIN items i ON t.item_id = i.id
            JOIN users ub ON t.buyer_id = ub.id
            JOIN users us ON t.seller_id = us.id
            WHERE t.id = ?
        """, (tx_id,))
        tx = row_to_dict(c.fetchone())
    return {"transaction": tx}


@get("/api/transactions")
async def api_transactions_list(
    request: Request,
    role: Optional[str] = None,
    status: Optional[str] = None,
) -> dict:
    user = require_auth(request)
    sql = """
        SELECT t.*, i.title as item_title,
               ub.nickname as buyer_name, us.nickname as seller_name
        FROM transactions t
        JOIN items i ON t.item_id = i.id
        JOIN users ub ON t.buyer_id = ub.id
        JOIN users us ON t.seller_id = us.id
        WHERE 1=1
    """
    params: list = []
    if role == "buyer":
        sql += " AND t.buyer_id = ?"
        params.append(user["id"])
    elif role == "seller":
        sql += " AND t.seller_id = ?"
        params.append(user["id"])
    else:
        sql += " AND (t.buyer_id = ? OR t.seller_id = ?)"
        params.extend([user["id"], user["id"]])

    if status:
        sql += " AND t.status = ?"
        params.append(status)

    sql += " ORDER BY t.updated_at DESC"

    with get_conn() as conn:
        c = conn.cursor()
        c.execute(sql, params)
        transactions = rows_to_list(c.fetchall())
    return {"transactions": transactions}


@get("/api/transactions/{tx_id:int}")
async def api_transaction_detail(request: Request, tx_id: int) -> dict:
    user = require_auth(request)
    with get_conn() as conn:
        c = conn.cursor()
        c.execute("""
            SELECT t.*, i.title as item_title, i.description as item_description,
                   i.images as item_images, i.category as item_category, i.condition as item_condition,
                   ub.nickname as buyer_name, us.nickname as seller_name
            FROM transactions t
            JOIN items i ON t.item_id = i.id
            JOIN users ub ON t.buyer_id = ub.id
            JOIN users us ON t.seller_id = us.id
            WHERE t.id = ?
        """, (tx_id,))
        tx = row_to_dict(c.fetchone())
        if not tx:
            raise HTTPException(404, "交易不存在")
        if tx["buyer_id"] != user["id"] and tx["seller_id"] != user["id"]:
            raise HTTPException(403, "无权限查看")

        c.execute("""
            SELECT r.*, u.nickname as reviewer_name
            FROM reviews r JOIN users u ON r.reviewer_id = u.id
            WHERE r.transaction_id = ?
        """, (tx_id,))
        reviews = rows_to_list(c.fetchall())

        my_review = None
        other_review = None
        for r in reviews:
            if r["reviewer_id"] == user["id"]:
                my_review = r
            else:
                other_review = r

    tx["my_review"] = my_review
    tx["other_review"] = other_review
    return {"transaction": tx}


@post("/api/transactions/{tx_id:int}/status")
async def api_transaction_update_status(request: Request, tx_id: int, data: dict) -> dict:
    user = require_auth(request)
    target = data.get("status")
    if not target:
        raise HTTPException(400, "缺少目标状态")

    with get_conn() as conn:
        c = conn.cursor()
        c.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,))
        tx = row_to_dict(c.fetchone())
        if not tx:
            raise HTTPException(404, "交易不存在")

        current = tx["status"]
        validate_transition(current, target)

        is_buyer = tx["buyer_id"] == user["id"]
        is_seller = tx["seller_id"] == user["id"]
        if not is_buyer and not is_seller:
            raise HTTPException(403, "无权限操作")

        if target == TransactionStatus.CONFIRMED and not is_seller:
            raise HTTPException(403, "只有卖家能确认交易")
        if target == TransactionStatus.COMPLETED and not is_seller:
            raise HTTPException(403, "只有卖家能标记完成")
        if target == TransactionStatus.CANCELLED:
            if current == TransactionStatus.PENDING_CONFIRM:
                pass
            elif current == TransactionStatus.CONFIRMED:
                if not is_buyer:
                    raise HTTPException(403, "已确认的交易只有买家能取消")

        c.execute(
            "UPDATE transactions SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (target, tx_id),
        )

        if target == TransactionStatus.CONFIRMED:
            c.execute("UPDATE items SET status = 'reserved' WHERE id = ?", (tx["item_id"],))
        elif target == TransactionStatus.COMPLETED:
            c.execute("UPDATE items SET status = 'sold' WHERE id = ?", (tx["item_id"],))
        elif target == TransactionStatus.CANCELLED:
            c.execute("""
                UPDATE items SET status = 'available'
                WHERE id = ? AND status IN ('reserved', 'sold')
                  AND NOT EXISTS (
                      SELECT 1 FROM transactions t
                      WHERE t.item_id = items.id AND t.status IN ('pending_confirm', 'confirmed')
                  )
            """, (tx["item_id"],))

        c.execute("""
            SELECT t.*, i.title as item_title,
                   ub.nickname as buyer_name, us.nickname as seller_name
            FROM transactions t
            JOIN items i ON t.item_id = i.id
            JOIN users ub ON t.buyer_id = ub.id
            JOIN users us ON t.seller_id = us.id
            WHERE t.id = ?
        """, (tx_id,))
        tx = row_to_dict(c.fetchone())

    return {"transaction": tx}


@post("/api/reviews")
async def api_review_create(request: Request, data: dict) -> dict:
    user = require_auth(request)
    transaction_id = data.get("transaction_id")
    rating = data.get("rating")
    comment = (data.get("comment") or "").strip()

    if not transaction_id or not rating:
        raise HTTPException(400, "请填写完整信息")
    try:
        rating = int(rating)
    except (TypeError, ValueError):
        raise HTTPException(400, "评分格式错误")
    if rating < 1 or rating > 5:
        raise HTTPException(400, "评分需在1-5之间")

    with get_conn() as conn:
        c = conn.cursor()
        c.execute("SELECT * FROM transactions WHERE id = ?", (transaction_id,))
        tx = row_to_dict(c.fetchone())
        if not tx:
            raise HTTPException(404, "交易不存在")
        if tx["status"] != TransactionStatus.COMPLETED:
            raise HTTPException(400, "交易未完成，无法评价")

        is_buyer = tx["buyer_id"] == user["id"]
        is_seller = tx["seller_id"] == user["id"]
        if not is_buyer and not is_seller:
            raise HTTPException(403, "无权限评价")

        reviewee_id = tx["seller_id"] if is_buyer else tx["buyer_id"]

        try:
            c.execute("""
                INSERT INTO reviews (transaction_id, reviewer_id, reviewee_id, rating, comment)
                VALUES (?, ?, ?, ?, ?)
            """, (transaction_id, user["id"], reviewee_id, rating, comment))
            review_id = c.lastrowid
            c.execute("""
                SELECT r.*, u.nickname as reviewer_name
                FROM reviews r JOIN users u ON r.reviewer_id = u.id
                WHERE r.id = ?
            """, (review_id,))
            review = row_to_dict(c.fetchone())
            return {"review": review}
        except Exception as e:
            if "UNIQUE" in str(e):
                raise HTTPException(400, "您已评价过此交易")
            raise


@get("/images/{filename:path}")
async def serve_image(filename: str) -> Response:
    filepath = os.path.join(UPLOAD_DIR, filename)
    if not os.path.isfile(filepath):
        raise HTTPException(404, "图片不存在")
    with open(filepath, "rb") as f:
        data = f.read()
    return Response(
        content=data,
        status_code=200,
        media_type="image/jpeg",
    )


_cookie_cfg = CookieBackendConfig(
    secret=b"0123456789ABCDEF0123456789ABCDEF",
    key="market_session",
    httponly=True,
    samesite="lax",
)
_session_backend = ClientSideSessionBackend(config=_cookie_cfg)


def _after_request(request: Request, response: Response) -> Response:
    """保证所有 JSON 响应的内容可以被 msgspec 序列化"""
    if (
        response.media_type is None
        or "json" in (response.media_type or "")
    ) and isinstance(response.content, (dict, list)):
        try:
            response.content = _clean(response.content)
        except Exception:
            pass
    return response


app = Litestar(
    route_handlers=[
        create_static_files_router(path="/", directories=["static"]),
    ],
    exception_handlers={
        HTTPException: _handle_http_exception,
        TransactionStateError: _handle_state_exception,
        Exception: _handle_generic_exception,
    },
    cors_config=CORSConfig(allow_origins=["*"]),
    middleware=[
        DefineMiddleware(SessionMiddleware, backend=_session_backend),
    ],
    after_request=_after_request,
)

for fn in [
    api_auth_me, api_auth_login, api_auth_logout, api_auth_register,
    api_meta,
    api_items_list, api_item_detail, api_item_create, api_item_favorite,
    api_favorites_list,
    api_messages_list, api_message_send,
    api_transactions_list, api_transaction_detail,
    api_transaction_create, api_transaction_update_status,
    api_review_create,
    serve_image,
]:
    app.register(fn)


if __name__ == "__main__":
    init_db()
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
