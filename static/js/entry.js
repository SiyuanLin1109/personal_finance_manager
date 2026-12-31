import { bindEntryActions, loadEntries, preferences } from "./details.js";
import { amountError, amountYuan } from "./money.js";

import { icon } from "./icons.js";

const dialog = document.querySelector("#entry-dialog");
const form = document.querySelector("#entry-form");
const fields = form.querySelector("#entry-fields");
const amount = form.elements.amount_yuan;
const date = form.elements.occurred_on;
const category = form.elements.category_id;
const channel = form.elements.channel_id;
const categoryLabel = form.querySelector("#category-label");
const channelLabel = form.querySelector("#channel-label");
const saveEntry = form.querySelector("#save-entry");
const cancelEntry = form.querySelector("#cancel-entry");
const closeEntry = dialog.querySelector("#close-entry");
const retry = form.querySelector("#retry-entry");
const status = form.querySelector("#entry-status");
let options;
let request;
let editingEntry = null;
let changedOptions = false;

function showStatus(message, state = "") {
  status.textContent = message;
  status.className = state;
}

function setError(field, message) {
  document.getElementById(field.getAttribute("aria-describedby")).textContent = message;
  if (message) {
    field.setAttribute("aria-invalid", "true");
  } else {
    field.removeAttribute("aria-invalid");
  }
}

function fillOptions(select, items) {
  select.replaceChildren(new Option("请选择", ""));
  for (const item of items) {
    select.add(new Option(item.name, item.id));
  }
}

const tiles = document.querySelector("#category-tiles");
function showTiles() {
  tiles.replaceChildren();
  for (const item of category.options) {
    if (!item.value) continue;
    const button = document.createElement("button");
    button.type = "button";
    button.innerHTML = icon(item.text);
    button.append(item.text);
    button.setAttribute("aria-pressed", String(item.selected));
    button.onclick = () => {
      category.value = item.value;
      category.dispatchEvent(new Event("input",{bubbles:true}));
      tiles.querySelector('[aria-pressed="true"]')?.focus({preventScroll:true});
    };
    tiles.append(button);
  }
}
category.addEventListener("input", showTiles);

function updateDirection() {
  const direction = form.elements.direction.value;
  const income = direction === "income";
  categoryLabel.textContent = income ? "收入类别" : "消费类别";
  channelLabel.textContent = income ? "收款账户" : "付款账户";
  // 两个方向的“其他”编号不同。只重建类别，保留已选的共用渠道。
  fillOptions(category, options ? options.categories[direction] : []);
  showTiles();
  for (const field of [category, channel]) {
    if (field.hasAttribute("aria-invalid")) {
      setError(field, optionError(field));
    }
  }
}

async function loadOptions() {
  request?.abort();
  request = new AbortController();
  const { signal } = request;
  fields.disabled = saveEntry.disabled = true;
  retry.hidden = true;
  saveEntry.hidden = false;
  showStatus("正在加载记账选项…");
  try {
    const response = await fetch("/api/bootstrap", { signal });
    if (!response.ok) throw new Error();
    const result = await response.json();
    if (signal.aborted) return;
    if (!result.ok) throw new Error();
    options = result.data;
    date.max = options.today;
    fillOptions(channel, options.channels);
    updateDirection();
    if (editingEntry) {
      category.value = editingEntry.category_id;
      channel.value = editingEntry.channel_id;
    } else {
      date.value = options.today;
      channel.value = preferences()?.channel_id || "";
    }
    showTiles();
    fields.disabled = saveEntry.disabled = false;
    showStatus("");
    amount.focus();
  } catch {
    if (signal.aborted) return;
    saveEntry.hidden = true;
    retry.hidden = false;
    showStatus("记账选项加载失败，请重试", "failure");
    retry.focus();
  }
}

function dateError() {
  if (date.validity.badInput) return "发生日期无效";
  if (!date.value) return "请选择发生日期";
  if (date.validity.rangeOverflow) return "发生日期不能晚于今天";
  return date.validity.valid ? "" : "发生日期无效";
}

function optionError(field) {
  const isCategory = field === category;
  const label = isCategory ? categoryLabel.textContent : channelLabel.textContent;
  if (!field.value) return "请选择" + label;
  const items = isCategory ? options.categories[form.elements.direction.value] : options.channels;
  return items.some((item) => String(item.id) === field.value) ? "" : "请重新选择" + label;
}

// 用独立对话框处理新增，避免回车提交收支或重置已填内容。
const optionDialog = document.querySelector("#option-dialog");
const optionForm = document.querySelector("#option-form");
const optionName = document.querySelector("#option-name");
const saveOption = document.querySelector("#save-option");
const cancelOption = document.querySelector("#cancel-option");
let optionTarget;

function openOptionDialog(target) {
  optionTarget = target;
  const label = target.labels[0].textContent;
  const income = form.elements.direction.value === "income";
  const scope = target === channel ? "收入和支出共用" : (income ? "仅用于收入" : "仅用于支出");
  document.querySelector("#option-heading").textContent = "新增" + label;
  document.querySelector("#option-hint").textContent = scope + "，保存后可在账本中重复使用。";
  optionForm.reset();
  setError(optionName, "");
  optionDialog.showModal();
}

document.querySelector("#add-category").addEventListener("click", () => openOptionDialog(category));
document.querySelector("#add-channel").addEventListener("click", () => openOptionDialog(channel));
optionName.addEventListener("input", () => setError(optionName, ""));
cancelOption.addEventListener("click", () => optionDialog.close());
optionDialog.addEventListener("cancel", (event) => {
  if (saveOption.disabled) event.preventDefault();
});

optionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (saveOption.disabled) return;
  const isCategory = optionTarget === category;
  const direction = form.elements.direction.value;
  const body = { name: optionName.value };
  if (isCategory) body.direction = direction;

  // 交由后端统一去首尾空白并查重。成功前不改变列表和当前选项。
  optionName.readOnly = cancelOption.disabled = saveOption.disabled = true;
  saveOption.textContent = "保存中…";
  try {
    const response = await fetch(isCategory ? "/api/categories" : "/api/channels", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(12000)
    });
    const result = await response.json();
    if (!response.ok || !result.ok) {
      setError(optionName, result.error?.message || "选项保存失败，请重试");
      return;
    }

    const item = result.data;
    changedOptions = true;
    const items = isCategory ? options.categories[direction] : options.channels;
    items.push(item);
    optionTarget.add(new Option(item.name, item.id, false, true));
    setError(optionTarget, "");
    optionDialog.close();
    showTiles();
    (isCategory ? tiles.querySelector('[aria-pressed="true"]') : channel)?.focus();
    showStatus("已新增并选中" + optionTarget.labels[0].textContent, "success");
  } catch {
    setError(optionName, "无法确认保存结果，请重新打开记账表单核对");
  } finally {
    optionName.readOnly = cancelOption.disabled = saveOption.disabled = false;
    saveOption.textContent = "保存并选中";
    if (optionDialog.open) optionName.focus();
  }
});

function openEntry(entry = null) {
  editingEntry = entry;
  form.reset();
  const heading = document.querySelector("#entry-heading");
  heading.textContent = "记一笔";
  form.querySelector(".directions").hidden = Boolean(entry);
  form.elements.direction.value = preferences()?.direction || "expense";
  if (entry) {
    form.elements.title.value = entry.title || "";
    heading.textContent = entry.direction === "income" ? "编辑收入" : "编辑支出";
    form.elements.direction.value = entry.direction;
    amount.value = amountYuan(entry.amount_cents);
    date.value = entry.occurred_on;
  }
  for (const field of [amount, date, category, channel]) setError(field, "");
  options = null;
  fillOptions(channel, []);
  updateDirection();
  dialog.showModal();
  loadOptions();
}

document.querySelector("#add-entry").addEventListener("click", () => openEntry());
bindEntryActions(openEntry);

closeEntry.addEventListener("click", () => dialog.close());
cancelEntry.addEventListener("click", () => dialog.close());
dialog.addEventListener("cancel", (event) => {
  if (cancelEntry.disabled) event.preventDefault();
});
dialog.addEventListener("close", () => {
  if (!dialog.open) request.abort();
  if (changedOptions) {
    changedOptions = false;
    loadEntries();
  }
});
retry.addEventListener("click", loadOptions);

form.addEventListener("input", (event) => {
  showStatus("");
  if (event.target.name === "direction") {
    updateDirection();
  } else if (event.target.hasAttribute("aria-describedby")) {
    setError(event.target, "");
  }
});

function setSaving(saving) {
  fields.disabled = saveEntry.disabled = cancelEntry.disabled = closeEntry.disabled = saving;
  saveEntry.textContent = saving ? "保存中…" : "保存";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (fields.disabled) return;
  setError(amount, amountError(amount.value));
  setError(date, dateError());
  setError(category, optionError(category));
  setError(channel, optionError(channel));
  const firstError = form.querySelector('[aria-invalid="true"]');
  if (firstError) {
    showStatus("请修正标出的字段", "failure");
    (firstError===category ? tiles.firstChild : firstError)?.focus();
    return;
  }
  const body = {
    direction: editingEntry?.direction ?? form.elements.direction.value,
    occurred_on: date.value,
    title: form.elements.title.value,
    amount_yuan: amount.value,
    category_id: Number(category.value),
    channel_id: Number(channel.value)
  };
  showStatus("");
  setSaving(true);
  let result;
  try {
    const url = editingEntry ? "/api/entries/" + editingEntry.id : "/api/entries";
    const response = await fetch(url, {
      method: editingEntry ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(12000)
    });
    result = await response.json();
    if (!response.ok || !result.ok) {
      if (result.error?.code === "ENTRY_NOT_FOUND") {
        dialog.close();
        loadEntries(result.error.message);
        return;
      }
      const field = form.elements.namedItem(result.error?.field);
      const message = result.error?.message || "保存失败，请重试";
      if ([amount, date, category, channel].includes(field)) {
        setError(field, message);
        showStatus("请修正标出的字段", "failure");
      } else {
        showStatus(message, "failure");
      }
      return;
    }
  } catch {
    showStatus("无法确认保存结果，请先核对明细，避免重复记账", "failure");
    return;
  } finally {
    setSaving(false);
    form.querySelector('[aria-invalid="true"]')?.focus();
  }

  // 补录和跨月更正都保留当前所选月份，刷新失败只重试查询。
  changedOptions = false;
  dialog.close();
  const months = result.data.affected_months;
  if (editingEntry) {
    loadEntries(months.length === 2 ? "已移至 " + months[1] : "已更正");
  } else {
    loadEntries("已记入 " + months[0], "已保存");
  }
});
