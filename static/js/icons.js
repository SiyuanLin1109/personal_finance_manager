const shapes = {
  "coffee": [
    "#ffead5",
    "M-9-4H6v5a7 7 0 0 1-7 7h-1a7 7 0 0 1-7-7Zm15 1q9-1 4 5Q9 4 6 4M-9 10H9M-5-11q-2 1 0 4m5-4q-2 1 0 4"
  ],
  "train": [
    "#e4edff",
    "M-8-7q0-3 3-3H5q3 0 3 3V4q0 3-3 3H-5q-3 0-3-3ZM-8 0H8M-4 4h1m6 0h1m-8 3-3 4M4 7l3 4M-2-6h4"
  ],
  "work": [
    "#eaf7c7",
    "M-10-3q0-3 3-3H7q3 0 3 3V6q0 3-3 3H-7q-3 0-3-3ZM-4-6v-4h8v4M-10-1Q0 5 10-1M0 0v4"
  ],
  "bag": [
    "#eee7ff",
    "M-8-5H8l2 15h-20ZM-4-3v-3a4 4 0 0 1 8 0v3M-3 2q3 5 6 0"
  ],
  "food": [
    "#ffe3ec",
    "M-10-2h20Q9 8 0 8T-10-2ZM-5 10H5M-5-6q-2-2 0-5m5 5q-2-2 0-5m5 5q-2-2 0-5"
  ],
  "house": [
    "#eae3ff",
    "M-11-1 0-10 11-1M-8-3V9h6V2h4v7h6V-3"
  ],
  "music": [
    "#efe8ff",
    "M-4 5v-12l13-3V3M-4 3q-7-1-7 4t7 1ZM9 0Q2-1 2 4t7 1Z"
  ],
  "cloud": [
    "#e5efff",
    "M-7 6a5 5 0 0 1-1-10 7 7 0 0 1 14-1 5.6 5.6 0 0 1 1 11Z"
  ],
  "wifi": [
    "#e3f6ec",
    "M-10-5q10-9 20 0M-7-1q7-6 14 0M-4 3q4-4 8 0M-1 7h2"
  ],
  "gym": [
    "#ffe4cf",
    "M-6 0H6M-6-7V7M6-7V7M-10-4v8M10-4v8"
  ],
  "movie": [
    "#ffe0ec",
    "M-10-8H10V8H-10ZM-3-4 4 0-3 4Z"
  ],
  "extra": [
    "#e9e9f1",
    "M-10-8H-2V0H-10ZM2-8H10V0H2ZM-10 4h8m-8 5h8m4-5h8m-8 5h8"
  ],
  "income": [
    "#e4f6c8",
    "M7-7-7 7m0-12V7H5"
  ],
  "expense": [
    "#ede8ff",
    "M-7 7 7-7M-5-7H7V5"
  ],
  "wallet": [
    "#ffeac7",
    "M8-5v-5L-9-6V8H10V-5H-9M10-1H4a2.5 2.5 0 0 0 0 5h6"
  ],
  "calendar": [
    "#ede8ff",
    "M-9-7H9V9H-9ZM-5-10v6m10-6v6M-9-1H9M-5 4h2m5 0h2"
  ],
  "card": [
    "#ede8ff",
    "M-10-7H10V7H-10ZM-10-2h20M-6 3h3"
  ],
  "camera": [
    "#ffecd2",
    "M-10-5H-5l2-4h6l2 4h5V8H-10ZM4 1a4 4 0 1 1-8 0 4 4 0 1 1 8 0"
  ],
  "shield": [
    "#e8f5d9",
    "M0-10 9-6Q9 6 0 11-9 6-9-6ZM-4 0l3 3 5-6"
  ],
  "plane": [
    "#e8f7c2",
    "M-10-2 10-10 3 10-1 2ZM-1 2 10-10"
  ],
  "book": [
    "#e4edff",
    "M-9-9H8V9H-9ZM-4-9V9m4-13h5"
  ]
};

const categoryIcons = {
  "服饰": "bag", "日用": "bag", "餐饮": "food", "居住": "house", "交通": "train",
  "娱乐": "movie", "平台订阅": "music", "工资": "work", "生活费": "wallet",
  "兼职": "work", "奖金": "income", "学习": "book"
};

export function icon(name) {
  const [fill, path] = Object.hasOwn(shapes, name) ? shapes[name]
    : shapes[Object.hasOwn(categoryIcons, name) ? categoryIcons[name] : "extra"];
  return `<svg class="icon" viewBox="-20 -20 40 40" aria-hidden="true">
    <circle r="20" fill="${fill}"></circle>
    <path d="${path}" fill="none" stroke="#1c1d23" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"></path>
  </svg>`;
}
