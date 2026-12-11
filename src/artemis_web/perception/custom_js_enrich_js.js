(items) => {
  const normalize = (value) =>
    String(value || "").replace(/\s+/g, " ").trim();

  const normalizeXpath = (value) => {
    const text = String(value || "").trim();
    if (!text) return "";
    return text.startsWith("/") || text.startsWith("(") || text.startsWith(".")
      ? text
      : "/" + text;
  };

  const selectorOf = (item) =>
    String(item.selector || item.css_path || "").trim();

  const findElement = (item) => {
    const xpath = normalizeXpath(item.xpath);
    if (xpath) {
      try {
        return document.evaluate(
          xpath,
          document,
          null,
          XPathResult.FIRST_ORDERED_NODE_TYPE,
          null
        ).singleNodeValue;
      } catch (error) {
        return null;
      }
    }
    const selector = selectorOf(item);
    if (selector) {
      try {
        return document.querySelector(selector);
      } catch (error) {
        return null;
      }
    }
    return null;
  };

  const countMatches = (item) => {
    const xpath = normalizeXpath(item.xpath);
    if (xpath) {
      try {
        return document.evaluate(
          xpath,
          document,
          null,
          XPathResult.ORDERED_NODE_SNAPSHOT_TYPE,
          null
        ).snapshotLength;
      } catch (error) {
        return 0;
      }
    }
    const selector = selectorOf(item);
    if (selector) {
      try {
        return document.querySelectorAll(selector).length;
      } catch (error) {
        return 0;
      }
    }
    return 0;
  };

  const checkedPattern = /(^|[\s_-])(checked|selected|active|is-agree)([\s_-]|$)/;

  return items.map((item) => {
    const element = findElement(item);
    if (!element) {
      return {found: false, count: 0};
    }
    const rect = element.getBoundingClientRect();
    const style = window.getComputedStyle(element);
    const visible =
      rect.width > 0 &&
      rect.height > 0 &&
      style.display !== "none" &&
      style.visibility !== "hidden" &&
      parseFloat(style.opacity || "1") !== 0;
    const tag = element.tagName.toLowerCase();
    const className = normalize(element.getAttribute("class") || "");
    const role = (element.getAttribute("role") || "").toLowerCase();
    const ariaChecked = element.getAttribute("aria-checked");
    let checked = false;
    if (tag === "input") {
      checked = Boolean(element.checked);
    } else if (ariaChecked === "true") {
      checked = true;
    } else if (checkedPattern.test(className.toLowerCase())) {
      checked = true;
    }
    const enabled =
      !element.disabled &&
      element.getAttribute("aria-disabled") !== "true";
    return {
      found: true,
      count: countMatches(item),
      visible,
      tag,
      role,
      text: normalize(element.innerText || element.textContent || ""),
      value:
        ["input", "textarea", "select"].includes(tag)
          ? String(element.value || "")
          : "",
      checked,
      enabled,
      class_name: className.slice(0, 40),
      aria_label: normalize(element.getAttribute("aria-label") || ""),
      placeholder: normalize(element.getAttribute("placeholder") || ""),
      title: normalize(element.getAttribute("title") || ""),
      alt: normalize(element.getAttribute("alt") || ""),
      type: normalize(element.type || ""),
      href: normalize(element.getAttribute("href") || ""),
      test_id: normalize(element.getAttribute("data-testid") || ""),
      bbox: {
        x: rect.x,
        y: rect.y,
        width: rect.width,
        height: rect.height,
      },
    };
  });
}
