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
