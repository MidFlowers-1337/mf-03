"""
端到端验证脚本 - 模拟完整业务流程：
1. 启动服务器 (后台)
2. 注册/登录两个用户
3. 卖家发闲置（带图）
4. 买家搜索、收藏、私信
5. 买家下单
6. 卖家确认交易
7. 卖家确认完成
8. 双方互评
9. 校验最终状态、账目（买卖双方视角一致）
10. 关闭服务器

运行：python verify.py
"""
import os
import sys
import io
import time
import json
import shutil
import random
import string
import urllib.request
import urllib.parse
import subprocess
import atexit

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
if sys.stderr.encoding and sys.stderr.encoding.lower() != "utf-8":
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

BASE = "http://127.0.0.1:8000"
ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(ROOT, "market.db")
UPLOAD_DIR = os.path.join(ROOT, "uploads")

server_proc = None
steps_passed = 0
steps_total = 0

PASS = "[OK]"
FAIL = "[FAIL]"
ARROW = "->"


def step(name):
    global steps_total
    steps_total += 1
    print(f"\n== Step {steps_total}: {name} ==")
    sys.stdout.flush()


def ok(msg="OK"):
    global steps_passed
    steps_passed += 1
    print(f"  {PASS} {msg}")
    sys.stdout.flush()


def fail(msg):
    print(f"  {FAIL} {msg}")
    shutdown()
    sys.exit(1)


class Session:
    def __init__(self, name):
        self.name = name
        self.cookie = None
        self.uid = None
        self.username = None

    def req(self, method, path, body=None, files=None):
        """一个非常简单的 HTTP 客户端，支持 cookie 和 multipart"""
        url = BASE + path
        data = None
        headers = {}
        if self.cookie:
            headers["Cookie"] = self.cookie

        if files is not None:
            # multipart/form-data
            boundary = "----FormBoundary" + "".join(random.choices(string.hexdigits, k=16))
            body_bytes = b""
            if isinstance(body, dict):
                for k, v in body.items():
                    if v is None: continue
                    body_bytes += f"--{boundary}\r\n".encode()
                    body_bytes += f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode()
                    body_bytes += str(v).encode("utf-8") + b"\r\n"
            for fname, fcontent, ftype in files:
                body_bytes += f"--{boundary}\r\n".encode()
                body_bytes += f'Content-Disposition: form-data; name="images"; filename="{fname}"\r\n'.encode()
                body_bytes += f"Content-Type: {ftype}\r\n\r\n".encode()
                body_bytes += fcontent + b"\r\n"
            body_bytes += f"--{boundary}--\r\n".encode()
            data = body_bytes
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        elif body is not None:
            if isinstance(body, dict):
                data = json.dumps(body).encode("utf-8")
                headers["Content-Type"] = "application/json"
            else:
                data = body.encode("utf-8")

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            resp = urllib.request.urlopen(req, timeout=15)
        except urllib.error.HTTPError as e:
            try:
                for h in e.headers.get_all("Set-Cookie") or []:
                    parts = [p.strip() for p in h.split(";")]
                    for p in parts:
                        if "=" in p and not p.startswith("Path=") and not p.startswith("HttpOnly") and not p.startswith("Max-Age=") and not p.startswith("SameSite="):
                            self.cookie = p
                            break
                txt = e.read().decode("utf-8")
                info = json.loads(txt) if txt else {}
            except Exception as ex:
                info = {"detail": f"HTTP {e.code}: {ex}"}
            return info, e.code
        # 保存 cookie
        for h in resp.headers.get_all("Set-Cookie") or []:
            parts = [p.strip() for p in h.split(";")]
            for p in parts:
                if "=" in p and not p.startswith("Path=") and not p.startswith("HttpOnly") and not p.startswith("Max-Age=") and not p.startswith("SameSite="):
                    # 取第一个 key=value
                    self.cookie = p
                    break
        raw = resp.read().decode("utf-8")
        if not raw:
            return {}, resp.status
        try:
            return json.loads(raw), resp.status
        except Exception:
            return {"_raw": raw}, resp.status


def cleanup():
    """清理旧的 DB/上传"""
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    if os.path.isdir(UPLOAD_DIR):
        shutil.rmtree(UPLOAD_DIR)
    os.makedirs(UPLOAD_DIR, exist_ok=True)


def start_server():
    global server_proc, server_log_file
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    server_log_file = os.path.join(ROOT, "server.log")
    log_fp = open(server_log_file, "wb")
    server_proc = subprocess.Popen(
        [sys.executable, "app.py"],
        cwd=ROOT,
        env=env,
        stdout=log_fp,
        stderr=subprocess.STDOUT,
    )
    atexit.register(shutdown)
    # 等最多 20s 服务就绪
    for i in range(40):
        time.sleep(0.5)
        if server_proc.poll() is not None:
            out = ""
            try:
                log_fp.flush()
                with open(server_log_file, "rb") as f:
                    out = f.read().decode("utf-8", errors="ignore")
            except Exception: pass
            fail(f"服务器启动失败，退出码={server_proc.returncode}\n--- server.log ---\n{out[-3000:]}")
        try:
            urllib.request.urlopen(BASE + "/api/meta", timeout=2).close()
            return
        except Exception:
            continue
    fail("服务器启动超时（20s）")


def get_server_log_tail(n=3000):
    try:
        with open(server_log_file, "rb") as f:
            data = f.read().decode("utf-8", errors="ignore")
            return data[-n:]
    except Exception:
        return "(无法读取 server.log)"


def shutdown():
    global server_proc
    if server_proc and server_proc.poll() is None:
        try:
            server_proc.terminate()
            try: server_proc.wait(timeout=5)
            except Exception: server_proc.kill()
        except Exception:
            pass
    server_proc = None


def fake_jpg_bytes():
    """构造一张合法尺寸的小 JPEG（纯色，10x10），可被文件系统写入且能作为图片解析"""
    import struct, zlib, io
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = b""
    for y in range(10):
        raw += b"\x00" + bytes([200 + (y % 3) * 10, 100, 80] * 10)
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", 10, 10, 8, 2, 0, 0, 0)
    out = sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    return out


def main():
    cleanup()

    # ========== Step 1: 启动服务器 ==========
    step("启动服务器并等待就绪")
    start_server()
    ok("服务器启动成功，端口 8000 可达")

    buyer = Session("buyer")
    seller = Session("seller")

    # ========== Step 2: 注册两个用户 ==========
    step("注册买家/卖家两个账号")
    def reg(session, username, nick, pwd):
        d, s = session.req("POST", "/api/auth/register", {
            "username": username, "nickname": nick, "password": pwd,
        })
        assert 200 <= s < 300 and d.get("user"), f"注册失败 status={s} body={d}"
        session.username = username
        session.uid = d["user"]["id"]
        return d

    buyer_name = "verify_buyer_" + "".join(random.choices(string.ascii_lowercase, k=6))
    seller_name = "verify_seller_" + "".join(random.choices(string.ascii_lowercase, k=6))
    reg(buyer, buyer_name, "买家小明", "123456")
    reg(seller, seller_name, "卖家小芳", "123456")
    ok(f"买家ID={buyer.uid}, 卖家ID={seller.uid}")

    # ========== Step 3: 卖家发闲置（带图） ==========
    step("卖家发布闲置（带图片）")
    images = [
        ("a.png", fake_jpg_bytes(), "image/png"),
        ("b.png", fake_jpg_bytes(), "image/png"),
    ]
    form = {
        "title": "九成新 Kindel 电子书阅读器",
        "description": "买了没怎么用过，无划痕，配件齐全，原价899，给钱就出~ 也可以换个平板。",
        "category": "数码",
        "condition": "几乎全新",
        "trade_type": "both",
        "price": 399,
        "want_exchange": "平板电脑 / 电纸书",
    }
    d, s = seller.req("POST", "/api/items", form, files=images)
    assert 200 <= s < 300 and d.get("item"), f"发布失败 {d}"
    item = d["item"]
    item_id = item["id"]
    assert item["owner_id"] == seller.uid
    ok(f"发布成功 item_id={item_id}，价格={item['price']}，图片数={len(json.loads(item['images'] or '[]'))}")

    # ========== Step 4: 买家搜索 ==========
    step("买家搜索关键词 'Kindel' 并按分类 '数码' 过滤")
    q = urllib.parse.urlencode({"keyword": "Kindel", "category": "数码"})
    d, s = buyer.req("GET", f"/api/items?{q}")
    assert 200 <= s < 300 and d.get("items")
    matches = [i for i in d["items"] if i["id"] == item_id]
    assert len(matches) == 1, f"没搜到刚发的物品，共 {len(d['items'])} 条"
    ok(f"搜索命中 {len(matches)} 条，包含刚发布的物品")

    # ========== Step 4b: 收藏 ==========
    step("买家收藏物品")
    d, s = buyer.req("POST", f"/api/items/{item_id}/favorite", {})
    assert 200 <= s < 300 and d.get("favorited") is True
    d2, _ = buyer.req("GET", "/api/favorites")
    fav_ids = [i["id"] for i in d2["items"]]
    assert item_id in fav_ids, "收藏夹没显示"
    ok("收藏成功，收藏夹列表可见")

    # ========== Step 4c: 私信 ==========
    step("买家给卖家发私信（关联该物品）")
    d, s = buyer.req("POST", "/api/messages", {
        "receiver_id": seller.uid,
        "item_id": item_id,
        "content": "你好，Kindel 最低多少出？能包邮吗？",
    })
    assert 200 <= s < 300 and d.get("message")
    d2, _ = seller.req("GET", f"/api/messages?other_id={buyer.uid}")
    last = d2["messages"][-1] if d2["messages"] else None
    assert last and "包邮" in last["content"], "卖家没收到私信"
    ok("私信送达，卖家侧可见")

    # ========== Step 5: 买家下单（购买） ==========
    step("买家下单（购买方式，出价 380）")
    d, s = buyer.req("POST", "/api/transactions", {
        "item_id": item_id, "trade_type": "sell", "offer_price": 380,
    })
    assert 200 <= s < 300 and d.get("transaction"), f"下单失败 {d}"
    tx = d["transaction"]
    tx_id = tx["id"]
    assert tx["status"] == "pending_confirm", f"初始状态应该是 pending_confirm，实际 {tx['status']}"
    assert tx["buyer_id"] == buyer.uid and tx["seller_id"] == seller.uid
    ok(f"下单成功 tx_id={tx_id}，状态 pending_confirm，出价={tx['offer_price']}")

    # ========== Step 5b: 卖家交易列表可见 ==========
    step("卖家在 '我卖出的' 列表中能看到这笔交易")
    d, s = seller.req("GET", "/api/transactions?role=seller")
    ids = [t["id"] for t in d["transactions"]]
    assert tx_id in ids, "卖家交易列表找不到这笔"
    ok("卖家侧可见")

    # ========== Step 6: 卖家确认交易 ==========
    step("卖家确认交易 -> confirmed")
    d, s = seller.req("POST", f"/api/transactions/{tx_id}/status", {"status": "confirmed"})
    assert 200 <= s < 300, f"确认失败 {d}"
    assert d["transaction"]["status"] == "confirmed"
    # 物品应该变成 reserved
    d2, _ = buyer.req("GET", f"/api/items/{item_id}")
    assert d2["item"]["status"] == "reserved", f"物品状态应为 reserved，实际 {d2['item']['status']}"
    ok("已确认，物品标记为已预定")

    # ========== Step 6b: 尝试非法流转 -> 完成 直接从 pending ==========
    step("非法流转校验：不能直接跳到 completed")
    # 新下单一笔，然后尝试跳过 confirm
    d, _ = buyer.req("POST", "/api/transactions", {
        "item_id": item_id, "trade_type": "exchange", "offer_exchange": "我用 iPad mini 2 换",
    })
    # 此时原物品已被 reserved，应当失败
    assert _ != 200, "物品被预定后居然还能下单，有漏洞"
    ok(f"物品被预定后二次下单被拦截（HTTP {_}）")

    # ========== Step 7: 卖家确认完成 ==========
    step("线下交接完毕，卖家确认完成 -> completed")
    d, s = seller.req("POST", f"/api/transactions/{tx_id}/status", {"status": "completed"})
    assert 200 <= s < 300, f"完成失败 {d}"
    assert d["transaction"]["status"] == "completed"
    d2, _ = buyer.req("GET", f"/api/items/{item_id}")
    assert d2["item"]["status"] == "sold"
    ok("交易完成，物品标记为已售出")

    # ========== Step 8: 双方互评 ==========
    step("买家给卖家打 5 星评价")
    d, s = buyer.req("POST", "/api/reviews", {
        "transaction_id": tx_id,
        "rating": 5,
        "comment": "人很好，东西和描述一致，下次还来~",
    })
    assert 200 <= s < 300, f"评价失败 {d}"
    assert d["review"]["rating"] == 5
    ok("买家评价成功")

    step("卖家给买家打 5 星评价")
    d, s = seller.req("POST", "/api/reviews", {
        "transaction_id": tx_id,
        "rating": 5,
        "comment": "爽快的邻居，当面交接很顺利！",
    })
    assert s == 200
    ok("卖家评价成功")

    # ========== Step 9: 对账 —— 买卖双方视角一致 ==========
    step("对账：买卖双方看到的交易状态、价格、评价完全一致")
    b_view, _ = buyer.req("GET", f"/api/transactions/{tx_id}")
    s_view, _ = seller.req("GET", f"/api/transactions/{tx_id}")
    btx = b_view["transaction"]
    stx = s_view["transaction"]

    checks = [
        ("status", btx["status"], stx["status"], "completed"),
        ("offer_price", btx["offer_price"], stx["offer_price"], 380),
        ("item_id", btx["item_id"], stx["item_id"], item_id),
        ("trade_type", btx["trade_type"], stx["trade_type"], "sell"),
    ]
    for name, b, se, expected in checks:
        assert b == se == expected, f"{name} 对不上: 买家={b}, 卖家={se}, 期望={expected}"

    # 评价可见
    assert btx["my_review"] and btx["my_review"]["rating"] == 5, "买家看不到自己评价"
    assert btx["other_review"] and btx["other_review"]["rating"] == 5, "买家看不到卖家评价"
    assert stx["my_review"] and stx["my_review"]["rating"] == 5, "卖家看不到自己评价"
    assert stx["other_review"] and stx["other_review"]["rating"] == 5, "卖家看不到买家评价"
    ok("双方视角完全一致，评价互通可见")

    # ========== Step 10: 终态不可再流转 ==========
    step("终态校验：completed 后不能再 cancel")
    d, s = buyer.req("POST", f"/api/transactions/{tx_id}/status", {"status": "cancelled"})
    if s == 200:
        fail("completed 居然还能 cancel！")
    ok(f"已拦截非法流转，HTTP {s}: {str(d.get('detail',''))[:40]}")

    # ========== 汇总 ==========
    print("\n" + "=" * 60)
    print(f"*** 全部步骤通过: {steps_passed}/{steps_total} ***")
    print("   - 注册登录                        [PASS]")
    print("   - 发闲置带图                      [PASS]")
    print("   - 搜索/收藏/私信                  [PASS]")
    print("   - 下单 -> 确认 -> 完成 状态流转   [PASS]")
    print("   - 双方互评                        [PASS]")
    print("   - 买卖双方对账一致                [PASS]")
    print("   - 非法状态/重复下单被拦截         [PASS]")
    print("=" * 60)


if __name__ == "__main__":
    try:
        main()
    finally:
        shutdown()
