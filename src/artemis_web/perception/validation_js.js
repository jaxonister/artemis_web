() => {
  const normalize = (value) =>
    String(value || "")
      .replace(/\s+/g, " ")
      .trim();

  const isVisible = (element) => {
    if (!element || !element.getBoundingClientRect) return false;
    const rect = element.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return false;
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

  const NOISE_SELECTOR = [
    "header",
    "footer",
    "nav",
    "aside",
    '[role="banner"]',
    '[role="contentinfo"]',
    '[role="navigation"]',
    '[role="complementary"]',
  ].join(",");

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

  const fieldName = (element) => {
    const name = normalize(element.getAttribute("name"));
    if (name) return name;
    const id = normalize(element.getAttribute("id"));
    if (id) return id;
    const aria = normalize(element.getAttribute("aria-label"));
    if (aria) return aria;
    const placeholder = normalize(element.getAttribute("placeholder"));
    if (placeholder) return placeholder;
    const title = normalize(element.getAttribute("title"));
    if (title) return title;
    return (element.tagName || "field").toLowerCase();
  };

  const describedText = (element) => {
    const ids = normalize(element.getAttribute("aria-describedby"))
      .split(/\s+/)
      .filter(Boolean);
    const parts = [];
    for (const id of ids) {
      const node = document.getElementById(id);
      if (!node) continue;
      const text = normalize(node.innerText || node.textContent);
      if (text) parts.push(text);
    }
    return parts.join(" ");
  };

  const results = [];
  const seen = new Set();
  const pushResult = (element, text) => {
    const cleaned = normalize(text).slice(0, 300);
    if (!cleaned || seen.has(cleaned)) return;
    seen.add(cleaned);
    results.push({
      text: cleaned,
      level: "error",
      selector: buildPath(element),
    });
  };

  const invalidSelector = ":invalid, [aria-invalid='true']";
  let invalidElements = [];
  try {
    invalidElements = Array.from(
      document.querySelectorAll(invalidSelector)
    );
  } catch (error) {
    invalidElements = [];
  }
  for (const element of invalidElements) {
    const tag = (element.tagName || "").toLowerCase();
    if (!["input", "select", "textarea"].includes(tag)) continue;
    if (tag === "input") {
      const type = (element.getAttribute("type") || "").toLowerCase();
      if (type === "hidden") continue;
    }
    if (!isVisible(element)) continue;
    const message = normalize(element.validationMessage);
    const ariaInvalid =
      element.getAttribute("aria-invalid") === "true";
    if (!message && !ariaInvalid) continue;
    const extra = describedText(element);
    const detail = message || extra || "字段校验未通过";
    pushResult(
      element,
      `页面校验失败：${fieldName(element)} - ${detail}`
    );
  }

  const errorSelectors = [
    '[class*="error"]',
    '[class*="invalid"]',
    '[class*="warn"]',
    ".field-error",
    ".error-text",
    ".help-block",
    '[role="alert"]',
    '[aria-live]',
  ];
  let errorNodes = [];
  const seenNodes = new Set();
  for (const selector of errorSelectors) {
    try {
      for (const node of Array.from(document.querySelectorAll(selector))) {
        if (!seenNodes.has(node)) {
          seenNodes.add(node);
          errorNodes.push(node);
        }
      }
    } catch (error) {
      continue;
    }
  }
  for (const element of errorNodes) {
    if (!isVisible(element)) continue;
    if (element.closest(NOISE_SELECTOR)) continue;
    if (element.closest("a")) continue;
    if (element.querySelector("form, input, select, textarea, button")) {
      continue;
    }
    const text = normalize(element.innerText || element.textContent);
    if (!text || text.length > 300) continue;
    if (results.some((item) => item.text.includes(text))) continue;
    pushResult(element, `页面校验失败：${text}`);
  }

  return results.slice(0, 8);
}
