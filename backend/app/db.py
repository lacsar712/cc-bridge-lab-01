"""SQLite 连接。测试可改写库路径。"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

数据目录 = Path(os.environ.get("数据目录", Path(__file__).resolve().parent.parent / "data"))
夹具目录 = Path(os.environ.get("夹具目录", Path(__file__).resolve().parent.parent.parent / "fixtures"))
库路径 = 数据目录 / "桥索.db"


def 连接() -> sqlite3.Connection:
    数据目录.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(库路径, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS 用户 (
  账号 TEXT PRIMARY KEY,
  密码 TEXT NOT NULL,
  显示名 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS 会话 (
  令牌 TEXT PRIMARY KEY,
  账号 TEXT NOT NULL,
  过期于 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS 走廊 (
  编号 TEXT PRIMARY KEY,
  名称 TEXT NOT NULL,
  源链 TEXT NOT NULL,
  目标链 TEXT NOT NULL,
  资产符号 TEXT NOT NULL,
  超时小时 INTEGER NOT NULL DEFAULT 24,
  状态 TEXT NOT NULL,
  备注 TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS 锁定收据 (
  编号 TEXT PRIMARY KEY,
  走廊编号 TEXT NOT NULL,
  批次号 TEXT NOT NULL,
  源交易哈希 TEXT NOT NULL,
  金额 REAL NOT NULL,
  资产符号 TEXT NOT NULL,
  锁定高度 INTEGER NOT NULL,
  状态 TEXT NOT NULL,
  装载于 TEXT NOT NULL,
  备注 TEXT NOT NULL DEFAULT '',
  折叠次数 INTEGER NOT NULL DEFAULT 0,
  折叠说明 TEXT NOT NULL DEFAULT '',
  FOREIGN KEY (走廊编号) REFERENCES 走廊(编号)
);

CREATE TABLE IF NOT EXISTS 证明单 (
  编号 TEXT PRIMARY KEY,
  锁定编号 TEXT NOT NULL,
  默克尔根 TEXT NOT NULL,
  见证摘要 TEXT NOT NULL,
  核验人 TEXT NOT NULL,
  状态 TEXT NOT NULL,
  核验于 TEXT NOT NULL,
  备注 TEXT NOT NULL DEFAULT '',
  FOREIGN KEY (锁定编号) REFERENCES 锁定收据(编号)
);

CREATE TABLE IF NOT EXISTS 铸入账 (
  编号 TEXT PRIMARY KEY,
  锁定编号 TEXT NOT NULL,
  目标交易哈希 TEXT NOT NULL,
  金额 REAL NOT NULL,
  资产符号 TEXT NOT NULL,
  状态 TEXT NOT NULL,
  铸入于 TEXT NOT NULL,
  备注 TEXT NOT NULL DEFAULT '',
  FOREIGN KEY (锁定编号) REFERENCES 锁定收据(编号)
);

CREATE TABLE IF NOT EXISTS 回退匣 (
  编号 TEXT PRIMARY KEY,
  锁定编号 TEXT NOT NULL UNIQUE,
  原因 TEXT NOT NULL,
  金额 REAL NOT NULL,
  状态 TEXT NOT NULL,
  入匣于 TEXT NOT NULL,
  备注 TEXT NOT NULL DEFAULT '',
  FOREIGN KEY (锁定编号) REFERENCES 锁定收据(编号)
);

CREATE TABLE IF NOT EXISTS 贯验报告 (
  编号 TEXT PRIMARY KEY,
  走廊编号 TEXT NOT NULL,
  业务日 TEXT NOT NULL,
  锁定合计 REAL NOT NULL,
  铸入合计 REAL NOT NULL,
  回退合计 REAL NOT NULL,
  差额 REAL NOT NULL,
  结论 TEXT NOT NULL,
  生成于 TEXT NOT NULL,
  FOREIGN KEY (走廊编号) REFERENCES 走廊(编号)
);

CREATE TABLE IF NOT EXISTS 桥规 (
  键 TEXT PRIMARY KEY,
  值 TEXT NOT NULL,
  说明 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS 装载批 (
  编号 TEXT PRIMARY KEY,
  走廊编号 TEXT NOT NULL,
  夹具名 TEXT NOT NULL,
  条数 INTEGER NOT NULL,
  状态 TEXT NOT NULL,
  装载于 TEXT NOT NULL,
  折叠数 INTEGER NOT NULL DEFAULT 0
);

-- 幂等账册：一源交易哈希一行，记下首装指纹。它是同哈希互斥的唯一真源，
-- 与锁定收据在同一事务里写，读引用以首装编号为准。
CREATE TABLE IF NOT EXISTS 幂等账册 (
  源交易哈希 TEXT PRIMARY KEY,
  首装编号 TEXT NOT NULL,
  首装批次号 TEXT NOT NULL,
  折叠数 INTEGER NOT NULL DEFAULT 0,
  首次于 TEXT NOT NULL,
  最近于 TEXT NOT NULL,
  FOREIGN KEY (首装编号) REFERENCES 锁定收据(编号)
);

-- 折叠记录：重复装载的只读影子归档。只追加，永不被锁定列表 / 铸入 / 贯验读入，
-- 只供装载批卡与对账归档单列折影口径。
CREATE TABLE IF NOT EXISTS 折叠记录 (
  编号 TEXT PRIMARY KEY,
  源交易哈希 TEXT NOT NULL,
  首装编号 TEXT NOT NULL,
  首装批次号 TEXT NOT NULL,
  重复批次号 TEXT NOT NULL,
  金额 REAL NOT NULL,
  资产符号 TEXT NOT NULL,
  锁定高度 INTEGER NOT NULL,
  状态 TEXT NOT NULL DEFAULT '归档',
  折叠于 TEXT NOT NULL,
  备注 TEXT NOT NULL DEFAULT '',
  FOREIGN KEY (首装编号) REFERENCES 锁定收据(编号)
);

-- 库级互斥：幂等开启时任何通道给同一源交易哈希落下第二张锁定收据都直接拒。
-- 兜住绕过服务层的写口；服务层在 BEGIN IMMEDIATE 下先查后写，命中则折叠。
CREATE TRIGGER IF NOT EXISTS 拒重源哈希
BEFORE INSERT ON 锁定收据
WHEN EXISTS (
  SELECT 1 FROM 锁定收据 WHERE 源交易哈希 = NEW.源交易哈希
) AND EXISTS (
  SELECT 1 FROM 桥规 WHERE 键 = '同哈希幂等' AND 值 IN ('开','是','1','true','True')
)
BEGIN
  SELECT RAISE(ABORT, '同哈希锁定幂等：源交易哈希已有首装');
END;
"""


def _列集(conn: sqlite3.Connection, 表: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({表})").fetchall()}


def _迁移(conn: sqlite3.Connection) -> None:
    """老库补列并回填幂等账册，保留既有数据不丢。"""
    锁列 = _列集(conn, "锁定收据")
    if "折叠次数" not in 锁列:
        conn.execute("ALTER TABLE 锁定收据 ADD COLUMN 折叠次数 INTEGER NOT NULL DEFAULT 0")
    if "折叠说明" not in 锁列:
        conn.execute("ALTER TABLE 锁定收据 ADD COLUMN 折叠说明 TEXT NOT NULL DEFAULT ''")
    if "折叠数" not in _列集(conn, "装载批"):
        conn.execute("ALTER TABLE 装载批 ADD COLUMN 折叠数 INTEGER NOT NULL DEFAULT 0")

    # 以装载于最早的一行为首装，回填账册；把重复行折叠进首行。
    rows = conn.execute(
        "SELECT 编号, 批次号, 源交易哈希, 金额, 资产符号, 锁定高度, 装载于 "
        "FROM 锁定收据 ORDER BY 装载于 ASC, 编号 ASC"
    ).fetchall()
    已见: dict[str, sqlite3.Row] = {}
    for r in rows:
        h = r["源交易哈希"]
        if h not in 已见:
            已见[h] = r
            if not conn.execute("SELECT 1 FROM 幂等账册 WHERE 源交易哈希=?", (h,)).fetchone():
                conn.execute(
                    "INSERT INTO 幂等账册(源交易哈希, 首装编号, 首装批次号, 折叠数, 首次于, 最近于) "
                    "VALUES (?,?,?,?,?,?)",
                    (h, r["编号"], r["批次号"], 0, r["装载于"], r["装载于"]),
                )
            continue
        首 = 已见[h]
        if not conn.execute("SELECT 1 FROM 折叠记录 WHERE 源交易哈希=? AND 首装编号=?", (h, r["编号"])).fetchone():
            conn.execute(
                "INSERT INTO 折叠记录(编号, 源交易哈希, 首装编号, 首装批次号, 重复批次号, 金额, 资产符号, 锁定高度, 状态, 折叠于, 备注) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                ("FOLD-" + h[-10:].upper() + "-" + r["编号"][-4:], h, 首["编号"],
                 r["批次号"], r["编号"], r["金额"], r["资产符号"], r["锁定高度"], "归档", r["装载于"],
                 "迁移折叠（原 " + r["编号"] + "）"),
            )
            conn.execute(
                "UPDATE 幂等账册 SET 折叠数=折叠数+1, 最近于=? WHERE 源交易哈希=?",
                (r["装载于"], h),
            )
            conn.execute(
                "UPDATE 锁定收据 SET 折叠次数=折叠次数+1, 折叠说明=? WHERE 编号=?",
                ("同哈希重复装载已折叠进首行（迁移）", 首["编号"]),
            )
        # 下游单据一律改挂首行，保留审计痕迹，再删重复锁定行。
        标记 = "；迁移自重复锁定 " + r["编号"]
        for 表 in ("证明单", "铸入账", "回退匣"):
            conn.execute(
                f"UPDATE {表} SET 锁定编号=?, 备注 = COALESCE(备注,'') || ? WHERE 锁定编号=?",
                (首["编号"], 标记, r["编号"]),
            )
        conn.execute("DELETE FROM 锁定收据 WHERE 编号=?", (r["编号"],))


def 建表(conn: sqlite3.Connection | None = None) -> None:
    own = conn is None
    if own:
        conn = 连接()
    assert conn is not None
    conn.executescript(SCHEMA)
    _迁移(conn)
    conn.commit()
    if own:
        conn.close()
