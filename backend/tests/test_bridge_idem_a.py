"""失败测甲：同哈希双装载必须折叠进首行，禁止双双待证。

事故夹具：锁定样例_同哈希双装.json 同一源交易哈希连续两条。
当前写口（修复前）只会在循环里「跳过」第二条，既不折叠、也无折影，
更不会在首行留下折叠中文，因此本测先红。
"""
import pytest

HASH = "0xidema1a2b3c4d5e6f708192a3b4c5d6e7f8"
FIXTURE = "锁定样例_同哈希双装.json"


async def _login(client):
    res = await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
    assert res.status == 200, await res.text()


@pytest.mark.asyncio
async def test_同哈希双装折叠进首行且五页一致(app_client):
    client = await app_client()
    try:
        await _login(client)

        # 夹具键同哈希双装载：同一文件里同哈希两条
        r = await client.post("/api/locks/fixture", json={"走廊编号": "CR-ETH-BSC", "夹具名": FIXTURE})
        assert r.status == 200, await r.text()
        first = await r.json()
        assert first["成功"] == 1, f"首装只应成功一条：{first}"
        assert first.get("折叠") == 1, f"第二条必须折叠：{first}"

        # 第二次再点同一装载（同哈希连点两次）
        r2 = await client.post("/api/locks/fixture", json={"走廊编号": "CR-ETH-BSC", "夹具名": FIXTURE})
        assert r2.status == 200, await r2.text()
        second = await r2.json()
        assert second["成功"] == 0, f"第二次不得再落锁定：{second}"
        assert second.get("折叠") == 2, f"第二次两条都应折叠：{second}"

        data = await (await client.get("/api/locks")).json()
        rows = [x for x in data["列表"] if x["源交易哈希"] == HASH]
        assert len(rows) == 1, f"同哈希只允许一行锁定收据，实际 {len(rows)}"
        row = rows[0]
        assert row["状态"] == "待证", "首行仍应待证，且不得多出第二条待证"
        assert row.get("折叠次数", 0) == 3, "连点两次共折叠三条（首装一次 + 重装两条）"
        assert "折叠" in str(row.get("折叠说明", "")), "首行要写出折叠中文"

        # 折影（折叠记录）可见且只读归档，不进锁定列表
        folds = data.get("折叠") or []
        mine = [f for f in folds if f["源交易哈希"] == HASH]
        assert len(mine) == 3, f"连点两次应留三条折影：{folds}"
        assert all(f["首装编号"] == row["编号"] for f in mine)
        assert all(f["状态"] == "归档" for f in mine)

        # 装载批卡必须写得出折叠中文
        batches = data["批次"]
        assert any("折叠" in b["状态"] for b in batches), f"装载批卡缺少折叠中文：{batches}"
        assert any(int(b.get("折叠数", 0)) >= 1 for b in batches)

        # 五页串联：总览水位 / 走廊名册 / 锁定装载 / 证明核验 / 铸入账
        ov = await (await client.get("/api/overview")).json()
        assert ov["概览"]["锁定待证"] >= 1
        water = [w for w in ov["走廊水位"] if w["编号"] == "CR-ETH-BSC"]
        assert water and water[0]["锁定数"] >= 1
        corridors = await (await client.get("/api/corridors")).json()
        assert any(c["编号"] == "CR-ETH-BSC" for c in corridors["列表"])
        proofs = await (await client.get("/api/proofs")).json()
        assert isinstance(proofs["列表"], list)
        mints = await (await client.get("/api/mints")).json()
        assert isinstance(mints["列表"], list)
    finally:
        await client.close()
