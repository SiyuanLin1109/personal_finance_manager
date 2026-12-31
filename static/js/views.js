import { icon } from "./icons.js";
import { formatYuan } from "./money.js";

export const $ = selector => document.querySelector(selector);
export const escape = value => String(value).replace(/[&<>"']/g, ch =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
export const money = cents => "¥ " + formatYuan(cents);
export const signed = cents => (BigInt(cents) > 0n ? "+ " : "") + formatYuan(cents);
export const sum = (rows, key) => rows.reduce((total, row) => total + BigInt(row[key]), 0n);
export const amount = entry => (entry.direction === "income" ? "+ " : "− ") + formatYuan(entry.amount_cents);
export const account = (w, id) => escape(w.accounts.find(a => a.id === id)?.name ?? "未选择");
const ratio = (n, d) => Number(d) ? Number(n) / Number(d) * 100 : 0;
const percent = value => Number(value.toFixed(1)) + "%";
const join = (items, fn) => items.map(fn).join("");
const empty = title => `<div class="empty">${title}</div>`;
const datum = (name, value) => `<div class="datum"><span>${name}</span><strong>${value}</strong></div>`;
const row = (img, name, note, end) => `<div class="item">${img}<div><b>${name}</b><small>${note}</small></div>${end}</div>`;
const go = (page, label = "查看全部") => `<button class="link" data-open="${page}">${label} <span>→</span></button>`;
const header = (title, end = "") => `<div class="heading"><h2>${title}</h2>${end}</div>`;
const action = (key, label, id = "", cls = "") =>
  `<button class="${cls}" data-action-name="${key}" data-id="${id}">${label}</button>`;
const tabs = (key, options, value) => `<div class="tabs">${join(options, ([id, label]) =>
  `<button data-switch="${key}" data-value="${id}" aria-pressed="${String(id) === String(value)}">${label}</button>`)}</div>`;
const bar = (v, name) => `<progress max="100" aria-label="${name}" value="${Math.min(100, Math.max(0,v))}"></progress>`;
const period = (key, value) => tabs(key, [[1,"近一月"],[6,"半年"],[12,"一年"]],value);
const art = key => `<img alt="" src="/static/art/${key}.svg">`;
const goalName = goal => escape(goal.name);
const card = (a,i,hidden=false) => `<button class="bank color-${i%3}" data-action-name="account" data-id="${a.id}">
    <b>${escape(a.name)}</b><small>账面余额</small><strong>${hidden?"••••":money(a.balance)}</strong>
    <span>${a.suffix && !hidden ? "••••　••••　••••　" + escape(a.suffix) : "本地账户"}</span></button>`;

function home(report, state) {
  const {workspace:w, entries, summary} = report;
  const hidden = w.prefs.hide_amounts;
  const i = state.card % w.accounts.length;
  const balance = sum(w.accounts,"balance");
  const last = balance - BigInt(summary.balance_cents);
  const diff = ratio(summary.balance_cents,last);
  const bills = w.bills.filter(b => !b.entry_id);
  const goal = w.goals.find(g => BigInt(g.saved) < BigInt(g.target_cents));
  const progress = goal ? ratio(goal.saved,goal.target_cents) : 0;
  const mask = hidden ? "••••" : null;
  const recent = entries.slice(0,5).map(e =>
    `<tr data-edit="${e.id}"><td><button class="merchant" data-edit="${e.id}">${icon(e.category_name)}${escape(e.title || e.category_name)}</button></td>
    <td>${escape(e.category_name)}</td><td>${e.occurred_on === report.options.today ? "今天" : e.occurred_on.slice(5)}</td>
    <td>${escape(e.channel_name)}</td><td class="right ${e.direction}">${mask || amount(e)}</td></tr>`).join("");
  return `<article class="card net">
    <div class="heading"><h2>净资产 <button class="eye" data-pref="hide_amounts" aria-label="${hidden?"显示":"隐藏"}首页金额">
      <svg viewBox="0 0 24 24"><path d="M2 12Q12-2 22 12 12 26 2 12Z${hidden ? "M3 3l18 18" : ""}"/><circle cx="12" cy="12" r="3"/></svg></button></h2>
      ${period("range",state.range)}</div>
    <div class="net-total"><strong>${mask || money(balance)}</strong>
      ${!hidden && last > 0n ? `<small><b class="badge ${diff<0?"warn":""}">${diff>=0?"↗":"↘"} ${percent(Math.abs(diff))}</b> 较上月</small>`:""}</div>
    ${hidden?empty("已隐藏首页金额"):'<div id="net-chart" class="chart" role="img" aria-label="净资产变化"></div>'}
    </article>
    <article class="card wallet">${header("我的账户",go("accounts"))}
      <div class="stack">${card(w.accounts[i],i,hidden)}</div>
      <div class="carousel">${action("prev","‹","","circle")}${join(w.accounts,(_,j)=>`<button aria-label="查看第 ${j+1} 个账户" class="dot" aria-pressed="${i===j}" data-switch="card" data-value="${j}"></button>`)}${action("next","›","","circle")}</div>
    </article>
    <article class="card recent">${header("最近交易",go("transactions"))}
      ${recent ? `<div class="scroll"><table><thead><tr><th>交易名称</th><th>类别</th><th>日期</th><th>账户</th><th class="right">金额（元）</th></tr></thead><tbody>${recent}</tbody></table></div>` :
        empty("本月还没有交易"+action("entry","＋ 记一笔","","primary"))}
    </article>
    <div class="planning">
      <button class="card mini-goal" ${goal ? 'data-open="goals"' : 'data-action-name="goal"'}>${art(goal?.icon || "travel")}
        <b>${goal ? goalName(goal) : "储蓄目标"}</b><strong>${goal ? mask || money(goal.saved) : "＋ 新建目标"}</strong>
        <small>${goal ? "储蓄目标　"+(mask||money(goal.target_cents)) : "为下一次旅行存一笔钱"}</small>
        ${goal ? `<div>${bar(progress,"储蓄进度")} ${percent(progress)}</div>` : ""}</button>
      <article class="card upcoming">${header("近期待付",go("bills",""))}
        ${join(bills.slice(0,2),b=>row(icon(b.category_id%2?"calendar":"music"),escape(b.name),b.due+" 到期","<b>"+(mask||money(b.amount_cents))+"</b>"))
          || empty(w.bills.length?"本月账单均已入账":action("bill","＋ 新增周期账单"))}
      </article>
    </div>`;
}

function accounts({workspace:w}) {
  const total = sum(w.accounts,"balance");
  const positive = w.accounts.filter(a=>BigInt(a.balance)>0n).sort((a,b)=>Number(b.balance)-Number(a.balance));
  const pool = sum(positive,"balance");
  const dist = join(positive, a=>`<i class="color-${w.accounts.indexOf(a)%3}" style="width:${ratio(a.balance,pool)}%"></i>`);
  return `<div class="heading"><div><b>资产总额</b><strong class="big">${money(total)}</strong></div>
    ${action("transfer","账户转账","","outline")}${action("account","＋ 添加账户","","primary")}</div>
    <div class="triple">${join(w.accounts,(a,i)=>card(a,i))}</div>
    <div class="split">
    <article class="card">${header("账户收支")}<div class="scroll"><table>
      <thead><tr><th>账户名称</th><th>收入（元）</th><th>支出</th><th>转账净额</th><th>净流入</th></tr></thead>
      <tbody>${join(w.accounts, a=>`<tr><td><button class="merchant" data-action-name="account" data-id="${a.id}">${icon("card")}${escape(a.name)}</button></td>
        <td>${formatYuan(a.income)}</td><td>${formatYuan(a.expense)}</td><td>${signed(a.moved)}</td>
        <td><b>${signed(BigInt(a.income)-BigInt(a.expense)+BigInt(a.moved))}</b></td></tr>`)}</tbody>
    </table></div><small>账户余额按期初余额和截至所选月的全部流水计算。点击卡片可设置期初余额。</small></article>
    <article class="card">${header("资金分布")}<small>按正余额合计计算</small>
      <div class="distribution">${dist}</div>${join(positive,a=>datum(escape(a.name),percent(ratio(a.balance,pool))))||empty("暂无正余额")}</article>
    </div><article class="card">${header("本月转账")}
      ${join(w.transfers,a=>row(icon("wallet"),account(w,a.source_id)+" → "+account(w,a.destination_id),a.occurred_on,
        "<b>"+money(a.amount_cents)+"</b>"+action("remove-transfer","撤销",a.id)))||empty("本月暂无转账")}
    </article>`;
}

function budget({budget:b, summary}) {
  const total = b?.total;
  const alerts = b ? [total,...b.categories].filter(x=>x.status!=="normal") : [];
  return `<article class="card">${header("本月预算")}<small>已用金额</small>
    <strong class="big">${money(summary.expense_cents)} <small>${total?"/ "+money(total.amount_cents):""}</small></strong>
    ${total ? bar(total.budget_usage,"本月预算")+datum("剩余预算",money(total.remaining_cents)): "设置总额后可查看使用进度"}</article>
    <article class="card alert">${header("预算提醒")}
    ${join(alerts,x=>datum(escape(x.category_name||"总预算"),(x.status==="over"?"已超支 "+money(x.over_cents):"剩余 "+money(x.remaining_cents)))) ||
      empty(total?"各项预算使用均低于 80%":"使用达到 80% 时提醒")}</article>`;
}

function goals({workspace:w}, state) {
  const done = goal => BigInt(goal.saved) >= BigInt(goal.target_cents);
  const items = w.goals.filter(goal=>state.goalTab==="all"||done(goal)===(state.goalTab==="done"));
  const cards = join(items, goal=>{
    const pct = ratio(goal.saved,goal.target_cents);
    return `<article class="card goal">
      <div class="picture ${goal.icon}">${art(goal.icon)}${action("edit-goal","编辑",goal.id)}</div>
      ${header(goalName(goal),"<b>"+percent(pct)+"</b>")}${bar(pct,"储蓄进度")}
      ${datum("<b>"+money(goal.saved)+"</b>", "/ "+money(goal.target_cents))}
      <small>${goal.deadline} 前完成</small>
      ${done(goal) ? "<b>已完成</b>" : action("deposit","＋ 存入",goal.id,"primary")}</article>`;
  });
  return `<div class="heading"><div><b>累计已存</b><strong class="big">${money(sum(w.goals,"saved"))}</strong></div>
    ${tabs("goalTab",[["active","进行中"],["done","已完成"],["all","全部"]],state.goalTab)}
    ${action("goal","＋ 新建目标","","primary")}</div>
    ${cards?`<div class="triple">${cards}</div>`:'<div class="card empty">'+art("travel")+"暂无此类目标</div>"}
    <article class="card">${header("存入记录")}<small>目标只标记已有资金，不会产生收支或转账。</small>
    ${join(w.deposits,d=>{
      const goal = w.goals.find(g=>g.id===d.goal_id);
      return row(icon(goal.icon==="travel"?"plane":goal.icon),goalName(goal),d.occurred_on+" · "+account(w,d.channel_id),
        '<b class="income">+ '+money(d.amount_cents)+"</b>"+action("remove-deposit","撤销",d.id));
    })||empty("暂无存入记录")}</article>`;
}

function bills({workspace:w, options, month, daily_expense_cents:days}) {
  const pending = w.bills.filter(b=>!b.entry_id);
  const paid = w.bills.filter(b=>b.entry_id);
  const weekday = (new Date(month+"-01T00:00:00Z").getUTCDay()+6)%7;
  const calendar = join(days,(_,i)=>{
    const date = month+"-"+String(i+1).padStart(2,"0");
    const due = w.bills.filter(b=>b.due===date);
    const active = due.some(b=>!b.entry_id);
    return `<div class="${date===options.today?"today":due.length?active?"pending":"paid":""}" style="${i===0?"grid-column:"+(weekday+1):""}">
      <b>${i+1}</b>${due.length?"<small>"+money(sum(due,"amount_cents"))+"</small>":""}</div>`;
  });
  function item(b) {
    const confirm = b.entry_id ? '<small class="income">已入账</small>':
      b.due<=options.today ? action("pay","确认入账",b.id,"primary") : '<small>待入账</small>';
    return `<div class="bill">${row(icon("calendar"),escape(b.name),b.due+" · "+account(w,b.channel_id),
      "<b>"+money(b.amount_cents)+"</b>")}
      <div>${action("remove-bill","移除计划",b.id)}${confirm}</div></div>`;
  }
  return `<article class="card heading bill-totals">
    ${join([["本月应付",w.bills],["已入账",paid],["待入账",pending]],([s,rows])=>
      `<div>${s} · ${rows.length} 笔<strong class="big">${money(sum(rows,"amount_cents"))}</strong></div>`)}
    ${action("bill","＋ 新增账单","","primary")}</article>
    <div class="split"><article class="card">${header(month+" 账单日历")}
      <div class="calendar">${join([..."一二三四五六日"],s=>"<span>周"+s+"</span>")}${calendar}</div>
      <div class="legend"><span class="paid">已入账</span><span class="pending">待入账</span><span class="today">今天</span></div>
    </article>
    <article class="card">${header("周期账单")}<small>到期后手动确认，仅记录支出，不会实际扣款。</small>
      ${join([...pending,...paid],item)||empty("本月暂无周期账单")}</article></div>`;
}

function settings({workspace:w}) {
  const prefs = w.prefs;
  const toggle = (key,label) => `<button role="switch" aria-label="${label}" aria-checked="${!!prefs[key]}" data-pref="${key}"></button>`;
  const alerts = [["daily_alert","记账提醒","21 点后当天没有记录时提醒"],["budget_alert","预算提醒","预算使用达到 80% 时提醒"],
    ["bill_alert","账单提醒","提醒本月即将到期和逾期账单"],["weekly_alert","每周小结","周一查看上周收支"]];
  return `<div class="split reverse"><div>
    <article class="card identity"><div>${art("logo")}</div>${art("avatar")}
      ${header(escape(prefs.nickname), action("preferences","编辑资料","","outline"))}
      ${datum("默认账户",account(w,prefs.channel_id))}</article>
    <article class="card">${header("记账偏好",action("preferences","修改"))}
      ${datum("本位币","人民币（CNY）")}${datum("每月起始日","每月 1 日")}
      ${datum("默认记账方向",prefs.direction==="expense"?"支出":"收入")}
      ${datum("收支类别",action("new-category","添加类别 ›"))}
      ${datum("本月流水",action("export-all","导出 CSV ›"))}</article>
    </div><div>
    <article class="card">${header("界面外观")}
      <div class="themes">${join([["light","浅色"],["dark","深色"],["system","跟随系统"]],([id,label])=>
        `<button aria-pressed="${prefs.theme===id}" data-theme-choice="${id}"><i></i>${label}</button>`)}</div>
      ${datum("隐藏首页金额",toggle("hide_amounts","隐藏首页金额"))}</article>
    <article class="card">${header("通知与提醒")}<small>仅在账本内展示，点击顶部铃铛查看。</small>
      ${join(alerts,([key,s,n])=>row("",s,n,toggle(key,s)))}</article></div></div>`;
}

export function renderView(page, report, state) {
  const w = report.workspace;
  const {summary} = report;
  $("#username").textContent = w.prefs.nickname;
  const count = w.bills.filter(b=>!b.entry_id).length;
  $("#due-count").hidden = !count;
  $("#due-count").textContent = count;
  document.documentElement.dataset.theme = w.prefs.theme;
  const views = {home,accounts,goals,bills,settings};
  if (views[page]) $("#"+page).innerHTML = views[page](report,state);
  if (page==="analytics") {
    $("#period").innerHTML = period("history",state.history);
    $("#month-summary").innerHTML = header("本月收支")+
      '<div class="highlight">本月结余<strong class="big">'+money(summary.balance_cents)+'</strong></div>'+
      datum("收入合计",money(summary.income_cents))+datum("支出合计",money(summary.expense_cents))+
      datum("结余率",Number(summary.income_cents)?percent(ratio(summary.balance_cents,summary.income_cents)):"—");
  }
  if (page==="budget") $("#budget-overview").innerHTML = budget(report);
}
