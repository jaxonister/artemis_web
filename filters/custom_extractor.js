// 自定义 JS 提取器
// 基于用户提供的 DOM 树构建逻辑适配：
// - 先自行遍历页面，只保留高亮交互元素
// - 过滤 header/footer/nav 与广告
// - 返回本项目固定契约：元素数组（xpath/name/container/bbox）
// - 关闭按钮命名：class 含 close → "关闭"
() => {
    const buildTree = (args = {}) => {
        const viewportExpansion =
            typeof args.viewportExpansion === "number"
                ? args.viewportExpansion
                : 0;
        const doHighlightElements = Boolean(args.doHighlightElements);
        const focusHighlightIndex = args.focusHighlightIndex ?? -1;

        let highlightIndex = 0;
        const DOM_HASH_MAP = {};
        const ID = {current: 0};
        const HIGHLIGHT_CONTAINER_ID = "playwright-highlight-container";
        const xpathCache = new WeakMap();
        const DOM_CACHE = {
            boundingRects: new WeakMap(),
            clientRects: new WeakMap(),
            computedStyles: new WeakMap(),
        };

        const getCachedBoundingRect = (element) => {
            if (!element) return null;
            if (DOM_CACHE.boundingRects.has(element)) {
                return DOM_CACHE.boundingRects.get(element);
            }
            const rect = element.getBoundingClientRect();
            if (rect) DOM_CACHE.boundingRects.set(element, rect);
            return rect;
        };

        const getCachedComputedStyle = (element) => {
            if (!element) return null;
            if (DOM_CACHE.computedStyles.has(element)) {
                return DOM_CACHE.computedStyles.get(element);
            }
            const style = window.getComputedStyle(element);
            if (style) DOM_CACHE.computedStyles.set(element, style);
            return style;
        };

        const getCachedClientRects = (element) => {
            if (!element) return null;
            if (DOM_CACHE.clientRects.has(element)) {
                return DOM_CACHE.clientRects.get(element);
            }
            const rects = element.getClientRects();
            if (rects) DOM_CACHE.clientRects.set(element, rects);
            return rects;
        };

        const highlightElement = (element, index) => index + 1;

        const getElementPosition = (currentElement) => {
            if (!currentElement.parentElement) return 0;
            const tagName = currentElement.nodeName.toLowerCase();
            const siblings = Array.from(
                currentElement.parentElement.children
            ).filter((sib) => sib.nodeName.toLowerCase() === tagName);
            if (siblings.length === 1) return 0;
            return siblings.indexOf(currentElement) + 1;
        };

        const getXPathTree = (element, stopAtBoundary = true) => {
            if (xpathCache.has(element)) return xpathCache.get(element);
            const segments = [];
            let currentElement = element;
            while (
                currentElement &&
                currentElement.nodeType === Node.ELEMENT_NODE
                ) {
                if (
                    stopAtBoundary &&
                    (currentElement.parentNode instanceof ShadowRoot ||
                        currentElement.parentNode instanceof HTMLIFrameElement)
                ) {
                    break;
                }
                const position = getElementPosition(currentElement);
                const tagName = currentElement.nodeName.toLowerCase();
                const xpathIndex = position > 0 ? `[${position}]` : "";
                segments.unshift(`${tagName}${xpathIndex}`);
                currentElement = currentElement.parentNode;
            }
            const result = segments.join("/");
            xpathCache.set(element, result);
            return result;
        };

        const isTextNodeVisible = (textNode) => {
            try {
                const range = document.createRange();
                range.selectNodeContents(textNode);
                const rects = range.getClientRects();
                if (!rects || rects.length === 0) return false;
                let inViewport = false;
                for (const rect of rects) {
                    if (rect.width > 0 && rect.height > 0) {
                        if (
                            !(
                                rect.bottom < -viewportExpansion ||
                                rect.top > window.innerHeight + viewportExpansion ||
                                rect.right < -viewportExpansion ||
                                rect.left > window.innerWidth + viewportExpansion
                            )
                        ) {
                            inViewport = true;
                            break;
                        }
                    }
                }
                if (!inViewport) return false;
                const parent = textNode.parentElement;
                if (!parent) return false;
                const style = getCachedComputedStyle(parent);
                return (
                    style.display !== "none" &&
                    style.visibility !== "hidden" &&
                    style.opacity !== "0"
                );
            } catch (error) {
                return false;
            }
        };

        const isElementAccepted = (element) => {
            if (!element || !element.tagName) return false;
            const alwaysAccept = new Set([
                "body", "div", "main", "article", "section",
                "nav", "header", "footer",
            ]);
            const tagName = element.tagName.toLowerCase();
            if (alwaysAccept.has(tagName)) return true;
            const deny = new Set([
                "svg", "script", "style", "link", "meta",
                "noscript", "template",
            ]);
            return !deny.has(tagName);
        };

        const isElementVisible = (element) => {
            const style = getCachedComputedStyle(element);
            return (
                element.offsetWidth > 0 &&
                element.offsetHeight > 0 &&
                style?.visibility !== "hidden" &&
                style?.display !== "none"
            );
        };

        const interactiveCursors = new Set([
            "pointer", "move", "text", "grab", "grabbing", "cell",
            "copy", "alias", "all-scroll", "col-resize", "context-menu",
            "crosshair", "e-resize", "ew-resize", "help", "n-resize",
            "ne-resize", "nesw-resize", "ns-resize", "nw-resize",
            "nwse-resize", "row-resize", "s-resize", "se-resize",
            "sw-resize", "vertical-text", "w-resize", "zoom-in",
            "zoom-out",
        ]);
        const nonInteractiveCursors = new Set([
            "not-allowed", "no-drop", "wait", "progress", "initial",
            "inherit",
        ]);

        const isInteractiveElement = (element) => {
            if (!element || element.nodeType !== Node.ELEMENT_NODE) {
                return false;
            }
            const tagName = element.tagName.toLowerCase();
            const style = getCachedComputedStyle(element);
            if (style?.cursor && interactiveCursors.has(style.cursor)) {
                return true;
            }
            const interactiveElements = new Set([
                "a", "button", "input", "select", "textarea", "details",
                "summary", "label", "option", "optgroup", "fieldset",
                "legend",
            ]);
            if (interactiveElements.has(tagName)) {
                if (style?.cursor && nonInteractiveCursors.has(style.cursor)) {
                    return false;
                }
                if (element.disabled || element.readOnly || element.inert) {
                    return false;
                }
                return true;
            }
            if (
                element.getAttribute("contenteditable") === "true" ||
                element.isContentEditable
            ) {
                return true;
            }
            if (
                element.classList &&
                (element.classList.contains("button") ||
                    element.classList.contains("dropdown-toggle") ||
                    element.getAttribute("data-index") ||
                    element.getAttribute("data-toggle") === "dropdown" ||
                    element.getAttribute("aria-haspopup") === "true")
            ) {
                return true;
            }
            const role = element.getAttribute("role");
            const interactiveRoles = new Set([
                "button", "menu", "menubar", "menuitem", "menuitemradio",
                "menuitemcheckbox", "radio", "checkbox", "tab", "switch",
                "slider", "spinbutton", "combobox", "searchbox", "textbox",
                "listbox", "option", "scrollbar",
            ]);
            if (role && interactiveRoles.has(role)) {
                return true;
            }
            const commonMouseAttrs = ["onclick", "onmousedown", "onmouseup", "ondblclick"];
            for (const attr of commonMouseAttrs) {
                if (element.hasAttribute(attr) || typeof element[attr] === "function") {
                    return true;
                }
            }
            return false;
        };

        const isTopElement = (element) => {
            if (viewportExpansion === -1) return true;
            const rects = getCachedClientRects(element);
            if (!rects || rects.length === 0) return false;
            let anyInViewport = false;
            for (const rect of rects) {
                if (
                    rect.width > 0 &&
                    rect.height > 0 &&
                    !(
                        rect.bottom < -viewportExpansion ||
                        rect.top > window.innerHeight + viewportExpansion ||
                        rect.right < -viewportExpansion ||
                        rect.left > window.innerWidth + viewportExpansion
                    )
                ) {
                    anyInViewport = true;
                    break;
                }
            }
            if (!anyInViewport) return false;
            const doc = element.ownerDocument;
            if (doc !== window.document) return true;
            const shadowRoot = element.getRootNode();
            if (shadowRoot instanceof ShadowRoot) {
                const rect = rects[Math.floor(rects.length / 2)];
                const centerX = rect.left + rect.width / 2;
                const centerY = rect.top + rect.height / 2;
                try {
                    const topEl = shadowRoot.elementFromPoint(centerX, centerY);
                    if (!topEl) return false;
                    let current = topEl;
                    while (current && current !== shadowRoot) {
                        if (current === element) return true;
                        current = current.parentElement;
                    }
                    return false;
                } catch (error) {
                    return true;
                }
            }
            const margin = 5;
            const rect = rects[Math.floor(rects.length / 2)];
            const points = [
                {x: rect.left + rect.width / 2, y: rect.top + rect.height / 2},
                {x: rect.left + margin, y: rect.top + margin},
                {x: rect.right - margin, y: rect.bottom - margin},
            ];
            return points.some(({x, y}) => {
                try {
                    const topEl = document.elementFromPoint(x, y);
                    if (!topEl) return false;
                    let current = topEl;
                    while (current && current !== document.documentElement) {
                        if (current === element) return true;
                        current = current.parentElement;
                    }
                    return false;
                } catch (error) {
                    return true;
                }
            });
        };

        const isInExpandedViewport = (element, expansion) => {
            if (expansion === -1) return true;
            const rects = element.getClientRects();
            if (!rects || rects.length === 0) return false;
            for (const rect of rects) {
                if (rect.width === 0 || rect.height === 0) continue;
                if (
                    !(
                        rect.bottom < -expansion ||
                        rect.top > window.innerHeight + expansion ||
                        rect.right < -expansion ||
                        rect.left > window.innerWidth + expansion
                    )
                ) {
                    return true;
                }
            }
            return false;
        };

        const isInteractiveCandidate = (element) => {
            if (!element || element.nodeType !== Node.ELEMENT_NODE) return false;
            const tagName = element.tagName.toLowerCase();
            const interactiveElements = new Set([
                "a", "button", "input", "select", "textarea",
                "details", "summary", "label",
            ]);
            if (interactiveElements.has(tagName)) return true;
            return (
                element.hasAttribute("onclick") ||
                element.hasAttribute("role") ||
                element.hasAttribute("tabindex") ||
                element.hasAttribute("aria-") ||
                element.hasAttribute("data-action") ||
                element.getAttribute("contenteditable") === "true"
            );
        };

        const DISTINCT_INTERACTIVE_TAGS = new Set([
            "a", "button", "input", "select", "textarea", "summary",
            "details", "label", "option",
        ]);
        const INTERACTIVE_ROLES = new Set([
            "button", "link", "menuitem", "menuitemradio",
            "menuitemcheckbox", "radio", "checkbox", "tab", "switch",
            "slider", "spinbutton", "combobox", "searchbox", "textbox",
            "listbox", "option", "scrollbar",
        ]);

        const isHeuristicallyInteractive = (element) => {
            if (!element || element.nodeType !== Node.ELEMENT_NODE) return false;
            if (!isElementVisible(element)) return false;
            const hasAttrs =
                element.hasAttribute("role") ||
                element.hasAttribute("tabindex") ||
                element.hasAttribute("onclick") ||
                typeof element.onclick === "function";
            const hasClass = /\b(btn|clickable|menu|item|entry|link)\b/i.test(
                element.className || ""
            );
            const inContainer = Boolean(
                element.closest('button,a,[role="button"],.menu,.dropdown,.list,.toolbar')
            );
            const hasVisibleChildren = [...element.children].some(isElementVisible);
            const isParentBody =
                element.parentElement &&
                element.parentElement.isSameNode(document.body);
            return (
                (isInteractiveElement(element) || hasAttrs || hasClass) &&
                hasVisibleChildren &&
                inContainer &&
                !isParentBody
            );
        };

        const isElementDistinctInteraction = (element) => {
            if (!element || element.nodeType !== Node.ELEMENT_NODE) return false;
            const tagName = element.tagName.toLowerCase();
            const role = element.getAttribute("role");
            if (tagName === "iframe") return true;
            if (DISTINCT_INTERACTIVE_TAGS.has(tagName)) return true;
            if (role && INTERACTIVE_ROLES.has(role)) return true;
            if (element.isContentEditable) return true;
            if (
                element.hasAttribute("data-testid") ||
                element.hasAttribute("data-cy") ||
                element.hasAttribute("data-test")
            ) {
                return true;
            }
            if (element.hasAttribute("onclick") || typeof element.onclick === "function") {
                return true;
            }
            const commonEventAttrs = [
                "onmousedown", "onmouseup", "onkeydown", "onkeyup",
                "onsubmit", "onchange", "oninput", "onfocus", "onblur",
            ];
            if (commonEventAttrs.some((attr) => element.hasAttribute(attr))) {
                return true;
            }
            return isHeuristicallyInteractive(element);
        };

        const handleHighlighting = (nodeData, node, parentIframe, isParentHighlighted) => {
            if (!nodeData.isInteractive) return false;
            let shouldHighlight = false;
            if (!isParentHighlighted) {
                shouldHighlight = true;
            } else if (isElementDistinctInteraction(node)) {
                shouldHighlight = true;
            }
            if (!shouldHighlight) return false;
            nodeData.isInViewport = isInExpandedViewport(node, viewportExpansion);
            if (nodeData.isInViewport || viewportExpansion === -1) {
                nodeData.highlightIndex = highlightIndex++;
                if (doHighlightElements) {
                    if (focusHighlightIndex < 0 || focusHighlightIndex === nodeData.highlightIndex) {
                        highlightElement(node, nodeData.highlightIndex, parentIframe);
                    }
                }
                return true;
            }
            return false;
        };

        const buildDomTree = (node, parentIframe = null, isParentHighlighted = false) => {
            if (
                !node ||
                node.id === HIGHLIGHT_CONTAINER_ID ||
                (node.nodeType !== Node.ELEMENT_NODE && node.nodeType !== Node.TEXT_NODE)
            ) {
                return null;
            }
            if (node === document.body) {
                const nodeData = {
                    tagName: "body",
                    attributes: {},
                    xpath: "/body",
                    children: [],
                };
                for (const child of node.childNodes) {
                    const domElement = buildDomTree(child, parentIframe, false);
                    if (domElement) nodeData.children.push(domElement);
                }
                const id = `${ID.current++}`;
                DOM_HASH_MAP[id] = nodeData;
                return id;
            }
            if (node.nodeType === Node.TEXT_NODE) {
                const textContent = node.textContent?.trim();
                if (!textContent) return null;
                const parentElement = node.parentElement;
                if (!parentElement || parentElement.tagName.toLowerCase() === "script") {
                    return null;
                }
                const id = `${ID.current++}`;
                DOM_HASH_MAP[id] = {
                    type: "TEXT_NODE",
                    text: textContent,
                    isVisible: isTextNodeVisible(node),
                };
                return id;
            }
            if (node.nodeType === Node.ELEMENT_NODE && !isElementAccepted(node)) {
                return null;
            }
            if (viewportExpansion !== -1 && !node.shadowRoot) {
                const rect = getCachedBoundingRect(node);
                const style = getCachedComputedStyle(node);
                const isFixedOrSticky =
                    style && (style.position === "fixed" || style.position === "sticky");
                const hasSize = node.offsetWidth > 0 || node.offsetHeight > 0;
                if (
                    !rect ||
                    (!isFixedOrSticky &&
                        !hasSize &&
                        (rect.bottom < -viewportExpansion ||
                            rect.top > window.innerHeight + viewportExpansion ||
                            rect.right < -viewportExpansion ||
                            rect.left > window.innerWidth + viewportExpansion))
                ) {
                    return null;
                }
            }
            const nodeData = {
                tagName: node.tagName.toLowerCase(),
                attributes: {},
                xpath: getXPathTree(node, true),
                children: [],
            };
            const tagName = node.tagName.toLowerCase();
            if (isInteractiveCandidate(node) || tagName === "iframe" || tagName === "body") {
                const names = node.getAttributeNames?.() || [];
                for (const name of names) {
                    nodeData.attributes[name] = node.getAttribute(name);
                }
            }
            let nodeWasHighlighted = false;
            if (node.nodeType === Node.ELEMENT_NODE) {
                nodeData.isVisible = isElementVisible(node);
                if (nodeData.isVisible) {
                    nodeData.isTopElement = isTopElement(node);
                    const role = node.getAttribute("role");
                    const isMenuContainer =
                        role === "menu" || role === "menubar" || role === "listbox";
                    if (nodeData.isTopElement || isMenuContainer) {
                        nodeData.isInteractive = isInteractiveElement(node);
                        nodeWasHighlighted = handleHighlighting(
                            nodeData, node, parentIframe, isParentHighlighted
                        );
                    }
                }
            }
            if (node.tagName) {
                if (tagName === "iframe") {
                    // iframe 内部由驱动按 page.frames 分别执行本脚本提取，
                    // 主页面不再递归 contentDocument，避免重复与跨域定位失败。
                } else if (
                    node.isContentEditable ||
                    node.getAttribute("contenteditable") === "true"
                ) {
                    for (const child of node.childNodes) {
                        const domElement = buildDomTree(child, parentIframe, nodeWasHighlighted);
                        if (domElement) nodeData.children.push(domElement);
                    }
                } else {
                    if (node.shadowRoot) {
                        nodeData.shadowRoot = true;
                        for (const child of node.shadowRoot.childNodes) {
                            const domElement = buildDomTree(child, parentIframe, nodeWasHighlighted);
                            if (domElement) nodeData.children.push(domElement);
                        }
                    }
                    for (const child of node.childNodes) {
                        const passHighlightStatusToChild = nodeWasHighlighted || isParentHighlighted;
                        const domElement = buildDomTree(child, parentIframe, passHighlightStatusToChild);
                        if (domElement) nodeData.children.push(domElement);
                    }
                }
            }
            if (tagName === "a" && nodeData.children.length === 0 && !nodeData.attributes.href) {
                const rect = getCachedBoundingRect(node);
                const hasSize = (rect && rect.width > 0 && rect.height > 0) ||
                    (node.offsetWidth > 0 || node.offsetHeight > 0);
                if (!hasSize) return null;
            }
            const id = `${ID.current++}`;
            DOM_HASH_MAP[id] = nodeData;
            return id;
        };

        const rootId = buildDomTree(document.body);
        DOM_CACHE.boundingRects = new WeakMap();
        DOM_CACHE.clientRects = new WeakMap();
        DOM_CACHE.computedStyles = new WeakMap();
        return {
            rootId,
            map: DOM_HASH_MAP,
            highlightIndex,
        };
    };

    const {map} = buildTree({
        doHighlightElements: false,
        focusHighlightIndex: -1,
        viewportExpansion: 0,
        debugMode: false,
    });

    const normalizeXpath = (value) => {
        const text = String(value || "").trim();
        if (!text) return "";
        return text.startsWith("/") ? text : "/" + text;
    };

    // 自绘的表单控件（复选框/单选框/开关）通常没有 text、aria-label，
    // 只靠类名和点击事件工作，需要单独识别，否则模型只能去点旁边的文字。
    const CONTROL_CLASS_PATTERN =
        /(checkbox|check-box|icon-select|icon-radio|radio|switch)/i;

    const controlKind = (element) => {
        const marker = `${element.className || ""} ${element.id || ""}`;
        const role = (element.getAttribute("role") || "").toLowerCase();
        const type = (element.getAttribute("type") || "").toLowerCase();
        if (type === "checkbox" || role === "checkbox") return "checkbox";
        if (type === "radio" || role === "radio") return "radio";
        if (role === "switch") return "switch";
        if (!CONTROL_CLASS_PATTERN.test(marker)) return "";
        if (/checkbox|check-box|icon-select/i.test(marker)) return "checkbox";
        if (/radio/i.test(marker)) return "radio";
        return "switch";
    };

    const CONTROL_NAMES = {
        checkbox: "复选框",
        radio: "单选框",
        switch: "开关",
    };

    const findLabelControl = (label) => {
        try {
            if (label.control && label.control.tagName) {
                const controlTag =
                    label.control.tagName.toLowerCase();
                const controlType = (
                    label.control.getAttribute("type") || ""
                ).toLowerCase();
                if (
                    controlTag === "input"
                    && (controlType === "checkbox"
                        || controlType === "radio")
                ) {
                    return label.control;
                }
            }
        } catch (error) {
            // ignore
        }
        return label.querySelector(
            'input[type="checkbox"], input[type="radio"],'
            + ' [role="checkbox"], [role="radio"], [role="switch"]'
        );
    };

    const labelControlRole = (label) => {
        const control = findLabelControl(label);
        if (!control) return "";
        const tag = control.tagName.toLowerCase();
        const type = (
            control.getAttribute("type") || ""
        ).toLowerCase();
        if (tag === "input" && type === "checkbox") return "checkbox";
        if (tag === "input" && type === "radio") return "radio";
        const role = (
            control.getAttribute("role") || ""
        ).toLowerCase();
        if (["checkbox", "radio", "switch"].includes(role)) {
            return role;
        }
        return controlKind(control);
    };

    const findControlLabel = (element) => {
        try {
            const parentLabel = element.closest
                ? element.closest("label")
                : null;
            if (parentLabel && labelControlRole(parentLabel)) {
                return parentLabel;
            }
        } catch (error) {
            // ignore
        }
        const id = element.getAttribute
            ? element.getAttribute("id")
            : "";
        if (id) {
            try {
                const label = document.querySelector(
                    `label[for="${CSS.escape(id)}"]`
                );
                if (label && labelControlRole(label)) return label;
            } catch (error) {
                // ignore
            }
        }
        return null;
    };

    const inferRole = (element) => {
        const role = (element.getAttribute("role") || "").toLowerCase();
        if (role) return role;
        const tag = element.tagName.toLowerCase();
        if (tag === "label") {
            const labelKind = labelControlRole(element);
            if (labelKind) return labelKind;
        }
        const kind = controlKind(element);
        if (kind && !element.querySelector(CONTROL_SELECTOR)) return kind;
        if (tag === "button") return "button";
        if (tag === "a") return "link";
        if (tag === "select") return "combobox";
        if (tag === "textarea") return "textbox";
        if (tag === "input") {
            const type = (element.getAttribute("type") || "text").toLowerCase();
            if (type === "checkbox") return "checkbox";
            if (type === "radio") return "radio";
            if (["submit", "button", "reset"].includes(type)) return "button";
            return "textbox";
        }
        return "";
    };

    const normalizeText = (value) =>
        String(value || "").replace(/\s+/g, " ").trim();

    const labelTextFor = (element) => {
        try {
            if (element.labels && element.labels.length) {
                const parts = Array.from(element.labels)
                    .map((label) =>
                        normalizeText(label.innerText || label.textContent)
                    )
                    .filter(Boolean);
                if (parts.length) return parts.join(" ");
            }
            if (element.id) {
                const label = document.querySelector(
                    `label[for="${CSS.escape(element.id)}"]`
                );
                if (label) {
                    const text = normalizeText(
                        label.innerText || label.textContent
                    );
                    if (text) return text;
                }
            }
            const parentLabel = element.closest
                ? element.closest("label")
                : null;
            if (parentLabel) {
                const text = normalizeText(
                    parentLabel.innerText || parentLabel.textContent
                );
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
                if (
                    sibling &&
                    sibling.tagName &&
                    sibling.tagName.toLowerCase() === "select"
                ) {
                    const label =
                        labelTextFor(sibling) ||
                        normalizeText(sibling.getAttribute("aria-label")) ||
                        normalizeText(sibling.getAttribute("title"));
                    if (label) return label;
                }
            }
            const containerId = container.id || "";
            const match = containerId.match(/^select2-(.+)-container$/);
            if (match) {
                const select = document.getElementById(match[1]);
                if (select) {
                    const label =
                        labelTextFor(select) ||
                        normalizeText(select.getAttribute("aria-label")) ||
                        normalizeText(select.getAttribute("title"));
                    if (label) return label;
                }
            }
        } catch (error) {
            return "";
        }
        return "";
    };

    const isDecorativeComboboxChild = (element) => {
        try {
            if (
                element.matches(
                    ".select2-selection__rendered, .select2-selection__arrow,"
                    + " .select2-selection__choice,"
                    + " .select2-selection__placeholder,"
                    + " .select2-selection__clear"
                )
            ) {
                return true;
            }
        } catch (error) {
            // ignore
        }
        const tag = element.tagName.toLowerCase();
        if (["input", "select", "textarea"].includes(tag)) return false;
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

    const inferName = (element) => {
        const aria = (element.getAttribute("aria-label") || "").trim();
        if (aria) return aria.slice(0, 60);
        const className = String(element.className || "").toLowerCase();
        if (className.includes("close") || className.includes("关闭")) {
            return "关闭";
        }
        const kind = controlKind(element);
        if (kind && !element.querySelector(CONTROL_SELECTOR)) {
            return CONTROL_NAMES[kind];
        }
        const tag = element.tagName.toLowerCase();
        const marker = `${element.className || ""} ${element.id || ""}`
            .toLowerCase();
        if (
            tag !== "label" &&
            (marker.includes("select2-selection") ||
                marker.includes("select2-container"))
        ) {
            const selectLabel = associatedSelectLabel(element);
            if (selectLabel) return selectLabel.slice(0, 60);
        }
        if (["input", "select", "textarea"].includes(tag)) {
            const label = labelTextFor(element);
            if (label) return label.slice(0, 60);
            const fallbackAttrs = ["placeholder", "title", "alt"];
            for (const attr of fallbackAttrs) {
                const value = (element.getAttribute(attr) || "").trim();
                if (value) return value.slice(0, 60);
            }
            const nameAttr = (element.getAttribute("name") || "").trim();
            if (nameAttr) return nameAttr.slice(0, 60);
            const idAttr = (element.getAttribute("id") || "").trim();
            if (idAttr) return idAttr.slice(0, 60);
            return "";
        }
        const text = (element.innerText || element.textContent || "")
            .replace(/\s+/g, " ")
            .trim();
        if (text) return text.slice(0, 60);
        if (tag === "label") {
            const labelKind = labelControlRole(element);
            if (labelKind) return CONTROL_NAMES[labelKind];
        }
        // 非表单元素没有文本时，退回 placeholder / title / alt / name / id。
        const fallbackAttrs = ["placeholder", "title", "alt"];
        for (const attr of fallbackAttrs) {
            const value = (element.getAttribute(attr) || "").trim();
            if (value) return value.slice(0, 60);
        }
        const nameAttr = (element.getAttribute("name") || "").trim();
        if (nameAttr) return nameAttr.slice(0, 60);
        const idAttr = (element.getAttribute("id") || "").trim();
        if (idAttr) return idAttr.slice(0, 60);
        return "";
    };

    const shortClassName = (element) =>
        String(element.className || "")
            .replace(/\s+/g, " ")
            .trim()
            .slice(0, 40);

    const findDialogContext = (element) => {
        const selectors = [
            ".yl-dialog__wrap", ".yl-dialog",
            ".el-dialog__wrapper", ".el-dialog",
            ".ant-modal", ".van-dialog",
            '[role="dialog"]', '[aria-modal="true"]',
            ".modal-outer-container", ".modal",
        ];
        for (const selector of selectors) {
            let dialog = null;
            try {
                dialog = element.closest(selector);
            } catch (error) {
                dialog = null;
            }
            if (!dialog) continue;
            const titleNode = dialog.querySelector(
                'h1, h2, h3, [role="heading"], .title'
            );
            const title = (
                (titleNode && titleNode.innerText) ||
                dialog.getAttribute("aria-label") ||
                "dialog"
            ).replace(/\s+/g, " ").trim();
            return "dialog: " + title.slice(0, 60);
        }
        return "";
    };

    const isNoise = (element) =>
        Boolean(
            element.closest(
                "footer, header nav, .ad, .advertisement, .recommend, .sponsor"
            )
        );

    // 自绘控件的补充 xpath 生成：从 html 起逐层带同级序号，保证唯一。
    const buildXpath = (element) => {
        const segments = [];
        let current = element;
        while (current && current.nodeType === 1) {
            const tag = current.tagName.toLowerCase();
            let index = 1;
            let sibling = current.previousElementSibling;
            while (sibling) {
                if (sibling.tagName === current.tagName) index += 1;
                sibling = sibling.previousElementSibling;
            }
            segments.unshift(`${tag}[${index}]`);
            current = current.parentElement;
        }
        return "/" + segments.join("/");
    };

    const isRenderable = (element) => {
        const rect = element.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) return false;
        const style = window.getComputedStyle(element);
        return style.display !== "none" && style.visibility !== "hidden";
    };

    const CONTROL_SELECTOR = [
        'input[type="checkbox"]',
        'input[type="radio"]',
        '[role="checkbox"]',
        '[role="radio"]',
        '[role="switch"]',
        '[class*="checkbox"]',
        '[class*="check-box"]',
        '[class*="icon-select"]',
        '[class*="icon-radio"]',
        '[class*="switch"]',
    ].join(",");

    const describe = (element, xpath) => {
        const rect = element.getBoundingClientRect();
        const name = inferName(element);
        return {
            xpath,
            tag: element.tagName.toLowerCase(),
            role: inferRole(element),
            name,
            class_name: name ? "" : shortClassName(element),
            bbox: {
                x: rect.x,
                y: rect.y,
                width: rect.width,
                height: rect.height,
            },
            container: findDialogContext(element),
        };
    };

    const nodes = Object.values(map)
        .filter(
            (node) =>
                node &&
                typeof node === "object" &&
                typeof node.highlightIndex === "number"
        )
        .sort((first, second) => first.highlightIndex - second.highlightIndex);

    const elements = [];
    const seenXpaths = new Set();
    for (const node of nodes) {
        const xpath = normalizeXpath(node.xpath);
        if (!xpath || seenXpaths.has(xpath)) continue;
        let element = null;
        try {
            element = document.evaluate(
                xpath,
                document,
                null,
                XPathResult.FIRST_ORDERED_NODE_TYPE,
                null
            ).singleNodeValue;
        } catch (error) {
            element = null;
        }
        if (!element || isNoise(element)) continue;
        if (isDecorativeComboboxChild(element)) continue;
        const controlLabel = findControlLabel(element);
        if (controlLabel && controlLabel !== element) continue;
        const rect = element.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) continue;
        seenXpaths.add(xpath);
        elements.push(describe(element, xpath));
    }

    // 主遍历会漏掉无文本的自绘复选框/单选框/开关，这里补充扫描，
    // 只取最内层控件，避免把外层容器也加进来。
    let controls = [];
    try {
        controls = Array.from(document.querySelectorAll(CONTROL_SELECTOR));
    } catch (error) {
        controls = [];
    }
    for (const element of controls) {
        if (!element.isConnected) continue;
        if (element.querySelector(CONTROL_SELECTOR)) continue;
        const controlLabel = findControlLabel(element);
        if (controlLabel && controlLabel !== element) continue;
        if (!isRenderable(element) || isNoise(element)) continue;
        const xpath = buildXpath(element);
        if (!xpath || seenXpaths.has(xpath)) continue;
        seenXpaths.add(xpath);
        elements.push(describe(element, xpath));
    }

    return elements;
}
