import { amountError, amountYuan, formatYuan } from "./money.js";

const status = document.querySelector("#budget-status");
const placeholder = document.querySelector(".empty-budget");
const progress = document.querySelector("#budget-progress");
const rows = document.querySelector("#budget-rows");
const rowTemplate = document.querySelector("#budget-row");
const percent = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });
const labels = { normal: "正常", warning: "接近上限", exhausted: "已用完", over: "已超支" };
const setup = document.querySelector("#set-budget");
const adjust = document.querySelector("#adjust-budget");
const dialog = document.querySelector("#budget-dialog");
const heading = document.querySelector("#budget-heading");
const month = document.querySelector("#budget-month");
const form = document.querySelector("#budget-form");
const total = form.elements.total_yuan;
const categories = document.querySelector("#budget-categories");
const template = document.querySelector("#budget-category");
const loading = document.querySelector("#budget-loading");
const error = document.querySelector("#budget-error");
const retry = document.querySelector("#retry-budget");
const cancel = document.querySelector("#cancel-budget");
const save = document.querySelector("#save-budget");
let savedBudget;
let optionsRequest;

function appendProgress(fragment, name, item) {
  const row = rowTemplate.content.firstElementChild.cloneNode(true);
  // 直接用月报的预警状态。显示为 80% 时，原始比例仍可能低于 80%。
  row.dataset.status = item.status;
  row.querySelector(".budget-name").textContent = name;
  row.querySelector(".budget-badge").textContent = labels[item.status];
  row.querySelector(".budget-amounts").textContent =
    formatYuan(item.spent_cents) + " / " + formatYuan(item.amount_cents);
  row.querySelector(".budget-remaining").textContent = formatYuan(item.remaining_cents);

  const usage = percent.format(item.budget_usage) + "%";
  const bar = row.querySelector("progress");
  bar.value = Math.min(item.budget_usage, 100);
  bar.setAttribute("aria-label", name + "使用率");
  bar.setAttribute("aria-valuetext", usage + "，" + labels[item.status]);
  row.querySelector(".budget-usage span").textContent = usage;
  fragment.append(row);

  if (item.status === "over") {
    const note = document.createElement("tr");
    note.className = "budget-over";
    const cell = note.insertCell();
    cell.colSpan = 4;
    cell.textContent = "超支 " + formatYuan(item.over_cents) + " 元，仍可记账";
    fragment.append(note);
  }
}

export function renderBudget(report) {
  savedBudget = report?.budget;
  setup.hidden = savedBudget !== null;
  adjust.hidden = !savedBudget;
  placeholder.hidden = Boolean(savedBudget);
  progress.hidden = !savedBudget;
  status.textContent = savedBudget === null ? "未设置预算" : "—";
  const fragment = document.createDocumentFragment();
  if (savedBudget) {
    appendProgress(fragment, "总预算", savedBudget.total);
    for (const item of savedBudget.categories) {
      appendProgress(fragment, item.category_name, item);
    }
  }
  rows.replaceChildren(fragment);
  if (!report) return;
  month.dateTime = report.month;
  month.textContent = document.querySelector("#selected-month").textContent;
}

function setError(input, message) {
  document.getElementById(input.getAttribute("aria-describedby")).textContent = message;
  if (message) input.setAttribute("aria-invalid", "true");
  else input.removeAttribute("aria-invalid");
}

function focusInvalid(input) {
  // 分类较多时，输入框下方的错误说明也要滚入可见区域。
  input.focus({ preventScroll: true });
  input.closest(".entry-field").scrollIntoView({ block: "nearest" });
}

function fillCategories(items) {
  const amounts = new Map(savedBudget?.categories.map(item => [item.category_id, item.amount_cents]));
  const fields = document.createDocumentFragment();
  for (const item of items) {
    const field = template.content.firstElementChild.cloneNode(true);
    const label = field.querySelector("label");
    const input = field.querySelector("input");
    input.id = "budget-category-" + item.id;
    input.dataset.categoryId = item.id;
    label.htmlFor = input.id;
    label.textContent = item.name;
    field.querySelector(".field-error").id = input.id + "-error";
    input.setAttribute("aria-describedby", input.id + "-error");
    if (amounts.has(item.id)) {
      input.value = amountYuan(amounts.get(item.id));
      amounts.delete(item.id);
    }
    fields.append(field);
  }
  // 保存会替换整组分项。选项缺失时不能把未能回填的额度当成用户主动清空。
  if (amounts.size || !items.length) throw new Error();
  categories.replaceChildren(fields);
}

async function loadCategories() {
  optionsRequest?.abort();
  optionsRequest = new AbortController();
  const { signal } = optionsRequest;
  save.disabled = true;
  retry.hidden = true;
  save.hidden = false;
  loading.textContent = "正在加载支出类别…";
  try {
    const response = await fetch("/api/bootstrap", {
      signal: AbortSignal.any([signal, AbortSignal.timeout(12000)])
    });
    const result = await response.json();
    if (signal.aborted) return;
    if (!response.ok || !result.ok) throw new Error();
    fillCategories(result.data.categories.expense);
    loading.textContent = "";
    save.disabled = false;
  } catch {
    if (signal.aborted) return;
    loading.textContent = "支出类别加载失败，请重新加载";
    save.hidden = true;
    retry.hidden = false;
    retry.focus();
  }
}

function openBudget() {
  heading.textContent = savedBudget ? "调整预算" : "设置预算";
  total.value = savedBudget ? amountYuan(savedBudget.total.amount_cents) : "";
  setError(total, "");
  error.textContent = "";
  categories.replaceChildren();
  dialog.showModal();
  total.select();
  loadCategories();
}

setup.addEventListener("click", openBudget);
adjust.addEventListener("click", openBudget);
retry.addEventListener("click", loadCategories);
cancel.addEventListener("click", () => dialog.close());
dialog.addEventListener("close", () => {
  if (!dialog.open) optionsRequest?.abort();
});
dialog.addEventListener("cancel", event => {
  if (cancel.disabled) event.preventDefault();
});
form.addEventListener("input", event => {
  setError(event.target, "");
  error.textContent = "";
});

function showSaveError(problem, filled) {
  // 后端下标对应提交数组，跳过空白项后与页面行号可能不同。
  const match = /^categories\[(\d+)\]/.exec(problem?.field);
  const input = problem?.field === "total_yuan" ? total : match && filled[Number(match[1])];
  const message = problem?.message || "预算保存失败，请重试";
  if (input) {
    setError(input, message);
    focusInvalid(input);
  } else {
    // 超额差值由后端按整数分计算，直接使用其完整提示。
    error.textContent = message;
    error.focus();
  }
}

export function bindBudgetForm(reloadMonth) {
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (save.disabled) return;
    const inputs = [...categories.querySelectorAll("input")];
    const filled = inputs.filter(input => input.value !== "");
    error.textContent = "";
    for (const input of [total, ...filled]) setError(input, amountError(input.value));
    const invalid = form.querySelector('[aria-invalid="true"]');
    if (invalid) {
      focusInvalid(invalid);
      return;
    }

    const body = {
      total_yuan: total.value,
      categories: filled.map(input => ({
        category_id: Number(input.dataset.categoryId), amount_yuan: input.value
      }))
    };
    for (const input of [total, ...inputs]) input.readOnly = true;
    cancel.disabled = save.disabled = true;
    save.textContent = "保存中…";
    try {
      const response = await fetch("/api/budgets/" + month.dateTime, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(12000)
      });
      const result = await response.json();
      if (!response.ok || !result.ok) {
        showSaveError(result.error, filled);
        return;
      }
    } catch {
      showSaveError({ message: "无法确认保存结果，请刷新页面核对预算" }, filled);
      return;
    } finally {
      for (const input of [total, ...inputs]) input.readOnly = false;
      cancel.disabled = save.disabled = false;
      save.textContent = "保存预算";
    }
    dialog.close();
    reloadMonth("已保存预算");
  });
}
