import { renderCharts, showChartMessage } from "./charts.js";
import { formatYuan } from "./money.js";
import { bindLimitForm, renderSummary } from "./summary.js";

// 首页、切月和保存后的汇总、明细与图表共用同一份月报。
const selectedMonth = document.querySelector("#selected-month");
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

function renderEntries(entries) {
  if (!entries.length) {
    showMessage("本月暂无收支记录");
    return;
  }

  // 沿用接口的日期、编号倒序。名称仅作为文本插入，一次替换整月明细。
  const rows = document.createDocumentFragment();
  for (const entry of entries) {
    const row = document.createElement("tr");
    row.dataset.id = entry.id;
    row.insertCell().textContent = entry.occurred_on;
    const income = entry.direction === "income";
    const badge = document.createElement("span");
    badge.className = income ? "entry-type income" : "entry-type expense";
    badge.textContent = income ? "收入" : "支出";
    row.insertCell().append(badge);
    row.insertCell().textContent = entry.category_name;
    row.insertCell().textContent = entry.channel_name;

    row.insertCell().textContent = signedAmount(entry);
    row.insertCell().append(actions.content.cloneNode(true));
    entryByRow.set(row, entry);
    rows.append(row);
  }
  list.replaceChildren(rows);
}

export async function loadEntries(notice = "", failureNotice = notice) {
  const month = selectedMonth.dateTime;
  const current = ++requestNumber;
  status.className = "";
  status.textContent = notice;
  retry.hidden = true;
  list.setAttribute("aria-busy", "true");
  renderSummary();
  showMessage("正在加载明细…");
  showChartMessage("正在加载图表…");
  try {
    const response = await fetch("/api/month-view", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ month }),
      signal: AbortSignal.timeout(12000)
    });
    if (!response.ok) throw new Error();
    const text = await response.text();
    if (current !== requestNumber) return;
    // 明细编号、金额及每日数组中的整数都可能超出 JS 安全整数范围。
    const result = JSON.parse(text, (key, value, context) => {
      if (Number.isInteger(value) && !Number.isSafeInteger(value)) {
        return context.source;
      }
      return value;
    });
    if (!result.ok || result.data.month !== month || !Array.isArray(result.data.entries)) {
      throw new Error();
    }
    renderEntries(result.data.entries);
    renderCharts(result.data);
    renderSummary(result.data);
  } catch {
    if (current !== requestNumber) return;
    status.className = "failure";
    status.textContent = failureNotice ? failureNotice + "，明细加载失败" : "明细加载失败";
    showMessage("明细加载失败，请点击上方“重新加载”");
    showChartMessage("图表加载失败，请重新加载");
    retry.hidden = false;
  } finally {
    if (current === requestNumber) list.setAttribute("aria-busy", "false");
  }
}

// 即使刚才保存成功，也只重试读取，避免重复记账。
retry.addEventListener("click", () => loadEntries());
bindLimitForm(loadEntries);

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
    [entry.occurred_on, entry.category_name, entry.channel_name].join(" / ");
  document.querySelector("#delete-amount").textContent = signedAmount(entry) + " 元";
  deleteError.textContent = "";
  deleteDialog.showModal();
  cancelDelete.focus();
}

export function bindEntryActions(editEntry) {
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
