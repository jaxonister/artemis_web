// 复制为 filters/custom_extractor.js 后，在 .env 中开启
// ARTEMIS_WEB_CUSTOM_JS_ENABLED=true
() => {
  return [
    {
      xpath: "/html/body/button",
      tag: "button",
      role: "button",
      name: "关闭",
    },
  ];
};
