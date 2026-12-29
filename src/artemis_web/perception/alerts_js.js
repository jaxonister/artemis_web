() => {
  const selectors = [
    '[role="alert"]',
    '[aria-live]',
    ".alert",
    '[class*="alert"]',
    '[class*="error"]',
    '[class*="toast"]',
    '[class*="notice"]',
  ];

  // 语义化的页头/页脚/导航容器，里面的文本永远不是业务提示。
  const NOISE_CONTAINER_SELECTOR = [
    "header",
    "footer",
    "nav",
    "aside",
    '[role="banner"]',
    '[role="contentinfo"]',
    '[role="navigation"]',
    '[role="complementary"]',
  ].join(",");

  // 很多站点的页脚/导航是普通 div，只能靠类名或 id 词元识别，
  // 例如 site-footer-wrapper、site-header、left-menu。
  const NOISE_TOKEN_PATTERN =
    /(^|[-_])(footer|header|nav|navbar|breadcrumb|sidebar|menu|topbar|toolbar)([-_]|$)/i;

  const normalize = (value) =>
    String(value || "")
      .replace(/\s+/g, " ")
      .trim();

  const isVisible = (element) => {
    const rect = element.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) {
      return false;
    }
    const style = window.getComputedStyle(element);
    if (
      style.display === "none" ||
      style.visibility === "hidden" ||
      parseFloat(style.opacity || "1") === 0
    ) {
      return false;
    }
    return true;
  };

  // 链接是导航，不是提示消息。
  const isLink = (element) => Boolean(element.closest("a"));

  const isInNoiseContainer = (element) => {
    if (element.closest(NOISE_CONTAINER_SELECTOR)) {
      return true;
    }
    // 从父节点开始检查，避免误伤 alert-footer 这类消息自身类名。
    let current = element.parentElement;
    while (current && current !== document.body) {
      const marker = `${current.id || ""} ${current.className || ""}`;
      if (NOISE_TOKEN_PATTERN.test(marker)) {
        return true;
      }
      current = current.parentElement;
    }
    return false;
  };

  const buildPath = (element) => {
    const parts = [];
    let current = element;
    while (current && current.tagName) {
      if (current.id) {
        parts.unshift(`#${CSS.escape(current.id)}`);
        break;
      }
      let segment = current.tagName.toLowerCase();
      const parent = current.parentElement;
      if (parent) {
        const siblings = Array.from(parent.children).filter(
          (sibling) => sibling.tagName === current.tagName
        );
        if (siblings.length > 1) {
          segment += `:nth-of-type(${siblings.indexOf(current) + 1})`;
        }
      }
      parts.unshift(segment);
      current = current.parentElement;
    }
    return parts.join(" > ");
  };

  const seen = new Set();
  const alerts = [];

  for (const selector of selectors) {
    let nodes = [];
    try {
      nodes = Array.from(document.querySelectorAll(selector));
    } catch (error) {
      continue;
    }
    for (const element of nodes) {
      if (seen.has(element)) {
        continue;
      }
      seen.add(element);
      if (
        (element.getAttribute("aria-live") || "").toLowerCase() ===
        "off"
      ) {
        continue;
      }
      if (!isVisible(element)) {
        continue;
      }
      if (isLink(element) || isInNoiseContainer(element)) {
        continue;
      }
      const text = normalize(
        element.innerText || element.textContent
      );
      if (!text) {
        continue;
      }
      const className = String(
        element.className || ""
      ).toLowerCase();
      let level = "info";
      if (className.includes("error")) {
        level = "error";
      } else if (className.includes("warn")) {
        level = "warning";
      } else if (className.includes("success")) {
        level = "success";
      }
      alerts.push({
        text: text.slice(0, 300),
        level,
        selector: buildPath(element),
      });
    }
  }

  return alerts;
}
