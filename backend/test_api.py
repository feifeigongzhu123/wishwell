# -*- coding: utf-8 -*-
"""WishWell API 测试。运行：python -m pytest -q backend/test_api.py"""
import base64
import os
import sqlite3
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="wishwell-test-")
os.environ["WISHWELL_DATA"] = TMP
os.environ["WISHWELL_DB"] = os.path.join(TMP, "wishwell.db")
os.environ["WISHWELL_SECRET"] = base64.urlsafe_b64encode(b"w" * 32).decode("ascii")
os.environ["WISHWELL_ADMIN_TOKEN"] = "test-admin"

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi.testclient import TestClient  # noqa: E402

import security  # noqa: E402
from app import app  # noqa: E402

ADMIN = {"X-Admin-Token": "test-admin"}


def auth(token):
    return {"Authorization": "Bearer " + token}


def open_book(client, nickname, password):
    return client.post("/api/open", json={"nickname": nickname, "password": password})


def test_all():
    with TestClient(app) as client:
        # 昵称 + 密码都是必填
        assert open_book(client, "小明", "").status_code == 400
        assert open_book(client, "小明", "123").status_code == 400

        # 创建
        res = open_book(client, "小明", "pass1234")
        assert res.status_code == 200, res.text
        a = res.json()
        assert a["created"] is True
        assert a["state"]["user"]["nickname"] == "小明"
        assert a["state"]["user"]["has_password"] is True
        assert a["state"]["can_wish"] is True
        token = a["token"]

        # 许愿
        res = client.post("/api/wishes", headers=auth(token), json={"text": "逢考必过，下笔如有神 ⭐"})
        assert res.status_code == 200, res.text
        wish_id = res.json()["wish"]["id"]
        assert res.json()["wish"]["nickname"] == "小明"
        assert client.get("/api/state", headers=auth(token)).json()["can_wish"] is False

        # 同一本愿望册当天不能再许
        assert client.post("/api/wishes", headers=auth(token), json={"text": "第二个愿望"}).status_code == 409

        # 另一本愿望册可以许（每日按愿望册）
        res = open_book(client, "小华", "pass5678")
        assert res.status_code == 200
        b = res.json()
        assert b["state"]["can_wish"] is True
        assert client.post("/api/wishes", headers=auth(b["token"]), json={"text": "另一本的愿望"}).status_code == 200

        # 新会话打开小明：密码正确能看到，但当天已许
        res = open_book(client, "小明", "pass1234")
        assert res.status_code == 200
        c = res.json()
        assert c["created"] is False
        assert len(c["state"]["wishes"]) == 1
        assert c["state"]["can_wish"] is False

        # 密码错误
        assert open_book(client, "小明", "wrongpass").status_code == 401
        assert open_book(client, "小明", "").status_code == 400

        # 密文落库
        conn = sqlite3.connect(os.environ["WISHWELL_DB"])
        row = conn.execute("SELECT user_id, nickname, payload FROM wishes WHERE id=?", (wish_id,)).fetchone()
        conn.close()
        assert row[1] == "小明" and "逢考必过" not in row[2]
        assert security.Vault().decrypt_obj(row[2], f"{row[0]}:{wish_id}")["text"].startswith("逢考必过")

        # 敏感词封禁
        res = open_book(client, "青禾", "pass9999")
        t5 = res.json()["token"]
        for i, sample in enumerate(["傻 逼", "傻*逼", "S B", "Fu~ck"]):
            r = client.post("/api/wishes", headers=auth(t5), json={"text": sample})
            assert r.status_code == 422
            detail = r.json()["detail"]
            assert detail["strikes"] == i + 1
            if i < 3:
                assert detail["banned"] is False
        assert detail["banned"] is True
        assert client.get("/api/state", headers=auth(t5)).status_code == 403

        # 后台解封
        users = client.get("/api/admin/users", headers=ADMIN).json()["items"]
        u5 = next(u for u in users if u["nickname"] == "青禾")
        assert u5["has_password"] is True
        assert client.post(f"/api/admin/users/{u5['id']}/ban", headers=ADMIN, json={"banned": False}).status_code == 200
        assert client.get("/api/state", headers=auth(t5)).status_code == 200

        # 标记审查 + 删除
        res = client.post("/api/wishes", headers=auth(t5), json={"text": "最近真的不想活了"})
        assert res.status_code == 200, res.text
        fid = res.json()["wish"]["id"]
        flagged = client.get("/api/admin/wishes", headers=ADMIN, params={"flagged": "true"}).json()["items"]
        assert any(x["id"] == fid and "自我伤害" in x["flag_reason"] for x in flagged)
        assert client.delete(f"/api/admin/wishes/{fid}", headers=ADMIN).status_code == 200

        # 删愿望不重置当日机会；后台重置后可再许
        assert client.post("/api/wishes", headers=auth(t5), json={"text": "新愿望"}).status_code == 409
        assert client.post(f"/api/admin/users/{u5['id']}/reset-day", headers=ADMIN).status_code == 200
        assert client.post("/api/wishes", headers=auth(t5), json={"text": "新愿望"}).status_code == 200

        # 删除愿望册后令牌失效
        assert client.delete(f"/api/admin/users/{u5['id']}", headers=ADMIN).status_code == 200
        assert client.get("/api/state", headers=auth(t5)).status_code == 401

        ov = client.get("/api/admin/overview", headers=ADMIN).json()["overview"]
        assert ov["users"] >= 2 and ov["wishes"] >= 2
        assert client.get("/api/admin/overview").status_code == 401
