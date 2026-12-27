// 回填、明细与图表共用原始整数分，避免大额金额经过浮点数后丢失末位。
const numberFormat = new Intl.NumberFormat("zh-CN");

export function amountYuan(cents) {
  const digits = String(cents).padStart(3, "0");
  return digits.slice(0, -2) + "." + digits.slice(-2);
}

export function formatYuan(cents) {
  const [yuan, fraction] = amountYuan(cents).split(".");
  return numberFormat.format(BigInt(yuan)) + "." + fraction;
}
