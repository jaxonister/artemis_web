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
    if (tag === "label" && isControlLabel(element)) {
      const native = nativeLabelControl(element);
      if (!(native && isVisible(native))) {
        return true;
      }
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
    if (tag === "label") {
      const kind = labelControlKind(element);
      if (kind) {
        return kind;
      }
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

  const isFormTag = (tag) =>
    ["input", "select", "textarea"].includes(tag);

  const controlKind = (element) => {
    if (!element) return "";
    const tag = element.tagName.toLowerCase();
    const type = (element.getAttribute("type") || "").toLowerCase();
    const role = (element.getAttribute("role") || "").toLowerCase();
    if (tag === "input" && type === "checkbox") return "checkbox";
    if (tag === "input" && type === "radio") return "radio";
    if (role === "checkbox") return "checkbox";
    if (role === "radio") return "radio";
    if (role === "switch") return "switch";
    return "";
  };

  const nativeLabelControl = (label) => {
    try {
      if (
        label.control &&
        label.control.tagName.toLowerCase() === "input"
      ) {
        const type = (
          label.control.getAttribute("type") || ""
        ).toLowerCase();
        if (type === "checkbox" || type === "radio") {
          return label.control;
        }
      }
    } catch (error) {
      // ignore
    }
    return label.querySelector(
      'input[type="checkbox"], input[type="radio"]'
    );
  };

  const labelControlKind = (label) => {
    if (!label || label.tagName.toLowerCase() !== "label") {
      return "";
    }
    const native = nativeLabelControl(label);
    if (native) {
      const type = (
        native.getAttribute("type") || ""
      ).toLowerCase();
      if (type === "checkbox" || type === "radio") return type;
    }
    const roleControl = label.querySelector(
      '[role="checkbox"], [role="radio"], [role="switch"]'
    );
    if (roleControl) return controlKind(roleControl);
    return "";
  };

  const isControlLabel = (element) =>
    Boolean(
      element &&
        element.tagName.toLowerCase() === "label" &&
        labelControlKind(element)
    );

  const controlChecked = (element) => {
    if (!element) return false;
    if (element.tagName.toLowerCase() === "label") {
      const native = nativeLabelControl(element);
      if (native) return Boolean(native.checked);
      const roleControl = element.querySelector(
        '[role="checkbox"], [role="radio"], [role="switch"]'
      );
      if (roleControl) {
        const aria = roleControl.getAttribute("aria-checked");
        if (aria === "true") return true;
        const cls = String(roleControl.className || "").toLowerCase();
        if (
          /(^|[\s_-])(checked|selected|active|is-agree)([\s_-]|$)/.test(
            cls
          )
        ) {
          return true;
        }
      }
      return false;
    }
    const aria = element.getAttribute("aria-checked");
    if (aria === "true") return true;
    const cls = String(element.className || "").toLowerCase();
    return /(^|[\s_-])(checked|selected|active|is-agree)([\s_-]|$)/.test(
      cls
    );
  };

  const SELECT2_DECORATIVE_SELECTOR =
    ".select2-selection__rendered, .select2-selection__arrow," +
    " .select2-selection__choice, .select2-selection__placeholder," +
    " .select2-selection__clear";

  const isDecorativeComboboxChild = (element) => {
    try {
      if (element.matches(SELECT2_DECORATIVE_SELECTOR)) return true;
    } catch (error) {
      // ignore
    }
    const tag = element.tagName.toLowerCase();
    if (isFormTag(tag)) return false;
    if (
      element.classList &&
      element.classList.contains("select2-search__field")
    ) {
      return false;
    }
    try {
      if (element.closest(".select2-results")) return false;
    } catch (error) {
      // ignore
    }
    let ancestor = null;
    try {
      ancestor = element.closest(
        '[role="combobox"], .select2-selection'
      );
    } catch (error) {
      ancestor = null;
    }
    if (!ancestor || ancestor === element) return false;
    const role = (element.getAttribute("role") || "").toLowerCase();
    return role === "textbox" || role === "combobox";
  };

  const labelFor = (element) => {
    if (element.id) {
      try {
        const label = document.querySelector(
          `label[for="${CSS.escape(element.id)}"]`
        );
        if (label) {
          return normalize(label.textContent);
        }
      } catch (error) {
        // ignore invalid selector
      }
    }
    const parentLabel = element.closest("label");
    if (parentLabel) {
      return normalize(parentLabel.textContent);
    }
    return "";
  };

  const associatedSelectLabel = (element) => {
    try {
      const container =
        element.closest(".select2-container")
        || element.closest(".select2-selection, .select2");
      if (!container) return "";
      const siblings = [
        container.previousElementSibling,
        container.nextElementSibling,
      ];
      for (const sibling of siblings) {
        if (
          sibling &&
          sibling.tagName &&
          sibling.tagName.toLowerCase() === "select"
        ) {
          const label =
            labelFor(sibling) ||
            normalize(sibling.getAttribute("aria-label")) ||
            normalize(sibling.getAttribute("title"));
          if (label) return label;
        }
      }
      const containerId = container.id || "";
      const match = containerId.match(/^select2-(.+)-container$/);
      if (match) {
        const select = document.getElementById(match[1]);
        if (select) {
          const label =
            labelFor(select) ||
            normalize(select.getAttribute("aria-label")) ||
            normalize(select.getAttribute("title"));
          if (label) return label;
        }
      }
    } catch (error) {
      // ignore
    }
    return "";
  };

  const selectedControlText = (element) => {
    try {
      const container =
        element.closest(".select2-container, .select2-selection") ||
        element;
      const rendered = container.querySelector
        ? container.querySelector(".select2-selection__rendered")
        : null;
      if (rendered) {
        const renderedText =
          normalize(rendered.getAttribute("title")) ||
          normalize(rendered.innerText || rendered.textContent);
        if (renderedText) return renderedText;
      }
    } catch (error) {
      // ignore
    }
    return (
      normalize(element.getAttribute("aria-valuetext")) ||
      normalize(element.getAttribute("title")) ||
      normalize(element.innerText || element.textContent)
    );
  };

  const isComboboxLike = (element, role) => {
    if (role === "combobox") return true;
    const marker = `${element.className || ""} ${element.id || ""}`
      .toLowerCase();
    return (
      marker.includes("select2-selection") ||
      marker.includes("select2-container")
    );
  };

  const accessibleName = (element) => {
    const ariaLabel = normalize(element.getAttribute("aria-label"));
    if (ariaLabel) {
      return ariaLabel;
    }
    const tag = element.tagName.toLowerCase();
    const role = (element.getAttribute("role") || "").toLowerCase();
    if (isComboboxLike(element, role)) {
      const selectLabel = associatedSelectLabel(element);
      if (selectLabel) {
        return selectLabel;
      }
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
    if (isFormTag(tag)) {
      const label = labelFor(element);
      if (label) {
        return label;
      }
      const placeholder = normalize(
        element.getAttribute("placeholder")
      );
      if (placeholder) {
        return placeholder;
      }
      const title = normalize(element.getAttribute("title"));
      if (title) {
        return title;
      }
      const nameAttr = normalize(element.getAttribute("name"));
      if (nameAttr) {
        return nameAttr;
      }
      const idAttr = normalize(element.getAttribute("id"));
      if (idAttr) {
        return idAttr;
      }
      return "";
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

  // 通用弹层识别：仅使用标准语义与通用几何兜底，不匹配具体 class 名关键字。
  const MODAL_SEMANTIC_SELECTOR =
    'dialog[open], [role="dialog"], [role="alertdialog"],' +
    ' [aria-modal="true"]';
  const MODAL_INTERACTIVE_SELECTOR = [
    "input",
    "textarea",
    "select",
    "form",
    "button",
    "a[href]",
    '[role="button"]',
    '[role="link"]',
    '[role="checkbox"]',
    '[role="radio"]',
    '[role="tab"]',
    '[role="combobox"]',
    '[role="textbox"]',
    '[role="switch"]',
    '[contenteditable="true"]',
  ].join(",");
  const MODAL_FORM_SELECTOR = [
    "input",
    "textarea",
    "select",
    '[contenteditable="true"]',
    '[contenteditable=""]',
    '[role="textbox"]',
    '[role="searchbox"]',
    '[role="combobox"]',
    '[role="spinbutton"]',
  ].join(",");
  const MODAL_STRUCTURE_SELECTOR = [
    "header",
    "nav",
    "footer",
    '[role="banner"]',
    '[role="navigation"]',
    '[role="contentinfo"]',
  ].join(",");

  const modalHasInteractive = (node) => {
    try {
      return Boolean(node.querySelector(MODAL_INTERACTIVE_SELECTOR));
    } catch (error) {
      return false;
    }
  };

  const modalInPageStructure = (node) => {
    try {
      return Boolean(
        node &&
          node.closest &&
          node.closest(MODAL_STRUCTURE_SELECTOR)
      );
    } catch (error) {
      return false;
    }
  };

  const modalHasFormControl = (node) => {
    try {
      return Boolean(
        node.querySelector(MODAL_FORM_SELECTOR) ||
          (node.matches && node.matches(MODAL_FORM_SELECTOR))
      );
    } catch (error) {
      return false;
    }
  };

  const modalCoversCenter = (node) => {
    const rect = node.getBoundingClientRect();
    const viewportWidth =
      window.innerWidth ||
      (document.documentElement &&
        document.documentElement.clientWidth) ||
      0;
    const viewportHeight =
      window.innerHeight ||
      (document.documentElement &&
        document.documentElement.clientHeight) ||
      0;
    if (!viewportWidth || !viewportHeight) {
      return false;
    }
    const centerX = viewportWidth / 2;
    const centerY = viewportHeight / 2;
    return (
      rect.left <= centerX &&
      rect.right >= centerX &&
      rect.top <= centerY &&
      rect.bottom >= centerY
    );
  };

  const modalIsEdgeBar = (node) => {
    const rect = node.getBoundingClientRect();
    const viewportWidth =
      window.innerWidth ||
      (document.documentElement &&
        document.documentElement.clientWidth) ||
      0;
    const viewportHeight =
      window.innerHeight ||
      (document.documentElement &&
        document.documentElement.clientHeight) ||
      0;
    if (!viewportWidth || !viewportHeight) {
      return false;
    }
    const isNarrowBar = rect.height <= viewportHeight * 0.25;
    const isWideBar = rect.width >= viewportWidth * 0.5;
    if (!isNarrowBar || !isWideBar) {
      return false;
    }
    const touchesTop =
      rect.top <= viewportHeight * 0.1 &&
      rect.bottom <= viewportHeight * 0.5;
    const touchesBottom =
      rect.bottom >= viewportHeight * 0.9 &&
      rect.top >= viewportHeight * 0.5;
    return touchesTop || touchesBottom;
  };

  const modalIsFullPage = (node) => {
    const rect = node.getBoundingClientRect();
    const viewportWidth =
      window.innerWidth ||
      (document.documentElement &&
        document.documentElement.clientWidth) ||
      0;
    const viewportHeight =
      window.innerHeight ||
      (document.documentElement &&
        document.documentElement.clientHeight) ||
      0;
    if (!viewportWidth || !viewportHeight) {
      return false;
    }
    return (
      rect.width >= viewportWidth * 0.95 &&
      rect.height >= viewportHeight * 0.95
    );
  };

  const modalMatchesGeometry = (node) => {
    if (modalInPageStructure(node)) {
      return false;
    }
    if (modalIsEdgeBar(node)) {
      return false;
    }
    if (modalCoversCenter(node)) {
      return true;
    }
    return modalHasFormControl(node) && !modalIsFullPage(node);
  };

  const modalEffectiveZIndex = (node) => {
    let zIndex = 0;
    let current = node;
    while (current && current.nodeType === 1) {
      let style = null;
      try {
        style = window.getComputedStyle(current);
      } catch (error) {
        style = null;
      }
      if (
        style &&
        style.position !== "static"
      ) {
        const value = parseInt(style.zIndex, 10);
        if (!Number.isNaN(value)) {
          zIndex = Math.max(zIndex, value);
        }
      }
      current = current.parentElement;
    }
    return zIndex;
  };

  const modalCompareOrder = (left, right) => {
    if (left === right) {
      return 0;
    }
    const zLeft = modalEffectiveZIndex(left);
    const zRight = modalEffectiveZIndex(right);
    if (zLeft !== zRight) {
      return zRight - zLeft;
    }
    const position = left.compareDocumentPosition(right);
    if (position & Node.DOCUMENT_POSITION_FOLLOWING) {
      return 1;
    }
    if (position & Node.DOCUMENT_POSITION_PRECEDING) {
      return -1;
    }
    return 0;
  };

  const findModalRoot = () => {
    let semantic = [];
    try {
      semantic = Array.from(
        document.querySelectorAll(MODAL_SEMANTIC_SELECTOR)
      );
    } catch (error) {
      semantic = [];
    }
    semantic = semantic.filter((node) => {
      if (!isVisible(node)) {
        return false;
      }
      const rect = node.getBoundingClientRect();
      return rect.width >= 40 && rect.height >= 20;
    });
    if (semantic.length) {
      semantic.sort(modalCompareOrder);
      return semantic[0];
    }

    const candidates = new Map();
    let allNodes = [];
    try {
      allNodes = Array.from(document.querySelectorAll("*"));
    } catch (error) {
      allNodes = [];
    }
    for (const node of allNodes) {
      const tag = node.tagName.toLowerCase();
      if (tag === "html" || tag === "body") {
        continue;
      }
      if (!isVisible(node)) {
        continue;
      }
      let style = null;
      try {
        style = window.getComputedStyle(node);
      } catch (error) {
        continue;
      }
      if (
        style.position !== "fixed" &&
        style.position !== "absolute"
      ) {
        continue;
      }
      if (!modalHasInteractive(node)) {
        continue;
      }
      if (!modalMatchesGeometry(node)) {
        continue;
      }
      const rect = node.getBoundingClientRect();
      const viewportWidth =
        window.innerWidth ||
        (document.documentElement &&
          document.documentElement.clientWidth) ||
        0;
      const viewportHeight =
        window.innerHeight ||
        (document.documentElement &&
          document.documentElement.clientHeight) ||
        0;
      if (
        rect.bottom <= 0 ||
        rect.right <= 0 ||
        rect.top >= viewportHeight ||
        rect.left >= viewportWidth
      ) {
        continue;
      }
      if (modalIsFullPage(node)) {
        // 整页定位层通常是遮罩；选择其内部可见的内容面板作为弹层根。
        try {
          if (node.querySelector('main, [role="main"]')) {
            continue;
          }
        } catch (error) {
          // ignore
        }
        let bestPanel = null;
        let bestDepth = Infinity;
        let bestArea = 0;
        for (const child of node.querySelectorAll("*")) {
          if (!isVisible(child)) {
            continue;
          }
          if (child.matches && child.matches('main, [role="main"]')) {
            continue;
          }
          if (modalInPageStructure(child)) {
            continue;
          }
          if (modalIsFullPage(child)) {
            continue;
          }
          if (!modalHasInteractive(child)) {
            continue;
          }
          let depth = 0;
          let current = child;
          while (current && current !== node) {
            depth += 1;
            current = current.parentElement;
          }
          const childRect = child.getBoundingClientRect();
          const area = childRect.width * childRect.height;
          if (
            depth < bestDepth ||
            (depth === bestDepth && area > bestArea)
          ) {
            bestDepth = depth;
            bestArea = area;
            bestPanel = child;
          }
        }
        if (bestPanel) {
          candidates.set(bestPanel, true);
        }
        continue;
      }
      candidates.set(node, true);
    }
    if (!candidates.size) {
      return null;
    }
    const sorted = Array.from(candidates.keys()).sort(
      modalCompareOrder
    );
    return sorted[0];
  };

  // 可滚动容器识别：仅 overflow 为 auto/scroll/overlay 且内容确实溢出。
  const SCROLL_OVERFLOW_VALUES = new Set([
    "auto",
    "scroll",
    "overlay",
  ]);
  const isScrollableContainer = (node) => {
    if (
      !node ||
      node.nodeType !== 1 ||
      node === document.body ||
      node === document.documentElement
    ) {
      return false;
    }
    if (!isVisible(node)) {
      return false;
    }
    let style = null;
    try {
      style = window.getComputedStyle(node);
    } catch (error) {
      return false;
    }
    const overflowX =
      style.overflowX || style.overflow || "";
    const overflowY =
      style.overflowY || style.overflow || "";
    const canY =
      SCROLL_OVERFLOW_VALUES.has(overflowY) &&
      node.scrollHeight > node.clientHeight + 1;
    const canX =
      SCROLL_OVERFLOW_VALUES.has(overflowX) &&
      node.scrollWidth > node.clientWidth + 1;
    return canY || canX;
  };

  const scrollableElements = new Set();
  const collectScrollableElements = (root) => {
    let nodes = [];
    try {
      nodes = Array.from(root.querySelectorAll("*"));
    } catch (error) {
      nodes = [];
    }
    for (const node of nodes) {
      if (node.shadowRoot) {
        collectScrollableElements(node.shadowRoot);
      }
      if (isScrollableContainer(node)) {
        scrollableElements.add(node);
      }
    }
  };
  collectScrollableElements(document);
  // 嵌套时只标记最内层关键容器，避免多层滚动区刷屏。
  for (const node of Array.from(scrollableElements)) {
    let hasScrollableDescendant = false;
    for (const other of scrollableElements) {
      if (other === node) {
        continue;
      }
      if (node.contains(other)) {
        hasScrollableDescendant = true;
        break;
      }
    }
    if (hasScrollableDescendant) {
      scrollableElements.delete(node);
    }
  }

  const scrollInfoFor = (node, isScrollable) => {
    if (!isScrollable) {
      return "";
    }
    const parts = [];
    if (node.scrollHeight > node.clientHeight + 1) {
      const maxTop = Math.max(
        0,
        node.scrollHeight - node.clientHeight
      );
      parts.push(
        `y=${Math.round(node.scrollTop)}/${Math.round(maxTop)}`
      );
    }
    if (node.scrollWidth > node.clientWidth + 1) {
      const maxLeft = Math.max(
        0,
        node.scrollWidth - node.clientWidth
      );
      parts.push(
        `x=${Math.round(node.scrollLeft)}/${Math.round(maxLeft)}`
      );
    }
    return parts.join(",");
  };

  const modalRoot = findModalRoot();
  const modalRoots = modalRoot ? [modalRoot] : [];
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
    const role = inferRole(element, tag, type);
    const rect = element.getBoundingClientRect();
    const isForm = isFormTag(tag);
    let value = isForm ? normalize(element.value) : "";
    if (!isForm && isComboboxLike(element, role)) {
      value = selectedControlText(element);
    }
    const checked =
      isForm || !(isControlLabel(element) || controlKind(element))
        ? Boolean(element.checked)
        : controlChecked(element);
    const isScrollable = scrollableElements.has(element);
    return {
      role,
      name: name.slice(0, maxTextLength),
      tag,
      type,
      label: isForm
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
      value: value.slice(0, maxTextLength),
      checked,
      is_enabled: !element.disabled,
      is_visible: true,
      is_draggable: element.getAttribute("draggable") === "true",
      is_scrollable: isScrollable,
      scroll_info: scrollInfoFor(element, isScrollable),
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
    if (
      root &&
      root.nodeType === 1 &&
      scrollableElements.has(root)
    ) {
      if (!isModal && modalRoot && root.contains(modalRoot)) {
        // 弹层根节点由弹层遍历处理。
      } else if (!seen.has(root) && isVisible(root)) {
        seen.add(root);
        if (interactiveArr.length < maxInteractive) {
          interactiveArr.push(
            describe(root, root.tagName.toLowerCase(), isModal)
          );
        }
      }
    }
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
      if (isDecorativeComboboxChild(element)) {
        continue;
      }
      const containingLabel = element.closest
        ? element.closest("label")
        : null;
      if (
        containingLabel &&
        containingLabel !== element &&
        isControlLabel(containingLabel)
      ) {
        const nativeControl = nativeLabelControl(containingLabel);
        const keepNative =
          nativeControl &&
          nativeControl === element &&
          isVisible(nativeControl);
        if (!keepNative) {
          continue;
        }
      }
      const name = accessibleName(element);
      const scrollable = scrollableElements.has(element);
      const isAriaHidden =
        (
          element.getAttribute("aria-hidden") || ""
        ).toLowerCase() === "true";
      if (isAriaHidden && !name && !scrollable) {
        continue;
      }
      const type = (
        element.getAttribute("type") || ""
      ).toLowerCase();
      const interactive = isInteractive(element, tag);
      const textElement = isTextElement(tag) && Boolean(name);
      if (!interactive && !textElement && !scrollable) {
        continue;
      }
      if (seen.has(element)) {
        continue;
      }
      seen.add(element);
      const descriptor = describe(element, tag, isModal);
      if (
        (interactive || scrollable) &&
        interactiveArr.length < maxInteractive
      ) {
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
