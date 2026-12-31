import { formatYuan } from "./money.js";

const daily = document.querySelector("#daily-chart");
const dailyTitle = daily.getAttribute("aria-label");
const category = document.querySelector("#category-chart");
const categoryContent = document.querySelector(".category-content");
const legend = document.querySelector("#category-legend");
const placeholders = document.querySelectorAll(".empty-chart");
const palette = ["#855ef1","#bdeb61","#ffb674","#7fa6f9","#ed93b5","#bdbbcc"];
const percent = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });
const axisLabel = { color: "#898996", fontSize: 14 };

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
      axisLine: { lineStyle: { color: "#d9d9e550" } },
      axisLabel: {
        ...axisLabel, formatter: "{value}日", margin: 10,
        interval: (i) => i === 0 || i === days.length - 1 ||
          ((i + 1) % 5 === 0 && days.length - i > 3)
      }
    },
    yAxis: {
      type: "value", min: 0, minInterval: 0.01, splitNumber: 4,
      axisLabel, splitLine: { lineStyle: { color: "#d9d9e550" } }
    },
    series: [{
      type: "bar", data: values, barMaxWidth: 12,
      itemStyle: { color: "#805bee", borderRadius: [3, 3, 0, 0] },
      label: {
        show: true, position: "top", fontSize: 14, color: "#6747c3", fontWeight: "bold",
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
      type: "pie", radius: ["61%","90%"], startAngle: 90, clockwise: true,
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

// 首页卡片重建前释放图表，避免旧画布继续被观察。
export function disposeNet() {
  const element = document.getElementById("net-chart");
  if (element) {
    observer.unobserve(element);
    window.echarts?.getInstanceByDom(element)?.dispose();
  }
}

function assetSeries(report, range) {
  const { history, changes, opening } = report.workspace;
  const start = history.slice(-range)[0].month + "-01";
  let end = report.month + "-" + report.daily_expense_cents.length;
  if (report.options.today.startsWith(report.month)) end = report.options.today;
  let balance = BigInt(opening);
  for (const [day,delta] of Object.entries(changes)) {
    if (day < start) balance += BigInt(delta);
  }
  const labels = [], values = [];
  for (let day=Date.parse(start);day<=Date.parse(end);day+=86400000) {
    const key = new Date(day).toISOString().slice(0,10);
    balance += BigInt(changes[key] || 0);
    labels.push(key);
    values.push(balance);
  }
  return {labels,values};
}

export function renderTrend(report, home, state) {
  const element = document.getElementById(home?"net-chart":"history-chart");
  if (!element) return;
  if (!window.echarts) {
    element.textContent = "图表资源未加载";
    return;
  }
  const history = report.workspace.history.slice(-state.history);
  const {labels,values} = home ? assetSeries(report,state.range) : {labels:history.map(h=>h.month)};
  const series = home ? [{
    type:"line",smooth:0.25,showSymbol:values.length===1,symbolSize:9,
    data:values.map(value=>Number(value)/100),
    lineStyle:{width:3.5},areaStyle:{color:new window.echarts.graphic.LinearGradient(0,0,0,1,[
      {offset:0,color:"#865fff55"},{offset:1,color:"#865fff04"}
    ])}
  }] : ["income","expense"].map((key,i)=>({
    type:"bar",name:i?"支出":"收入",data:history.map(h=>Number(h[key])/100),
    barMaxWidth:40,itemStyle:{borderRadius:[6,6,0,0]}
  }));
  draw(element,{
    color:["#7954ef","#bce863"],
    grid:{left:8,right:16,top:home?20:48,bottom:6,containLabel:true},
    legend:{show:!home,top:0,textStyle:{color:"#898996"}},
    tooltip:{trigger:"axis",confine:true,backgroundColor:"#22222c",borderWidth:0,
      textStyle:{color:"#fff"},formatter:items=>{
        const i=items[0].dataIndex;
        return labels[i]+(home?"<br>¥ "+formatYuan(values[i]):
          "<br>收入 ¥ "+formatYuan(history[i].income)+"<br>支出 ¥ "+formatYuan(history[i].expense));
      }},
    xAxis:{type:"category",data:labels,boundaryGap:!home,axisTick:{show:false},axisLine:{show:false},
      axisLabel:{...axisLabel,margin:16,hideOverlap:true,
        interval:home?((i,key)=>state.range===1 ? i%5===0 : key.endsWith("-01")):"auto",
        formatter:key=>home&&state.range===1?key.slice(5):Number(key.slice(5,7))+" 月"}},
    yAxis:{type:"value",scale:home,splitNumber:4,axisLabel:{...axisLabel,
      formatter:v=>Math.abs(v)>=10000?Number((v/10000).toFixed(2))+" 万":v},
      splitLine:{lineStyle:{color:"#aaaabb55",type:"dashed"}}},
    series
  });
}
