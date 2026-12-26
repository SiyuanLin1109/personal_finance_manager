// 首页、切月和保存后的明细查询共用同一个入口。
const selectedMonth = document.querySelector("#selected-month");
const list = document.querySelector("#entry-list");
const status = document.querySelector("#ledger-status");
const retry = document.querySelector("#reload-entries");
const numberFormat = new Intl.NumberFormat("zh-CN");
let requestNumber = 0;

function showMessage(message) {
  const row = document.createElement("tr");
  const cell = row.insertCell();
  cell.colSpan = 5;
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

    const cents = BigInt(entry.amount_cents);
    const yuan = numberFormat.format(cents / 100n);
    const fraction = String(cents % 100n).padStart(2, "0");
    row.insertCell().textContent = (income ? "+" : "−") + yuan + "." + fraction;
    rows.append(row);
  }
  list.replaceChildren(rows);
}

export async function loadEntries(savedMonth) {
  const month = selectedMonth.dateTime;
  const current = ++requestNumber;
  status.className = "";
  status.textContent = savedMonth ? "已记入 " + savedMonth : "";
  retry.hidden = true;
  list.setAttribute("aria-busy", "true");
  showMessage("正在加载明细…");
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
    // SQLite 整数分可能超过 JS 安全整数范围，此时保留 JSON 中的原始数字。
    const result = JSON.parse(text, (key, value, context) => {
      if (key === "amount_cents" && !Number.isSafeInteger(value)) return context.source;
      return value;
    });
    if (!result.ok || result.data.month !== month || !Array.isArray(result.data.entries)) {
      throw new Error();
    }
    renderEntries(result.data.entries);
  } catch {
    if (current !== requestNumber) return;
    status.className = "failure";
    status.textContent = savedMonth ? "已保存，明细加载失败" : "明细加载失败";
    showMessage("明细加载失败，请点击上方“重新加载”");
    retry.hidden = false;
  } finally {
    if (current === requestNumber) list.setAttribute("aria-busy", "false");
  }
}

// 即使刚才保存成功，也只重试读取，避免重复记账。
retry.addEventListener("click", () => loadEntries());
