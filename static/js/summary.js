import { amountError, amountYuan, formatYuan } from "./money.js";

const income = document.querySelector("#monthly-income");
const expense = document.querySelector("#monthly-expense");
const balance = document.querySelector("#monthly-balance");
const budgetStatus = document.querySelector("#budget-status");
const setBudget = document.querySelector("#set-budget");
const count = document.querySelector("#small-count");
const total = document.querySelector("#small-total");
const limit = document.querySelector("#small-limit");
const smallNote = document.querySelector("#small-note");
const adjust = document.querySelector("#adjust-limit");
const dialog = document.querySelector("#limit-dialog");
const form = document.querySelector("#limit-form");
const input = form.elements.limit_yuan;
const error = document.querySelector("#limit-error");
const cancel = document.querySelector("#cancel-limit");
const save = document.querySelector("#save-limit");

function displayAmount(element, cents) {
  const amount = formatYuan(cents);
  element.textContent = "¥ " + amount;
  element.classList.toggle("long-amount", amount.length > 10);
}

// 只展示月报返回的统计值。查询期间不把未加载的数据当成零。
export function renderSummary(report) {
  adjust.disabled = !report;
  smallNote.hidden = !report;
  setBudget.hidden = report?.budget !== null;
  if (!report) {
    budgetStatus.textContent = "—";
    for (const field of [income, expense, balance, count, total, limit]) {
      field.textContent = "—";
      field.classList.remove("long-amount");
    }
    return;
  }
  const { summary, small, budget } = report;
  // 是否设置预算与当月有没有支出相互独立，只读本月已有的额度。
  budgetStatus.textContent = budget === null
    ? "未设置预算"
    : "本月总预算 ¥ " + formatYuan(budget.total.amount_cents);
  displayAmount(income, summary.income_cents);
  displayAmount(expense, summary.expense_cents);
  displayAmount(balance, summary.balance_cents);
  count.textContent = small.count + " 笔";
  displayAmount(total, small.amount_cents);
  limit.textContent = formatYuan(small.limit_cents);
  input.defaultValue = amountYuan(small.limit_cents);
}

function showError(message, invalid = false) {
  error.textContent = message;
  if (invalid) input.setAttribute("aria-invalid", "true");
  else input.removeAttribute("aria-invalid");
}

adjust.addEventListener("click", () => {
  form.reset();
  showError("");
  dialog.showModal();
  input.select();
});
input.addEventListener("input", () => showError(""));
cancel.addEventListener("click", () => dialog.close());
dialog.addEventListener("cancel", (event) => {
  if (save.disabled) event.preventDefault();
});

export function bindLimitForm(reloadMonth) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (save.disabled) return;
    const message = amountError(input.value);
    if (message) {
      showError(message, true);
      input.focus();
      return;
    }

    showError("");
    input.readOnly = cancel.disabled = save.disabled = true;
    save.textContent = "保存中…";
    try {
      const response = await fetch("/api/settings/small-limit", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ limit_yuan: input.value }),
        signal: AbortSignal.timeout(12000)
      });
      const result = await response.json();
      if (!response.ok || !result.ok) {
        showError(result.error?.message || "上限保存失败，请重试", result.error?.field === "limit_yuan");
        return;
      }
    } catch {
      showError("无法确认保存结果，请刷新页面核对上限");
      return;
    } finally {
      input.readOnly = cancel.disabled = save.disabled = false;
      save.textContent = "保存";
      if (error.textContent) input.focus();
    }

    // 保存成功再重读所选月。其他月份在下次进入时按新上限统计。
    dialog.close();
    reloadMonth("已保存小额上限");
  });
}
