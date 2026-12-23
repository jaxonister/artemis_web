(options) => {
  const maxInteractive = (options && options.maxInteractive) || 150;
  const maxText = (options && options.maxText) || 100;
  const maxTextLength = (options && options.maxTextLength) || 60;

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

  const interactiveTags = new Set([
    "a",
    "button",
    "input",
    "select",
    "textarea",
    "summary",
    "canvas",
  ]);
  const interactiveRoles = new Set([
    "button",
    "link",
    "checkbox",
    "radio",
    "tab",
    "menuitem",
    "option",
    "combobox",
    "textbox",
    "switch",
    "slider",
    "spinbutton",
  ]);

  const isInteractive = (element, tag) => {
    if (interactiveTags.has(tag)) {
      return true;
    }
    if (element.isContentEditable) {
      return true;
    }
    const role = (element.getAttribute("role") || "").toLowerCase();
    if (interactiveRoles.has(role)) {
      return true;
    }
    if (element.hasAttribute("onclick")) {
      return true;
    }
    if (element.getAttribute("draggable") === "true") {
      return true;
    }
    const marker = `${element.id || ""} ${element.className || ""}`
      .toLowerCase();
    if (marker.includes("draggable")) {
      return true;
    }
    return false;
  };

  const isTextElement = (tag) =>
    [
      "h1",
      "h2",
      "h3",
      "h4",
      "h5",
      "h6",
      "p",
      "label",
      "li",
      "td",
      "th",
      "legend",
      "summary",
    ].includes(tag);

  const inferRole = (element, tag, type) => {
    const explicit = (element.getAttribute("role") || "").toLowerCase();
    if (explicit) {
      return explicit;
    }
    if (tag === "button") {
      return "button";
    }
    if (tag === "a" && element.hasAttribute("href")) {
      return "link";
    }
    if (tag === "select") {
      return "combobox";
    }
    if (tag === "textarea") {
      return "textbox";
    }
    if (tag === "summary") {
      return "button";
    }
    if (tag === "img") {
      return "img";
    }
    if (/^h[1-6]$/.test(tag)) {
      return "heading";
    }
    if (tag === "input") {
      if (type === "checkbox") {
        return "checkbox";
      }
      if (type === "radio") {
        return "radio";
      }
      if (["submit", "button", "reset", "file"].includes(type)) {
        return "button";
      }
      if (type === "range") {
        return "slider";
      }
      if (type === "number") {
        return "spinbutton";
      }
      return "textbox";
    }
    return "";
  };

  const labelFor = (element) => {
    if (element.id) {
      const label = document.querySelector(
        `label[for="${CSS.escape(element.id)}"]`
      );
      if (label) {
        return normalize(label.textContent);
      }
    }
    const parentLabel = element.closest("label");
    if (parentLabel) {
      return normalize(parentLabel.textContent);
    }
    return "";
  };

  const accessibleName = (element) => {
    const ariaLabel = normalize(element.getAttribute("aria-label"));
    if (ariaLabel) {
      return ariaLabel;
    }
    const labelledBy = element.getAttribute("aria-labelledby");
    if (labelledBy) {
      const parts = labelledBy
        .split(/\s+/)
        .map((id) => {
          const node = document.getElementById(id);
          return node ? normalize(node.textContent) : "";
        })
        .filter(Boolean);
      if (parts.length) {
        return normalize(parts.join(" "));
      }
    }
    const tag = element.tagName.toLowerCase();
    if (["input", "select", "textarea"].includes(tag)) {
      const label = labelFor(element);
      if (label) {
        return label;
      }
    }
    if (tag === "img") {
      const alt = normalize(element.getAttribute("alt"));
      if (alt) {
        return alt;
      }
    }
    const text = normalize(element.innerText || element.textContent);
    if (text) {
      return text;
    }
    const placeholder = normalize(element.getAttribute("placeholder"));
    if (placeholder) {
      return placeholder;
    }
    return normalize(element.getAttribute("title"));
  };

  const buildPathInRoot = (element, root) => {
    const parts = [];
    let current = element;
    while (current && current !== root) {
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
      current = parent;
    }
    return parts.join(" > ");
  };

  const buildPath = (element) => {
    const root = element.getRootNode();
    if (root instanceof ShadowRoot) {
      return `${buildPath(root.host)} ${buildPathInRoot(element, root)}`;
    }
    return buildPathInRoot(element, document);
  };

  const modalSelectors = [
    '[role="dialog"]',
    '[aria-modal="true"]',
    "dialog[open]",
    ".modal-outer-container",
    ".modal-middle-container",
    ".modal-inner-container",
    '[class*="login-modal"]',
    '[class*="modal-container"]',
    '[class*="modal-body"]',
  ];

  const modalScore = (node) => {
    const rect = node.getBoundingClientRect();
    let hasForm = 0;
    try {
      hasForm = node.querySelector(
        "input, textarea, select, form"
      )
        ? 1
        : 0;
    } catch (error) {
      hasForm = 0;
    }
    const style = window.getComputedStyle(node);
    const fixed =
      style.position === "fixed" ||
      style.position === "absolute"
        ? 1
        : 0;
    return hasForm * 1000000
      + fixed * 100000
      + rect.width * rect.height;
  };

  const findModalRoots = () => {
    const found = new Set();
    for (const selector of modalSelectors) {
      let nodes = [];
      try {
        nodes = Array.from(document.querySelectorAll(selector));
      } catch (error) {
        continue;
      }
      for (const node of nodes) {
        if (!isVisible(node)) {
          continue;
        }
        const rect = node.getBoundingClientRect();
        if (rect.width < 120 || rect.height < 60) {
          continue;
        }
        found.add(node);
      }
    }
    const unique = Array.from(found).sort(
      (a, b) => modalScore(b) - modalScore(a)
    );
    const roots = [];
    for (const node of unique) {
      if (roots.some((root) => root.contains(node))) {
        continue;
      }
      roots.push(node);
    }
    return roots;
  };

  const modalRoots = findModalRoots();
  const modalRoot = modalRoots.length ? modalRoots[0] : null;
  const modalTitle = modalRoot
    ? normalize(
        (
          modalRoot.querySelector(
            'h1, h2, h3, [role="heading"], .title'
          ) || {}
        ).innerText ||
          modalRoot.getAttribute("aria-label") ||
          "dialog"
      ).slice(0, maxTextLength)
    : "";

  const modalInteractive = [];
  const modalText = [];
  const pageInteractive = [];
  const pageText = [];
  const seen = new Set();

  const describe = (element, tag, isModal) => {
    const type = (
      element.getAttribute("type") || ""
    ).toLowerCase();
    const name = accessibleName(element);
    const rect = element.getBoundingClientRect();
    return {
      role: inferRole(element, tag, type),
      name: name.slice(0, maxTextLength),
      tag,
      type,
      label: ["input", "select", "textarea"].includes(tag)
        ? labelFor(element).slice(0, maxTextLength)
        : "",
      placeholder: normalize(
        element.getAttribute("placeholder")
      ).slice(0, maxTextLength),
      text: normalize(
        element.innerText || element.textContent
      ).slice(0, maxTextLength),
      test_id: element.getAttribute("data-testid") || "",
      href: tag === "a"
        ? element.getAttribute("href") || ""
        : "",
      value: ["input", "select", "textarea"].includes(tag)
        ? normalize(element.value)
        : "",
      checked: Boolean(element.checked),
      is_enabled: !element.disabled,
      is_visible: true,
      is_draggable: element.getAttribute("draggable") === "true",
      allows_coordinate_fallback: tag === "canvas",
      container: isModal ? `dialog: ${modalTitle}` : "",
      css_path: buildPath(element),
      bbox: {
        x: rect.x,
        y: rect.y,
        width: rect.width,
        height: rect.height,
      },
    };
  };

  const collect = (root, isModal, interactiveArr, textArr) => {
    for (const element of root.querySelectorAll("*")) {
      const tag = element.tagName.toLowerCase();
      if (
        [
          "script",
          "style",
          "meta",
          "link",
          "head",
          "title",
          "noscript",
          "template",
        ].includes(tag)
      ) {
        continue;
      }
      if (element.shadowRoot) {
        collect(
          element.shadowRoot,
          isModal,
          interactiveArr,
          textArr
        );
      }
      if (
        !isModal &&
        modalRoots.some((rootNode) =>
          rootNode.contains(element)
        )
      ) {
        continue;
      }
      if (!isVisible(element)) {
        continue;
      }
      const name = accessibleName(element);
      const isAriaHidden =
        (
          element.getAttribute("aria-hidden") || ""
        ).toLowerCase() === "true";
      if (isAriaHidden && !name) {
        continue;
      }
      const type = (
        element.getAttribute("type") || ""
      ).toLowerCase();
      const interactive = isInteractive(element, tag);
      const textElement = isTextElement(tag) && Boolean(name);
      if (!interactive && !textElement) {
        continue;
      }
      if (seen.has(element)) {
        continue;
      }
      seen.add(element);
      const descriptor = describe(element, tag, isModal);
      if (interactive && interactiveArr.length < maxInteractive) {
        interactiveArr.push(descriptor);
      } else if (
        textElement &&
        textArr.length < maxText
      ) {
        textArr.push(descriptor);
      }
    }
  };

  if (modalRoot) {
    collect(modalRoot, true, modalInteractive, modalText);
  }
  collect(document, false, pageInteractive, pageText);

  const remainingInteractive = Math.max(
    0,
    maxInteractive - modalInteractive.length
  );
  const remainingText = Math.max(
    0,
    maxText - modalText.length
  );

  return [
    ...modalInteractive.slice(0, maxInteractive),
    ...modalText.slice(0, maxText),
    ...pageInteractive.slice(0, remainingInteractive),
    ...pageText.slice(0, remainingText),
  ];
}
