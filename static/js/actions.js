import { $, escape, money, account } from "./views.js";
import { amountYuan } from "./money.js";

const dialog = $("#action-dialog");
const form = $("#action-form");
const fields = $("#action-fields");
const submit = form.querySelector('[type="submit"]');
const cancel = form.querySelector(".cancel");
const close = form.querySelector(".close");
let save;
let reload;

function open(title, html, handler, label = "保存") {
  $("#action-title").textContent = title;
  fields.innerHTML = html;
  $("#action-error").textContent = "";
  submit.hidden = !handler;
  submit.textContent = label;
  cancel.textContent = handler ? "取消" : "关闭";
  submit.classList.toggle("danger", label === "确认删除");
  save = handler;
  dialog.showModal();
  (fields.querySelector("input,select") || cancel).focus();
}

function field(label, name, value = "", attrs = "required maxlength=80") {
  return `<label>${label}<input name="${name}" value="${escape(value)}" ${attrs}></label>`;
}

function options(label, name, items, selected) {
  return `<label>${label}<select name="${name}" required>${items.map(item =>
    `<option value="${escape(item.id)}" ${item.id===selected?"selected":""}>${escape(item.name)}</option>`).join("")}</select></label>`;
}

function amount(label="金额（元）", value="") {
  return field(label,"amount_yuan",value,'inputmode="decimal" required placeholder="0.00"');
}

function yuan(cents) {
  return BigInt(cents)<0n ? "-" + amountYuan(String(cents).slice(1)) : amountYuan(cents);
}

async function write(path, data, method="POST") {
  const response = await fetch("/api/"+path,{
    method, headers:{"Content-Type":"application/json"},
    body:method==="DELETE"?undefined:JSON.stringify(data),
    signal: AbortSignal.timeout(12000)
  });
  const result = await response.json();
  if (!response.ok || !result.ok) throw new Error(result.error?.message || "保存失败，请重试");
}

export function exportCSV(entries, month) {
  function quote(value) {
    const text = String(value);
    const safe = /^\s*[=+@\-]/.test(text) ? "'"+text : text;
    return '"' + safe.replaceAll('"','""') + '"';
  }
  const rows = entries.map(e=>[e.occurred_on, e.title||e.category_name, e.direction==="income"?"收入":"支出",
    e.category_name,e.channel_name,amountYuan(e.amount_cents)].map(quote).join(","));
  const url = URL.createObjectURL(new Blob(["\uFEFF发生日期,交易名称,方向,类别,账户,金额（元）\r\n", rows.join("\r\n")],{type:"text/csv;charset=utf-8"}));
  const link = document.createElement("a");
  link.href=url;
  link.download="星球账本-"+month+".csv";
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export function notices(report) {
  const {workspace:w,options,month,budget,entries} = report;
  const notes = [];
  if (w.prefs.budget_alert && budget) {
    for (const b of [budget.total,...budget.categories]) {
      if (b.status!=="normal") notes.push((b.category_name||"总预算")+"已用 "+Number(b.budget_usage.toFixed(1))+"%");
    }
  }
  const today = Date.parse(options.today);
  if (w.prefs.bill_alert) {
    for (const b of w.bills) {
      if (!b.entry_id && Date.parse(b.due)<=today+86400000) notes.push(b.name+" · "+b.due+" 到期 · "+money(b.amount_cents)+" 待确认");
    }
  }
  if (month === options.today.slice(0,7)) {
    if (w.prefs.daily_alert && new Date().getHours()>=21 && !entries.some(e=>e.occurred_on===options.today)) notes.push("今天还没有记账");
    if (w.prefs.weekly_alert && new Date(today).getUTCDay()===1) {
      const changes = Object.entries(w.changes).filter(([day])=>Date.parse(day)>=today-7*86400000&&Date.parse(day)<today);
      notes.push("上周净收支 "+money(changes.reduce((n,[,v])=>n+BigInt(v),0n)));
    }
  }
  return notes;
}

export function runAction(key,id,report) {
  const {workspace:w,options:opts,month} = report;
  const prefs = w.prefs;
  const channel = options("账户","channel_id",w.accounts,prefs.channel_id);
  const name = field("名称","name");
  const bill = w.bills.find(b=>b.id===id);
  const goal = w.goals.find(g=>g.id===id);
  const directions = [{id:"expense",name:"支出"},{id:"income",name:"收入"}];
  const hint = text=>"<small>"+text+"</small>";
  const remove = (type,note)=>open("确认删除？",note,()=>write(type+"/"+id,null,"DELETE"),"确认删除");
  switch (key) {
    case "preferences":
      return open("个人资料与记账偏好",field("昵称","nickname",prefs.nickname)+
        options("默认账户","channel_id",[{id:"",name:"每次选择"},...w.accounts],prefs.channel_id)+
        options("默认记账方向","direction",directions,prefs.direction),
        data=>write("preferences",{...data,channel_id:Number(data.channel_id)||null},"PUT"));
    case "notices":
      return open("本月提醒",notices(report).map(n=>"<p>"+escape(n)+"</p>").join("")||"暂无提醒");
    case "new-category":
      return open("添加类别",options("收支方向","direction",directions)+name,data=>write("categories",data));
    case "account": {
      const a = w.accounts.find(a=>a.id===id);
      return open(a?a.name:"添加账户",(a?"":name)+field("期初余额（元）","opening_yuan",yuan(a?.opening_cents??0),'required inputmode="decimal"')+
        hint("这是所有历史流水之前的余额。更改后，会影响各月余额和净资产曲线。")+
        field("卡号末四位（选填）","suffix",a?.suffix||"",'inputmode="numeric" maxlength="4"'),
        data=>write(a?"accounts/"+id:"accounts",data,a?"PUT":"POST"));
    }
    case "transfer":
      $("#entry-dialog").close();
      return open("账户转账",hint("只调整本地账户余额，不会实际转款，也不计入收支。")+
        options("转出账户","source_id",w.accounts,prefs.channel_id)+
        options("转入账户","destination_id",w.accounts,w.accounts.find(a=>a.id!==(prefs.channel_id||w.accounts[0].id))?.id)+
        amount()+field("转账日期","occurred_on",opts.today,'type="date" max="'+opts.today+'" required'),
        data=>write("transfers",{...data,source_id:Number(data.source_id),destination_id:Number(data.destination_id)}),"记录转账");
    case "remove-transfer":
      return remove("transfers","撤销这笔转账后，将同时还原两个账户的余额。");
    case "goal":
    case "edit-goal":
      return open(goal?"编辑储蓄目标":"新建储蓄目标",field("名称","name",goal?.name||"")+
        amount("目标金额（元）",goal?amountYuan(goal.target_cents):"")+
        field("目标月份","deadline",goal?.deadline||month,'type="month" required')+
        options("图案","icon",[{id:"travel",name:"旅行箱"},{id:"camera",name:"相机"},{id:"shield",name:"盾牌"}],goal?.icon)+
        (goal?'<button type="button" id="delete-goal">删除目标</button>':""),
        data=>write(goal?"goals/"+id:"goals",data,goal?"PUT":"POST"));
    case "deposit":
      return open("存入 · "+goal.name,hint("还差 "+money(BigInt(goal.target_cents)-BigInt(goal.saved))+"。仅标记已有资金，不改变余额。")+
        amount()+channel,data=>write("goals/"+id+"/deposits",{...data,channel_id:Number(data.channel_id)}),"确认存入");
    case "remove-deposit":
      return remove("deposits","撤销该笔存入记录，账户余额不变。");
    case "bill":
      return open("新增周期账单",name+amount()+field("每月扣款日","day","",'type="number" min="1" max="31" required')+
        hint("从 "+month+" 开始，短月按月末处理。到期手动确认，系统不会自动扣款。")+
        channel+options("支出类别","category_id",opts.categories.expense),
        data=>write("bills",{...data,month,channel_id:Number(data.channel_id),category_id:Number(data.category_id),day:Number(data.day)}));
    case "pay":
      return open("确认记为支出？",escape(bill.name)+" · "+money(bill.amount_cents)+
        hint(bill.due+" · "+account(w,bill.channel_id)+"。请确认这笔支出尚未记录，以免重复记账。"),
        ()=>write("bills/"+id+"/pay",{month}),"确认入账");
    case "remove-bill":
      return remove("bills","移除全部月份的「"+escape(bill.name)+"」计划，保留已记入的支出。");
    case "export-all":
      return exportCSV(report.entries,month);
  }
}

export function bindActions(refresh, getReport) {
  reload = refresh;
  document.addEventListener("click",async event=>{
    const button = event.target.closest("button");
    const report = getReport();
    if (!button || !report || submit.disabled) return;
    const {actionName,id,pref,themeChoice} = button.dataset;
    if (button.id==="delete-goal") {
      const goalId = dialog.dataset.id;
      open("删除储蓄目标？","同时删除该目标下的全部存入记录。",()=>write("goals/"+goalId,null,"DELETE"),"确认删除");
    } else if (actionName) {
      dialog.dataset.id = id || "";
      runAction(actionName,Number(id),report);
    } else if (pref || themeChoice) {
      button.disabled = true;
      try {
        await write("preferences",pref?{[pref]:!report.workspace.prefs[pref]}:{theme:themeChoice},"PUT");
        reload();
      } catch (error) {
        open("偏好保存失败",escape(error.message));
      } finally {
        button.disabled = false;
      }
    }
  });
}

cancel.onclick = close.onclick = ()=>dialog.close();
dialog.oncancel = e=>{if(submit.disabled) e.preventDefault();};
form.onsubmit = async event=>{
  event.preventDefault();
  if (submit.disabled || !save) return;
  submit.disabled = cancel.disabled = close.disabled = true;
  try {
    await save(Object.fromEntries(new FormData(form)));
    dialog.close();
    reload("已保存");
  } catch (error) {
    $("#action-error").textContent = error.message;
  } finally {
    submit.disabled = cancel.disabled = close.disabled = false;
  }
};
