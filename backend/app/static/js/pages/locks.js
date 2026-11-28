import { api, badge, esc, mountShell } from "../api.js";

async function refresh() {
  const data = await api("/api/locks");
  document.getElementById("tb").innerHTML = data.列表.map((r) => `
    <tr>
      <td>${esc(r.编号)}</td>
      <td>${esc(r.走廊编号)}</td>
      <td>${esc(r.批次号)}</td>
      <td class="mono">${esc(r.源交易哈希)}</td>
      <td>${esc(r.金额)} ${esc(r.资产符号)}</td>
      <td>${esc(r.锁定高度)}</td>
      <td>${badge(r.状态, window.__状态色)}${Number(r.折叠次数) > 0 ? ` <span class="badge mute">折叠 ${esc(r.折叠次数)}</span>` : ""}</td>
      <td>${esc(r.折叠说明 || "—")}</td>
      <td>${esc(r.装载于)}</td>
    </tr>`).join("") || "<tr><td colspan=9>暂无</td></tr>";
  document.getElementById("bat").innerHTML = (data.批次 || []).slice(0, 12).map((b) => `
    <tr><td>${esc(b.编号)}</td><td>${esc(b.走廊编号)}</td><td>${esc(b.夹具名)}</td><td>${esc(b.条数)}</td>
    <td>${Number(b.折叠数) > 0 ? `<span class="badge mute">折叠 ${esc(b.折叠数)}</span>` : "—"}</td>
    <td>${esc(b.状态)}</td><td>${esc(b.装载于)}</td></tr>
  `).join("");
  const folds = data.折叠 || [];
  document.getElementById("fold").innerHTML = folds.slice(0, 16).map((f) => `
    <tr>
      <td class="mono">${esc(f.编号)}</td>
      <td class="mono">${esc(f.源交易哈希)}</td>
      <td>${esc(f.首装编号)}</td>
      <td>${esc(f.金额)} ${esc(f.资产符号)}</td>
      <td>${badge(f.状态, window.__状态色)}</td>
      <td>${esc(f.折叠于)}</td>
    </tr>`).join("") || "<tr><td colspan=6>暂无折叠</td></tr>";
}

async function main() {
  await mountShell("锁定");
  const corridors = (await api("/api/corridors")).列表.filter((c) => c.状态 === "启用");
  const fixtures = (await api("/api/fixtures")).列表;
  const opts = corridors.map((c) => `<option value="${esc(c.编号)}">${esc(c.编号)} · ${esc(c.名称)}</option>`).join("");
  const fopts = fixtures.map((f) => `<option value="${esc(f.文件名)}">${esc(f.文件名)}（${esc(f.条数)}）</option>`).join("");
  document.getElementById("main").innerHTML = `
    <div class="panel">
      <h2>手工装载</h2>
      <p class="提示">同哈希再次装载不落新行，折叠进首装行并在下方折影归档留一条只读记录。</p>
      <div class="row">
        <label>走廊<select id="走廊">${opts}</select></label>
        <label>源交易哈希<input id="哈希" class="mono" style="min-width:280px" placeholder="0x..." /></label>
        <label>金额<input id="金额" type="number" step="0.0001" /></label>
        <label>锁定高度<input id="高度" type="number" /></label>
        <button id="manual">装载</button>
      </div>
      <p class="提示" id="msg"></p>
    </div>
    <div class="panel">
      <h2>夹具装载</h2>
      <div class="row">
        <label>走廊<select id="走廊2">${opts}</select></label>
        <label>夹具<select id="夹具">${fopts}</select></label>
        <button id="fix">从夹具装载</button>
      </div>
    </div>
    <div class="panel"><h2>锁定收据（首装集合）</h2>
      <table><thead><tr><th>编号</th><th>走廊</th><th>批次</th><th>源哈希</th><th>金额</th><th>高度</th><th>状态</th><th>折叠命运</th><th>装载于</th></tr></thead><tbody id="tb"></tbody></table>
    </div>
    <div class="panel"><h2>装载批</h2>
      <table><thead><tr><th>批号</th><th>走廊</th><th>夹具</th><th>新装条数</th><th>折叠数</th><th>状态</th><th>时间</th></tr></thead><tbody id="bat"></tbody></table>
    </div>
    <div class="panel"><h2>折影归档（只读）</h2>
      <table><thead><tr><th>折影号</th><th>源哈希</th><th>首装行</th><th>金额</th><th>状态</th><th>折叠于</th></tr></thead><tbody id="fold"></tbody></table>
    </div>`;
  const show = (text) => {
    const folded = /折叠/.test(text);
    msg.textContent = text;
    msg.className = "提示" + (folded ? " warn" : "");
  };
  document.getElementById("manual").onclick = async () => {
    try {
      const r = await api("/api/locks/manual", { method: "POST", body: {
        走廊编号: 走廊.value, 源交易哈希: 哈希.value, 金额: Number(金额.value), 锁定高度: Number(高度.value),
      }});
      show(r.折叠 ? `同哈希重复装载，已折叠进首装行 ${r.首装编号}` : "手工装载成功");
      await refresh();
    } catch (e) { msg.textContent = e.message; }
  };
  document.getElementById("fix").onclick = async () => {
    try {
      const r = await api("/api/locks/fixture", { method: "POST", body: { 走廊编号: 走廊2.value, 夹具名: 夹具.value } });
      show(`夹具装载完成：新装 ${r.成功}，折叠 ${r.折叠}，跳过 ${r.跳过.length}`);
      await refresh();
    } catch (e) { msg.textContent = e.message; }
  };
  await refresh();
}
main().catch((e) => { document.getElementById("main").textContent = e.message; });
