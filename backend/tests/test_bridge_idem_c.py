"""争用失败测：双装载并发顶锁时不得各留完整收据。

两线程同时走手工装载同一源交易哈希，在「检查金额」处用栅栏对齐，
让两边都越过重复检查再进写口。修复前各插一行完整收据（双双待证），
本测先红。修复后须一行首装 + 一条折影，贯验不得重复计金额。
"""
import threading

import pytest

HASH = "0xidemc0ffee1234567890abcdef1234567890ab"
AMOUNT = 33.3


async def _login(client):
    res = await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
    assert res.status == 200, await res.text()


@pytest.mark.asyncio
async def test_并发双请求顶锁只留一行首装(app_client, monkeypatch):
    client = await app_client()
    try:
        await _login(client)
        from app.services import 锁定 as 锁定服
        from app.services import 校验 as 校
        from app.services import 贯验 as 贯验服

        before = 贯验服.预览("CR-ETH-BSC")

        栅栏 = threading.Barrier(2)
        原检查金额 = 校.检查金额

        def 对齐检查金额(值):
            v = 原检查金额(值)
            try:
                栅栏.wait(timeout=5)
            except threading.BrokenBarrierError:
                pass
            return v

        monkeypatch.setattr(校, "检查金额", 对齐检查金额)

        结果 = []

        def 装载(标签):
            try:
                行 = 锁定服.手工装载({
                    "走廊编号": "CR-ETH-BSC",
                    "源交易哈希": HASH,
                    "金额": AMOUNT,
                    "锁定高度": 310001,
                    "备注": 标签,
                })
                结果.append((标签, "ok", 行))
            except Exception as exc:  # noqa: BLE001
                结果.append((标签, "err", str(exc)))

        线程们 = [threading.Thread(target=装载, args=(f"并{ i }",)) for i in range(2)]
        for t in 线程们:
            t.start()
        for t in 线程们:
            t.join(timeout=15)

        assert len(结果) == 2, f"两线程都要返回：{结果}"
        oks = [r for r in 结果 if r[1] == "ok"]
        assert len(oks) == 2, f"两请求都应以折叠/首装收场，不得报错：{结果}"
        首装 = [r for r in oks if not r[2].get("折叠")]
        折叠 = [r for r in oks if r[2].get("折叠")]
        assert len(首装) == 1 and len(折叠) == 1, f"须一装一折：{结果}"
        assert 首装[0][2]["编号"] == 折叠[0][2]["编号"], "折叠必须落回首装行"
        assert "折叠" in str(折叠[0][2].get("折叠说明", "")), "折叠返回要带中文"

        data = await (await client.get("/api/locks")).json()
        rows = [x for x in data["列表"] if x["源交易哈希"] == HASH]
        assert len(rows) == 1, f"并发后同哈希仍只允许一行锁定收据，实际 {len(rows)}"
        assert rows[0]["折叠次数"] == 1
        folds = [f for f in (data.get("折叠") or []) if f["源交易哈希"] == HASH]
        assert len(folds) == 1, f"应只留一条折影：{folds}"
        assert folds[0]["首装编号"] == rows[0]["编号"]
        assert folds[0]["状态"] == "归档"

        # 双写联查：账册一哈希一行，且指向首装
        账册 = data.get("账册") or []
        mine = [a for a in 账册 if a["源交易哈希"] == HASH]
        assert len(mine) == 1 and mine[0]["首装编号"] == rows[0]["编号"], f"账册未对齐：{账册}"

        # 影子分流：正式锁定合计只增一份金额，折影另表统计
        after = 贯验服.预览("CR-ETH-BSC")
        assert abs((after["锁定合计"] - before["锁定合计"]) - AMOUNT) < 1e-9, (
            f"贯验锁定合计被重复计：{before} -> {after}"
        )
        assert after.get("折影条数", 0) == 1, f"折影应单独统计而非并入正式：{after}"
        assert after.get("折影合计", 0.0) == AMOUNT

        batches = data["批次"]
        assert any(int(b.get("折叠数", 0)) >= 1 for b in batches), f"装载批卡缺折叠数：{batches}"
    finally:
        await client.close()
