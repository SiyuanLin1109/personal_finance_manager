import { bindBudgetForm, renderBudget } from "./budget.js";
import { renderCharts, showChartMessage, renderTrend, disposeNet } from "./charts.js";
import { formatYuan } from "./money.js";
import { bindLimitForm, renderSummary } from "./summary.js";
import { $, amount, escape, renderView } from "./views.js";
import { bindActions, exportCSV, notices } from "./actions.js";
import { icon } from "./icons.js";

// 首页、切月和保存后的汇总、明细与图表共用同一份月报。
const selectedMonth = document.querySelector("#selected-month");
const monthReport = document.querySelector("#month-report");
const list = document.querySelector("#entry-list");
const status = document.querySelector("#ledger-status");
const retry = document.querySelector("#reload-entries");
const actions = document.querySelector("#entry-actions");
const entryByRow = new WeakMap();
let requestNumber = 0;

function signedAmount(entry) {
  const sign = entry.direction === "income" ? "+" : "−";
  return sign + formatYuan(entry.amount_cents);
}

function showMessage(message) {
  const row = document.createElement("tr");
  const cell = row.insertCell();
  cell.colSpan = 6;
  cell.textContent = message;
  list.replaceChildren(row);
}

const pages = [...document.querySelectorAll("[data-page]")];
for (const button of pages) {
  button.title = button.querySelector("span").textContent;
  button.setAttribute("aria-label",button.title);
}
const state = {card:0, range:6, history:6, goalTab:"active", offset:0};
let page;
let report;
let edit;
let filtered = [];
const search = $("#search");
const direction = $("#direction-filter");
const category = $("#category-filter");
const channel = $("#account-filter");
const size = 8;
export const preferences = () => report?.workspace.prefs;

function resetFilter(select, title, options) {
  const value = select.value;
  select.replaceChildren(new Option(title,""), ...options.map(o=>new Option(o.name,o.id)));
  select.value = options.some(o=>String(o.id)===value) ? value : "";
}

function renderEntries() {
  const query = search.value.toLowerCase().trim();
  filtered = report.entries.filter(e=>
    (!direction.value || direction.value===e.direction) &&
    (!category.value || String(e.category_id)===category.value) &&
    (!channel.value || String(e.channel_id)===channel.value) &&
    [e.title,e.category_name,e.channel_name,e.occurred_on].join(" ").toLowerCase().includes(query));
  const count = filtered.length;
  const end = Math.max(0,Math.ceil(count/size)-1);
  const current = state.offset = Math.min(end,state.offset);
  const start = current*size;
  $("#result-count").textContent = count + " 笔";
  list.replaceChildren();
  if (!count) showMessage(report.entries.length?"没有符合条件的交易":"本月暂无收支记录");
  for (const e of filtered.slice(start,start+size)) {
    const row = list.insertRow();
    row.dataset.id = e.id;
    const label = e.title || e.category_name;
    row.insertCell().innerHTML = `<span class="merchant">${icon(e.category_name)}${escape(label)}</span>`;
    row.insertCell().textContent = e.category_name;
    row.insertCell().textContent = e.occurred_on;
    row.insertCell().textContent = e.channel_name;
    const cell = row.insertCell();
    cell.className = "right "+e.direction;
    cell.textContent = amount(e);
    cell.setAttribute("aria-label",(e.direction==="income"?"收入":"支出")+formatYuan(e.amount_cents)+" 元");
    const tools = row.insertCell();
    tools.className="right";
    tools.append(actions.content.cloneNode(true));
    if (e.bill_id) tools.querySelector('[data-action="edit"]').remove();
    entryByRow.set(row,e);
  }
  const indices = [...new Set([0,current-1,current,current+1,end])].filter(i=>i>=0&&i<=end).sort((a,b)=>a-b);
  $("#pager").innerHTML = count ? `<small>第 ${start+1}–${Math.min(start+size,count)} 笔，共 ${count} 笔</small>`+
    indices.map((i,k)=>(k && i>indices[k-1]+1?"…":"")+
      `<button data-switch="offset" data-value="${i}" aria-pressed="${current===i}">${i+1}</button>`).join(""):"";
}

function paint() {
  if (!report) return;
  disposeNet();
  renderView(page,report,state);
  $("#notifications").classList.toggle("unread",!!notices(report).length);
  if (page==="transactions") renderEntries();
  if (page==="analytics") renderCharts(report);
  if (page==="home" || page==="analytics") renderTrend(report,page==="home",state);
}

function navigate(name) {
  const current = pages.find(b=>b.dataset.page===name) || pages[0];
  page = current.dataset.page;
  for (const b of pages) {
    const active = b===current;
    b.setAttribute("aria-current",active?"page":"false");
    $("#"+b.dataset.page).hidden = !active;
  }
  $("#page-title").textContent = current.querySelector("span").textContent;
  document.title = "星球账本 · "+$("#page-title").textContent;
  document.body.classList.remove("menu-open");
  $("#scrim").hidden = true;
  if (location.hash!=="#"+page) {
    if (!location.hash && page==="home") history.replaceState(null,"","#home");
    else history.pushState(null,"","#"+page);
  }
  if (page!=="transactions") search.value="";
  paint();
  window.scrollTo(0,0);
}

function refreshReport(data) {
  report = data;
  renderSummary(report);
  renderBudget(report);
  const {expense,income} = report.options.categories;
  resetFilter(category,"全部类别",[...expense,...income].map(o=>({
    ...o,name:o.name+" · "+(expense.includes(o)?"支":"收")
  })));
  resetFilter(channel,"全部账户",report.options.channels);
  const incomeCount = report.entries.filter(e=>e.direction==="income").length;
  const {income_cents, balance_cents} = report.summary;
  const rate = Number(income_cents)?(Number(balance_cents)/Number(income_cents)*100).toFixed(1)+"%":"—";
  const labels = [incomeCount+" 笔",report.entries.length-incomeCount+" 笔","结余率 "+rate];
  document.querySelectorAll(".metric").forEach((element,i)=>{
    element.querySelector("small").textContent = labels[i];
  });
  paint();
}

document.querySelectorAll(".metric h2").forEach((heading,i)=>{
  heading.insertAdjacentHTML("afterbegin",icon(["income","expense","wallet"][i]));
});
window.addEventListener("popstate",()=>navigate(location.hash.slice(1)||"home"));
$("#hamburger").onclick=()=>{
  document.body.classList.add("menu-open");
  $("#scrim").hidden = false;
};
$("#scrim").onclick=()=>{
  document.body.classList.remove("menu-open");
  $("#scrim").hidden = true;
};
$("#notifications").dataset.actionName="notices";
document.addEventListener("click",e=>{
  const button = e.target.closest("[data-page],[data-open],[data-switch],[data-action-name],[data-edit]");
  if (!button) return;
  const {page:target,open,switch:key,value,actionName,edit:id} = button.dataset;
  if (target || open) {
    direction.value = channel.value = category.value = search.value = "";
    state.offset = 0;
    navigate(target||open);
    return;
  }
  if (!report) return;
  if (id) {
    const item = report.entries.find(entry=>String(entry.id)===id);
    if (item.bill_id) navigate("transactions"); else edit(item);
  } else if (actionName==="export") exportCSV(filtered,report.month);
  else if (actionName==="entry") $("#add-entry").click();
  else if (actionName==="prev"||actionName==="next") {
    const n = report.workspace.accounts.length;
    state.card = (state.card+n+(actionName==="next"?1:-1))%n;
    paint();
  } else if (key) {
    state[key]=key==="goalTab"?value:Number(value);
    paint();
  }
});
for (const field of [direction,category,channel,search]) {
  field.addEventListener("input",()=>{
    state.offset=0;
    if (page!=="transactions") {
      direction.value=category.value=channel.value="";
      navigate("transactions");
    } else if (report) renderEntries();
  });
}
document.addEventListener("keydown",e=>{
  if (e.key==="Escape" && !$("#scrim").hidden) $("#scrim").click();
  if (e.key==="/" && !e.target.matches("input,select,textarea") && !$("dialog[open]")) {
    e.preventDefault();
    search.focus();
  }
});
bindActions(loadEntries,()=>report);
navigate(location.hash.slice(1)||"home");

function setLoading(loading) {
  monthReport.setAttribute("aria-busy", String(loading));
  list.setAttribute("aria-busy", String(loading));
}

function clearReport(entriesMessage, chartMessage) {
  renderSummary();
  renderBudget();
  showMessage(entriesMessage);
  showChartMessage(chartMessage);
}

// 先确认月报的各部分都已返回，避免把缺失的数据当作空月或未设预算。
function hasMonthData(report, month) {
  return report?.month === month && Array.isArray(report.entries) &&
    report.summary && Number.isInteger(report.small?.count) &&
    typeof report.has_expense === "boolean" && Array.isArray(report.daily_expense_cents) &&
    Array.isArray(report.by_category) && report.budget !== undefined &&
    report.workspace && report.options;
}

export async function loadEntries(notice = "", failureNotice = notice) {
  const month = selectedMonth.dateTime;
  if (month !== report?.month) state.offset=0;
  report = null;
  monthReport.inert = true;
  // 快速往返同一个月时，月份相同也可能是较早的请求。
  const current = ++requestNumber;
  const isCurrent = () => current === requestNumber && selectedMonth.dateTime === month;
  status.className = "";
  status.textContent = notice;
  retry.hidden = true;
  setLoading(true);
  clearReport("正在加载明细…", "正在加载图表…");
  try {
    const response = await fetch("/api/month-view", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ month, workspace: true }),
      signal: AbortSignal.timeout(12000)
    });
    if (!response.ok) throw new Error();
    const text = await response.text();
    if (!isCurrent()) return;
    // 明细编号、金额及每日数组中的整数都可能超出 JS 安全整数范围。
    const result = JSON.parse(text, (key, value, context) => {
      if (Number.isInteger(value) && !Number.isSafeInteger(value)) {
        return context.source;
      }
      return value;
    });
    if (!result.ok || !hasMonthData(result.data, month)) throw new Error();
    monthReport.classList.remove("failed");
    refreshReport(result.data);
    monthReport.inert = false;
    if (notice) setTimeout(()=>{ if(isCurrent()) status.textContent=""; },3000);
  } catch (error) {
    if (!isCurrent()) return;
    console.error("月报加载失败", error);
    monthReport.classList.add("failed");
    status.className = "failure";
    status.textContent = failureNotice ? failureNotice + "，月报加载失败" : "月报加载失败";
    clearReport("明细加载失败，请点击上方“重新加载”", "图表加载失败，请重新加载");
    retry.hidden = false;
  } finally {
    if (isCurrent()) setLoading(false);
  }
}

// 即使刚才保存成功，也只重试读取，避免重复记账。
retry.addEventListener("click", () => loadEntries());
bindLimitForm(loadEntries);
bindBudgetForm(loadEntries);

const deleteDialog = document.querySelector("#delete-dialog");
const deleteError = document.querySelector("#delete-error");
const cancelDelete = document.querySelector("#cancel-delete");
const confirmDelete = document.querySelector("#confirm-delete");
let deleteTarget;

function openDeleteDialog(entry) {
  deleteTarget = entry;
  const direction = entry.direction === "income" ? "收入" : "支出";
  document.querySelector("#delete-heading").textContent = "确认删除这笔" + direction + "？";
  document.querySelector("#delete-details").textContent =
    [entry.occurred_on, entry.title || entry.category_name, entry.channel_name].join(" / ");
  document.querySelector("#delete-amount").textContent = signedAmount(entry) + " 元";
  deleteError.textContent = "";
  deleteDialog.showModal();
  cancelDelete.focus();
}

export function bindEntryActions(editEntry) {
  edit = editEntry;
  // 表格切月后会整批换行，只在表体绑定一次，始终使用目标行的原始数据。
  list.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const entry = entryByRow.get(button.closest("tr"));
    if (button.dataset.action === "edit") editEntry(entry);
    if (button.dataset.action === "delete") openDeleteDialog(entry);
  });
}

cancelDelete.addEventListener("click", () => deleteDialog.close());
deleteDialog.addEventListener("cancel", (event) => {
  if (confirmDelete.disabled) event.preventDefault();
});
confirmDelete.addEventListener("click", async () => {
  if (!deleteDialog.open || confirmDelete.disabled) return;
  cancelDelete.disabled = confirmDelete.disabled = true;
  confirmDelete.textContent = "删除中…";
  deleteError.textContent = "";
  try {
    const response = await fetch("/api/entries/" + deleteTarget.id, {
      method: "DELETE",
      signal: AbortSignal.timeout(12000)
    });
    const result = await response.json();
    if (result.error?.code === "ENTRY_NOT_FOUND") {
      deleteDialog.close();
      loadEntries(result.error.message);
      return;
    }
    if (!response.ok || !result.ok) {
      deleteError.textContent = result.error?.message || "删除失败，请重试";
      return;
    }
    deleteDialog.close();
    loadEntries("已删除");
  } catch {
    deleteError.textContent = "无法确认删除结果，请刷新页面核对";
  } finally {
    cancelDelete.disabled = confirmDelete.disabled = false;
    confirmDelete.textContent = "确认删除";
    if (deleteDialog.open) cancelDelete.focus();
  }
});
