import { formatYuan } from "./money.js";

const daily = document.querySelector("#daily-chart");
const dailyTitle = daily.getAttribute("aria-label");
const category = document.querySelector("#category-chart");
const categoryContent = document.querySelector(".category-content");
const legend = document.querySelector("#category-legend");
const placeholders = document.querySelectorAll(".empty-chart");
const palette = ["#138D83", "#4568C6", "#EBAC4E", "#946BBD", "#DC7365"];
const percent = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });
const axisLabel = { color: "#51687C", fontSize: 14 };

// 图例增高和窗口缩放都会改变绘图区尺寸。
const observer = new ResizeObserver((changes) => {
  for (const { target, contentRect } of changes) {
    if (contentRect.width && contentRect.height) {
      window.echarts.getInstanceByDom(target)?.resize();
    }
  }
});

function draw(element, option) {
  let chart = window.echarts.getInstanceByDom(element);
  if (!chart) {
    chart = window.echarts.init(element);
    observer.observe(element);
  }
  chart.setOption({
    animation: false,
    textStyle: { fontFamily: "Microsoft YaHei, sans-serif" },
    ...option
  }, { notMerge: true });
}

export function showChartMessage(message, hint = "") {
  daily.hidden = categoryContent.hidden = true;
  daily.setAttribute("aria-label", dailyTitle);
  legend.replaceChildren();
  for (const element of [daily, category]) {
    window.echarts?.getInstanceByDom(element)?.clear();
  }
  for (const placeholder of placeholders) {
    placeholder.querySelector("p").textContent = message;
    placeholder.querySelector("small").textContent = hint;
    placeholder.hidden = false;
  }
}

function drawDaily(month, cents) {
  // 用元确定柱高，提示和最大值标签从原始分值生成。并列最高只标首日。
  const values = cents.map((value) => Number(value) / 100);
  const peak = values.indexOf(Math.max(...values));
  const days = cents.map((_, index) => index + 1);
  const describe = (index) =>
    month + "-" + String(days[index]).padStart(2, "0") + "　" + formatYuan(cents[index]) + " 元";
  daily.setAttribute("aria-label", dailyTitle + "，" + days.map((_, i) => describe(i)).join("，"));
  draw(daily, {
    grid: { top: 26, right: 12, bottom: 28, left: 46 },
    tooltip: {
      trigger: "axis", confine: true, axisPointer: { type: "shadow" },
      formatter: (items) => describe(items[0].dataIndex)
    },
    xAxis: {
      type: "category", data: days, axisTick: { show: false },
      axisLine: { lineStyle: { color: "#DBE5EB" } },
      axisLabel: {
        ...axisLabel, formatter: "{value}日", margin: 10,
        interval: (i) => i === 0 || i === days.length - 1 ||
          ((i + 1) % 5 === 0 && days.length - i > 3)
      }
    },
    yAxis: {
      type: "value", min: 0, minInterval: 0.01, splitNumber: 4,
      axisLabel, splitLine: { lineStyle: { color: "#DBE5EB" } }
    },
    series: [{
      type: "bar", data: values, barMaxWidth: 12,
      itemStyle: { color: "#18978C", borderRadius: [3, 3, 0, 0] },
      label: {
        show: true, position: "top", fontSize: 14, color: "#00796F", fontWeight: "bold",
        backgroundColor: "#fff", padding: [2, 4],
        formatter: ({ dataIndex }) => dataIndex === peak ? formatYuan(cents[peak]) : ""
      },
      labelLayout: ({ rect, labelRect }) => {
        const left = rect.x + (rect.width - labelRect.width) / 2;
        return {
          x: Math.max(0, Math.min(left, daily.clientWidth - labelRect.width)),
          y: rect.y - 6, align: "left", verticalAlign: "bottom"
        };
      }
    }]
  });
}

function drawCategories(items) {
  const rows = document.createDocumentFragment();
  const slices = items.map((item, index) => {
    const color = palette[index] || `hsl(${(index * 137.5) % 360}, 55%, 46%)`;
    const row = document.createElement("li");
    const name = document.createElement("span");
    const amount = document.createElement("strong");
    const share = document.createElement("span");
    name.className = "category-name";
    name.style.setProperty("--slice-color", color);
    name.textContent = item.category_name;
    amount.textContent = formatYuan(item.amount_cents);
    share.className = "category-share";
    share.textContent = percent.format(item.category_share) + "%";
    row.append(name, amount, share);
    rows.append(row);
    return { name: item.category_name, value: Number(item.amount_cents), itemStyle: { color } };
  });
  legend.replaceChildren(rows);
  draw(category, {
    tooltip: {
      confine: true,
      extraCssText: "max-width:100%; white-space:normal; overflow-wrap:anywhere;",
      formatter: ({ dataIndex }) => {
        // 自定义类别可能含 HTML 字符，提示框也只写入纯文本。
        const item = items[dataIndex];
        const tip = document.createElement("span");
        tip.textContent = item.category_name + "　" + formatYuan(item.amount_cents) +
          " 元　" + percent.format(item.category_share) + "%";
        return tip;
      }
    },
    series: [{
      type: "pie", radius: "93%", startAngle: 90, clockwise: true,
      data: slices, label: { show: false }, emphasis: { scaleSize: 3 },
      itemStyle: { borderColor: "#fff", borderWidth: 2 }
    }]
  });
}

export function renderCharts(report) {
  if (!report.has_expense) {
    showChartMessage("本月暂无消费记录", "记一笔支出后即可查看两张图。");
    return;
  }
  try {
    daily.hidden = categoryContent.hidden = false;
    for (const placeholder of placeholders) placeholder.hidden = true;
    drawCategories(report.by_category);
    drawDaily(report.month, report.daily_expense_cents);
  } catch {
    // 图表资源不可用时仍允许查看和操作已加载的明细。
    showChartMessage("图表无法显示，请刷新页面重试");
  }
}
