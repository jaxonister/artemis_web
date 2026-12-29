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

  const labelTextFor = (element) => {
    try {
      if (element.labels && element.labels.length) {
        const parts = Array.from(element.labels)
          .map((label) => normalize(label.innerText || label.textContent))
          .filter(Boolean);
        if (parts.length) return parts.join(" ");
      }
      if (element.id) {
        const label = document.querySelector(
          `label[for="${CSS.escape(element.id)}"]`
        );
        if (label) {
          const text = normalize(label.innerText || label.textContent);
          if (text) return text;
        }
      }
      const parentLabel = element.closest
        ? element.closest("label")
        : null;
      if (parentLabel) {
        const text = normalize(parentLabel.innerText || parentLabel.textContent);
        if (text) return text;
      }
    } catch (error) {
      return "";
    }
    return "";
  };

  const associatedSelectLabel = (element) => {
    try {
      const container =
        element.closest(".select2-container")
        || element.closest(".select2-selection, .select2");
      if (!container) return "";
      for (const sibling of [
        container.previousElementSibling,
        container.nextElementSibling,
      ]) {
        if (sibling && sibling.tagName
            && sibling.tagName.toLowerCase() === "select") {
          const label =
            labelTextFor(sibling)
            || normalize(sibling.getAttribute("aria-label"))
            || normalize(sibling.getAttribute("title"));
          if (label) return label;
        }
      }
      const match = String(container.id || "").match(
        /^select2-(.+)-container$/
      );
      if (match) {
        const select = document.getElementById(match[1]);
        if (select) {
          const label =
            labelTextFor(select)
            || normalize(select.getAttribute("aria-label"))
            || normalize(select.getAttribute("title"));
          if (label) return label;
        }
      }
    } catch (error) {
      return "";
    }
    return "";
  };

  const selectedControlText = (element) => {
    try {
      const container =
        element.closest(".select2-container, .select2-selection") || element;
      const rendered = container.querySelector
        ? container.querySelector(".select2-selection__rendered")
        : null;
      if (rendered) {
        const value =
          normalize(rendered.getAttribute("title"))
          || normalize(rendered.innerText || rendered.textContent);
        if (value) return value;
      }
    } catch (error) {
      // ignore
    }
    return (
      normalize(element.getAttribute("aria-valuetext"))
      || normalize(element.getAttribute("title"))
      || normalize(element.innerText || element.textContent)
    );
  };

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
    const isFormControl = ["input", "textarea", "select"].includes(tag);
    const marker = `${className} ${element.id || ""}`.toLowerCase();
    const isComboboxLike =
      role === "combobox"
      || marker.includes("select2-selection")
      || marker.includes("select2-container");
    let value = "";
    if (isFormControl) {
      value = String(element.value || "");
    } else if (isComboboxLike) {
      value = selectedControlText(element);
    }
    const label =
      labelTextFor(element)
      || (isComboboxLike ? associatedSelectLabel(element) : "");
    return {
      found: true,
      count: countMatches(item),
      visible,
      tag,
      role,
      text: normalize(element.innerText || element.textContent || ""),
      value,
      checked,
      enabled,
      class_name: className.slice(0, 40),
      label: label.slice(0, 60),
      name_attr: normalize(element.getAttribute("name") || ""),
      id_attr: normalize(element.getAttribute("id") || ""),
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
