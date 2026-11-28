"""源链锁定收据装载与查询。

同哈希锁定幂等（骨签 bridge-01）：一源交易哈希只允许一张首装锁定收据。
重复装载不落第二行，折叠进首行，并在只读影子归档「折叠记录」留一条折影；
幂等账册以源交易哈希为主键，是互斥唯一真源。列表只读首装行，折影单列。
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from app.db import 夹具目录, 连接
from app.services import 走廊 as 走廊服
from app.services import 桥规 as 规
from app.services import 校验 as 校
from app.services.时间 import 此刻


def 列表(走廊编号: str | None = None, 状态: str | None = None) -> list[dict]:
    conn = 连接()
    try:
        sql = "SELECT * FROM 锁定收据 WHERE 1=1"
        args: list = []
        if 走廊编号:
            sql += " AND 走廊编号=?"
            args.append(走廊编号)
        if 状态:
            sql += " AND 状态=?"
            args.append(状态)
        sql += " ORDER BY 装载于 DESC, 编号 DESC"
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def 取(编号: str) -> dict:
    conn = 连接()
    try:
        row = conn.execute("SELECT * FROM 锁定收据 WHERE 编号=?", (编号,)).fetchone()
        if not row:
            raise ValueError(f"锁定收据不存在：{编号}")
        return dict(row)
    finally:
        conn.close()


def 折叠记录列表(走廊编号: str | None = None) -> list[dict]:
    """只读影子归档：折影仅供装载批卡与对账归档，不并入锁定列表。"""
    conn = 连接()
    try:
        sql = (
            "SELECT f.*, l.走廊编号 AS 走廊编号 FROM 折叠记录 f "
            "JOIN 锁定收据 l ON l.编号 = f.首装编号 WHERE 1=1"
        )
        args: list = []
        if 走廊编号:
            sql += " AND l.走廊编号=?"
            args.append(走廊编号)
        sql += " ORDER BY f.折叠于 DESC, f.编号 DESC"
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def 幂等账册列表() -> list[dict]:
    conn = 连接()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM 幂等账册 ORDER BY 最近于 DESC"
        ).fetchall()]
    finally:
        conn.close()


def 是否折影(编号: str) -> bool:
    conn = 连接()
    try:
        return bool(conn.execute("SELECT 1 FROM 折叠记录 WHERE 编号=?", (编号,)).fetchone())
    finally:
        conn.close()


def _新编号() -> str:
    return "LK-" + uuid.uuid4().hex[:8].upper()


def _新批号() -> str:
    return "BAT-" + uuid.uuid4().hex[:6].upper()


def _新折号() -> str:
    return "FL-" + uuid.uuid4().hex[:8].upper()


def _幂等开() -> bool:
    return 规.是否开启("同哈希幂等", True)


def _首装查找(conn, 哈希: str):
    return conn.execute(
        "SELECT * FROM 锁定收据 WHERE 源交易哈希=? ORDER BY 装载于 ASC, 编号 ASC LIMIT 1",
        (哈希,),
    ).fetchone()


def _写首装(conn, 编号: str, 走廊编号: str, 批次号: str, 哈希: str,
          金额: float, 资产: str, 高度: int, 备注: str, ts: str) -> None:
    conn.execute(
        "INSERT INTO 锁定收据(编号, 走廊编号, 批次号, 源交易哈希, 金额, 资产符号, 锁定高度, 状态, 装载于, 备注) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (编号, 走廊编号, 批次号, 哈希, 金额, 资产, 高度, "待证", ts, 备注),
    )
    if _幂等开():
        conn.execute(
            "INSERT INTO 幂等账册(源交易哈希, 首装编号, 首装批次号, 折叠数, 首次于, 最近于) "
            "VALUES (?,?,?,?,?,?)",
            (哈希, 编号, 批次号, 0, ts, ts),
        )
def _折叠(conn, 哈希: str, 首, 重复批次号: str, 金额: float, 资产: str,
         高度: int, 备注: str, ts: str) -> dict:
    """把重复锁定折进首行：写只读折影、累加首行折叠计数与中文命运、上账册。"""
    说明 = f"同哈希重复装载已折叠进首行（首装 {首['编号']}）"
    conn.execute(
        "INSERT INTO 折叠记录(编号, 源交易哈希, 首装编号, 首装批次号, 重复批次号, 金额, 资产符号, 锁定高度, 状态, 折叠于, 备注) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (_新折号(), 哈希, 首["编号"], 首["批次号"], 重复批次号, 金额, 资产, 高度, "归档", ts, 备注),
    )
    conn.execute(
        "UPDATE 锁定收据 SET 折叠次数=折叠次数+1, 折叠说明=? WHERE 编号=?",
        (说明, 首["编号"]),
    )
    conn.execute(
        "UPDATE 幂等账册 SET 折叠数=折叠数+1, 最近于=? WHERE 源交易哈希=?",
        (ts, 哈希),
    )
    return {"折叠": True, "首装编号": 首["编号"], "折叠说明": 说明}


def 手工装载(payload: dict) -> dict:
    走廊编号 = str(payload.get("走廊编号", "")).strip()
    走廊 = 走廊服.取(走廊编号)
    if 走廊["状态"] != "启用":
        raise ValueError("停用走廊不能装载锁定")
    哈希 = 校.检查哈希(str(payload.get("源交易哈希", "")), "源交易哈希")
    金额 = 校.检查金额(payload.get("金额"))
    资产 = str(payload.get("资产符号") or 走廊["资产符号"]).strip()
    if 资产 != 走廊["资产符号"]:
        raise ValueError("资产符号必须与走廊一致")
    高度 = int(payload.get("锁定高度", 0))
    if 高度 < 1:
        raise ValueError("锁定高度须为正整数")
    备注 = str(payload.get("备注", "")).strip()
    批次号 = str(payload.get("批次号") or "").strip()
    批次号 = 批次号 if 批次号.startswith("BAT-") else _新批号()
    conn = 连接()
    try:
        conn.execute("BEGIN IMMEDIATE")
        ts = 此刻()
        首 = _首装查找(conn, 哈希) if _幂等开() else None
        if 首 is not None:
            折叠结果 = _折叠(conn, 哈希, 首, 批次号, 金额, 资产, 高度, 备注, ts)
            编号 = 首["编号"]
        else:
            编号 = _新编号()
            _写首装(conn, 编号, 走廊编号, 批次号, 哈希, 金额, 资产, 高度, 备注, ts)
            折叠结果 = None
        conn.execute(
            "INSERT INTO 装载批(编号, 走廊编号, 夹具名, 条数, 状态, 装载于, 折叠数) VALUES (?,?,?,?,?,?,?)",
            (批次号, 走廊编号, "手工", 0 if 折叠结果 else 1,
             "折叠" if 折叠结果 else "完成", ts, 1 if 折叠结果 else 0),
        )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
    行 = 取(编号)
    if 折叠结果:
        行["折叠"] = True
        行["首装编号"] = 折叠结果["首装编号"]
        行["折叠说明"] = 折叠结果["折叠说明"]
    return 行


def 从夹具装载(走廊编号: str, 夹具名: str) -> dict:
    走廊 = 走廊服.取(走廊编号)
    if 走廊["状态"] != "启用":
        raise ValueError("停用走廊不能装载")
    path = Path(夹具目录) / 夹具名
    if not path.is_file():
        raise ValueError(f"夹具不存在：{夹具名}")
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("锁定列表") or data.get("items") or []
    if not isinstance(items, list) or not items:
        raise ValueError("夹具里没有锁定列表")
    批次号 = _新批号()
    成功 = 0
    折叠数 = 0
    跳过 = []
    新建 = []
    折叠明细 = []
    conn = 连接()
    try:
        conn.execute("BEGIN IMMEDIATE")
        for it in items:
            哈希 = 校.检查哈希(str(it.get("源交易哈希", "")), "源交易哈希")
            金额 = 校.检查金额(it.get("金额"))
            资产 = str(it.get("资产符号") or 走廊["资产符号"]).strip()
            if 资产 != 走廊["资产符号"]:
                跳过.append({"源交易哈希": 哈希, "原因": "资产不符"})
                continue
            高度 = int(it.get("锁定高度", 0))
            if 高度 < 1:
                跳过.append({"源交易哈希": 哈希, "原因": "高度非法"})
                continue
            备注 = str(it.get("备注", "")).strip()
            ts = 此刻()
            首 = _首装查找(conn, 哈希) if _幂等开() else None
            if 首 is not None:
                折叠结果 = _折叠(conn, 哈希, 首, 批次号, 金额, 资产, 高度, 备注, ts)
                折叠数 += 1
                折叠明细.append({"源交易哈希": 哈希, "首装编号": 首["编号"], **折叠结果})
                continue
            编号 = _新编号()
            _写首装(conn, 编号, 走廊编号, 批次号, 哈希, 金额, 资产, 高度, 备注, ts)
            新建.append(编号)
            成功 += 1
        状态 = "完成·折叠" if (成功 and 折叠数) else ("完成" if 成功 else ("折叠" if 折叠数 else "空批"))
        conn.execute(
            "INSERT INTO 装载批(编号, 走廊编号, 夹具名, 条数, 状态, 装载于, 折叠数) VALUES (?,?,?,?,?,?,?)",
            (批次号, 走廊编号, 夹具名, 成功, 状态, 此刻(), 折叠数),
        )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"批次号": 批次号, "成功": 成功, "折叠": 折叠数, "新建": 新建,
            "折叠明细": 折叠明细, "跳过": 跳过}


def 装载批列表() -> list[dict]:
    conn = 连接()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM 装载批 ORDER BY 装载于 DESC").fetchall()]
    finally:
        conn.close()


def 改备注(编号: str, 备注: str) -> dict:
    取(编号)
    conn = 连接()
    try:
        conn.execute("UPDATE 锁定收据 SET 备注=? WHERE 编号=?", (备注.strip(), 编号))
        conn.commit()
    finally:
        conn.close()
    return 取(编号)
