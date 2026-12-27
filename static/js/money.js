// 回填、汇总、明细与图表共用原始整数分，避免大额金额经过浮点数后丢失末位。
const numberFormat = new Intl.NumberFormat("zh-CN");

export function amountYuan(cents) {
  const digits = String(cents).padStart(3, "0");
  return digits.slice(0, -2) + "." + digits.slice(-2);
}

export function formatYuan(cents) {
  // 先分离负号，保证 −0.01 元这类不足一元的负结余也能正确显示。
  const text = String(cents);
  const negative = text.startsWith("-");
  const [yuan, fraction] = amountYuan(negative ? text.slice(1) : text).split(".");
  return (negative ? "−" : "") + numberFormat.format(BigInt(yuan)) + "." + fraction;
}

export function amountError(value) {
  if (!value) return "请输入金额";
  if (!/^-?[0-9]+(?:\.[0-9]+)?$/.test(value)) return "请用十进制数字填写金额";
  if (value.startsWith("-")) return "金额必须大于零";
  const [yuan, fraction = ""] = value.split(".");
  if (fraction.length > 2) return "金额最多保留两位小数";
  // 与后端一样按十进制文本检查整数分的范围，不经过浮点数或舍入。
  const digits = (yuan + fraction.padEnd(2, "0")).replace(/^0+/, "");
  if (!digits) return "金额必须大于零";
  const maximum = "9223372036854775807";
  if (digits.length > maximum.length || (digits.length === maximum.length && digits > maximum)) {
    return "金额超出可保存范围";
  }
  return "";
}
