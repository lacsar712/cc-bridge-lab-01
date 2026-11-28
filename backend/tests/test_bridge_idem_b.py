"""失败测乙：校验不得把重复锁影误标首装绿。

折叠出来的锁影是只读归档，不是第二条首装锁定；证明核验只能落到真正首装行，
且首行转绿时折影必须仍是归档色、不可被当作「通过」粉饰。
修复前没有折叠记录这个概念，本测取锁影编号去核验会直接抛「锁定收据不存在」以外的
路径不可控；先红。
"""
import pytest

HASH = "0xidemffeeddccbbaa99887766554433221100"
FIXTURE = "锁定样例_同哈希双装.json"


async def _login(client):
    res = await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
    assert res.status == 200, await res.text()


@pytest.mark.asyncio
async def test_校验不把重复锁影标绿(app_client, monkeypatch):
    client = await app_client()
    try:
        await _login(client)
        # 先装一次事故夹具制造锁影
        r = await client.post("/api/locks/fixture", json={"走廊编号": "CR-ETH-BSC", "夹具名": FIXTURE})
        assert r.status == 200, await r.text()

        data = await (await client.get("/api/locks")).json()
        fold = [f for f in (data.get("折叠") or []) if f["源交易哈希"] == "0xidema1a2b3c4d5e6f708192a3b4c5d6e7f8"][0]
        assert fold["状态"] in ("归档", "影子", "折叠"), f"折影状态应为归档类：{fold}"

        # 1) 拿锁影编号去核验：必须被挡，不得写成证明通过
        bad = await client.post("/api/proofs/verify", json={
            "锁定编号": fold["编号"],
            "默克尔根": "0xrootidemaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "见证摘要": "witness-idem-abcdefghijklmnopqrstuvwxyz0123",
            "通过": True,
        })
        assert bad.status == 400, f"锁影不可核验，实际 {bad.status}: {await bad.text()}"
        err = (await bad.json())["错误"]
        assert ("折叠" in err) or ("影子" in err) or ("归档" in err), f"错误应点明折影：{err}"

        # 2) 真首装核验通过后，锁影仍不得变绿
        real = next(x for x in data["列表"] if x["源交易哈希"] == "0xidema1a2b3c4d5e6f708192a3b4c5d6e7f8")
        ok = await client.post("/api/proofs/verify", json={
            "锁定编号": real["编号"],
            "默克尔根": "0xrootidembbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            "见证摘要": "witness-idem-bcdefghijklmnopqrstuvwxyz01234",
            "通过": True,
        })
        assert ok.status == 200, await ok.text()

        data2 = await (await client.get("/api/locks")).json()
        row2 = next(x for x in data2["列表"] if x["编号"] == real["编号"])
        assert row2["状态"] == "已证"
        folds2 = [f for f in (data2.get("折叠") or []) if f["源交易哈希"] == row2["源交易哈希"]]
        assert all(f["状态"] in ("归档", "影子", "折叠") for f in folds2), f"折影被误标绿：{folds2}"

        # 3) 证明列表里不得出现指向锁影的「通过」证明
        proofs = (await (await client.get("/api/proofs")).json())["列表"]
        assert not any(p["锁定编号"] == fold["编号"] for p in proofs), "不得为折影写证明单"

        # 4) 校验服务本身对折影编号也要硬拒（绕过路由直调）
        from app.services import 证明 as 证明服
        with pytest.raises(ValueError):
            证明服.核验({"锁定编号": fold["编号"], "默克尔根": "0xrootidemccccccccccccccccccccccccccccccc",
                         "见证摘要": "witness-idem-cdefghijklmnopqrstuvwxyz012345"},
                        "值班甲")
    finally:
        await client.close()
