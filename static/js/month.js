import { loadEntries } from "./details.js";

// 页面唯一已选月份为 <time> 的 datetime，选择面板中的年份仅供浏览。
const selectedMonth = document.querySelector("#selected-month");
const previousMonth = document.querySelector("#previous-month");
const nextMonth = document.querySelector("#next-month");
const picker = document.querySelector("#month-picker");
const yearInput = document.querySelector("#year");
const previousYear = document.querySelector("#previous-year");
const nextYear = document.querySelector("#next-year");
const monthButtons = picker.querySelectorAll("[data-month]");

function selectMonth(year, month) {
  const value = String(year).padStart(4, "0") + "-" + String(month).padStart(2, "0");
  selectedMonth.dateTime = value;
  selectedMonth.textContent = `${year} 年 ${month} 月`;
  document.title = `个人账本 · ${selectedMonth.textContent}`;
  previousMonth.disabled = value === "0001-01";
  nextMonth.disabled = value === "9999-12";
  picker.hidePopover();
  loadEntries();
}

function moveMonth(step) {
  const [year, month] = selectedMonth.dateTime.split("-").map(Number);
  // 按月份序号计算，避免从 31 日切到短月份时跳月。
  const index = year * 12 + month - 1 + step;
  selectMonth(Math.floor(index / 12), index % 12 + 1);
}

function updatePicker() {
  const year = yearInput.valueAsNumber;
  previousYear.disabled = !yearInput.validity.valid || year <= 1;
  nextYear.disabled = !yearInput.validity.valid || year >= 9999;
  const [selectedYear, month] = selectedMonth.dateTime.split("-").map(Number);
  for (const button of monthButtons) {
    const active = year === selectedYear && Number(button.dataset.month) === month;
    button.setAttribute("aria-pressed", String(active));
  }
}

previousMonth.addEventListener("click", () => moveMonth(-1));
nextMonth.addEventListener("click", () => moveMonth(1));
picker.addEventListener("beforetoggle", (event) => {
  if (event.newState === "open") {
    yearInput.value = selectedMonth.dateTime.slice(0, 4);
    updatePicker();
  }
});
previousYear.addEventListener("click", () => {
  yearInput.stepDown();
  updatePicker();
});
nextYear.addEventListener("click", () => {
  yearInput.stepUp();
  updatePicker();
});
yearInput.addEventListener("input", updatePicker);

for (const button of monthButtons) {
  button.addEventListener("click", () => {
    if (yearInput.reportValidity()) {
      selectMonth(yearInput.valueAsNumber, Number(button.dataset.month));
    }
  });
}

document.querySelector("#this-month").addEventListener("click", () => {
  const today = new Date();
  selectMonth(today.getFullYear(), today.getMonth() + 1);
});

loadEntries();
