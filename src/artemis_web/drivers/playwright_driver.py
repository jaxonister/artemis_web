"""基于 Playwright 的浏览器驱动实现。"""

import asyncio
import base64
import json
import re
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from playwright.async_api import (
    Browser,
    BrowserContext,
    ElementHandle,
    Error as PlaywrightError,
    Frame,
    Locator,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from artemis_web.config.constants import (
    CUSTOM_JS_FILENAME,
    DEFAULT_ACTION_RETRY_DELAY_MS,
    DEFAULT_ACTION_TIMEOUT_MS,
    DEFAULT_BROWSER_ENGINE,
    DEFAULT_CHOICE_OPTION_LIST_LIMIT,
    DEFAULT_COVERED_SUGGESTION_THRESHOLD,
    DEFAULT_BROWSER_HEADLESS,
    DEFAULT_BROWSER_TIMEOUT_MS,
    DEFAULT_DOWNLOAD_TIMEOUT_MS,
    DEFAULT_DRAG_DURATION_MS,
    DEFAULT_DRAG_STEPS,
    DEFAULT_INPUT_ACTION_TIMEOUT_MS,
    DEFAULT_FAILURE_SNAPSHOT_MAX_HTML_CHARS,
    DEFAULT_FAILURE_SNAPSHOT_SCREENSHOT_TIMEOUT_MS,
    DEFAULT_FRAME_SRCDOC_SUMMARY_CHARS,
    DEFAULT_FRAMES_TEXT_TOTAL_LIMIT,
    DEFAULT_FRAME_TEXT_SUMMARY_LIMIT,
    DEFAULT_NEW_PAGE_LOAD_TIMEOUT_MS,
    DEFAULT_NEW_PAGE_SETTLE_MS,
    DEFAULT_PAGE_READY_TIMEOUT_MS,
    DEFAULT_RESPONSE_BUFFER_SIZE,
    DEFAULT_RESPONSE_POLL_INTERVAL_MS,
    DEFAULT_RESPONSE_SUMMARY_LIMIT,
    DEFAULT_SETTLE_INTERVAL_MS,
    DEFAULT_SETTLE_TIMEOUT_MS,
    DEFAULT_VIEWPORT_HEIGHT,
    DEFAULT_VIEWPORT_WIDTH,
    FAILURE_SNAPSHOT_NAME,
)
from artemis_web.config.settings import settings
from artemis_web.constants import ErrorType
from artemis_web.drivers.base import BaseWebDriver
from artemis_web.drivers.types import (
    ActionError,
    AlertDescriptor,
    BBox,
    ElementDescriptor,
    FrameDescriptor,
    PageSnapshot,
    ScrollResult,
)
from artemis_web.perception.alerts import AlertExtractor
from artemis_web.perception.blocking import BlockPageInfo, detect_block_page
from artemis_web.perception.custom_js import (
    CustomJsConfigError,
    CustomJsError,
    CustomJsExtractor,
)
from artemis_web.perception.extractor import (
    DomExtractor,
    is_interactive_element,
)
from artemis_web.perception.locators import LocatorResolver, ResolvedLocator
from artemis_web.perception.stability import wait_for_dom_stable
from artemis_web.utils.logger import get_logger

logger = get_logger(__name__)

_SCROLL_STEP = 600

# 常见按键别名归一化为 Playwright 支持的键名，未识别的键保持原样。
_KEY_ALIASES: dict[str, str] = {
    "pagedown": "PageDown",
    "pgdn": "PageDown",
    "pageup": "PageUp",
    "pgup": "PageUp",
    "arrowdown": "ArrowDown",
    "arrowup": "ArrowUp",
    "arrowleft": "ArrowLeft",
    "arrowright": "ArrowRight",
    "escape": "Escape",
    "esc": "Escape",
    "space": "Space",
    "spacebar": "Space",
    "enter": "Enter",
    "return": "Enter",
    "tab": "Tab",
    "backspace": "Backspace",
    "delete": "Delete",
    "del": "Delete",
    "insert": "Insert",
    "ins": "Insert",
    "home": "Home",
    "end": "End",
    "shift": "Shift",
    "control": "Control",
    "ctrl": "Control",
    "alt": "Alt",
    "option": "Alt",
    "meta": "Meta",
    "cmd": "Meta",
    "command": "Meta",
    "capslock": "CapsLock",
}
_KEY_NAME_SEPARATOR_PATTERN = re.compile(r"[\s_-]+")


def _normalize_single_key_name(part: str) -> str:
    """归一化单个按键名；未知按键原样返回。"""
    stripped = part.strip()
    if not stripped:
        return part
    compact = _KEY_NAME_SEPARATOR_PATTERN.sub("", stripped).lower()
    return _KEY_ALIASES.get(compact, stripped)


def normalize_key_name(key: str) -> str:
    """把常见按键别名归一化为 Playwright 支持的键名。

    支持组合键（如 ``Control+Page_Down``），逐段归一化；未知按键保持原值，
    交由 Playwright 抛出原有错误。
    """
    raw = str(key or "")
    if not raw or raw == "+":
        return raw
    parts = raw.split("+")
    if len(parts) == 1:
        return _normalize_single_key_name(raw)
    normalized_parts: list[str] = []
    for part in parts:
        if not part:
            return raw
        normalized_parts.append(_normalize_single_key_name(part))
    return "+".join(normalized_parts)

# 通用弹层识别规则（与 perception/extractor_js.js 保持一致）：
# 仅使用标准语义（dialog[open] / role=dialog / role=alertdialog /
# aria-modal=true）与通用几何兜底（固定/绝对定位、含交互控件、
# 非页面主结构区域、非贴顶/贴底的窄导航条或工具栏，且覆盖视口中心
# 或包含表单输入控件且非整页容器；按 z-index 与 DOM 顺序取最顶层），
# 不匹配具体 class 名关键字。
_MODAL_DETECTION_JS = r"""
  const ARTEMIS_MODAL_SEMANTIC_SELECTOR =
    'dialog[open], [role="dialog"], [role="alertdialog"],' +
    ' [aria-modal="true"]';
  const ARTEMIS_MODAL_INTERACTIVE_SELECTOR = [
    'input', 'textarea', 'select', 'form', 'button', 'a[href]',
    '[role="button"]', '[role="link"]', '[role="checkbox"]',
    '[role="radio"]', '[role="tab"]', '[role="combobox"]',
    '[role="textbox"]', '[role="switch"]', '[contenteditable="true"]'
  ].join(',');
  const ARTEMIS_MODAL_FORM_SELECTOR = [
    'input', 'textarea', 'select', '[contenteditable="true"]',
    '[contenteditable=""]', '[role="textbox"]', '[role="searchbox"]',
    '[role="combobox"]', '[role="spinbutton"]'
  ].join(',');
  const ARTEMIS_MODAL_STRUCTURE_SELECTOR = [
    'header', 'nav', 'footer', '[role="banner"]',
    '[role="navigation"]', '[role="contentinfo"]'
  ].join(',');
  const artemisModalVisible = (el) => {
    if (!el || el.nodeType !== 1) return false;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return false;
    const style = window.getComputedStyle(el);
    return (
      style.display !== 'none'
      && style.visibility !== 'hidden'
      && parseFloat(style.opacity || '1') !== 0
    );
  };
  const artemisModalHasInteractive = (el) => {
    try {
      return Boolean(
        el.querySelector(ARTEMIS_MODAL_INTERACTIVE_SELECTOR)
      );
    } catch (error) {
      return false;
    }
  };
  const artemisModalInPageStructure = (el) => {
    try {
      return Boolean(
        el && el.closest
        && el.closest(ARTEMIS_MODAL_STRUCTURE_SELECTOR)
      );
    } catch (error) {
      return false;
    }
  };
  const artemisModalHasFormControl = (el) => {
    try {
      return Boolean(
        el.querySelector(ARTEMIS_MODAL_FORM_SELECTOR)
        || (el.matches && el.matches(ARTEMIS_MODAL_FORM_SELECTOR))
      );
    } catch (error) {
      return false;
    }
  };
  const artemisModalCoversCenter = (el) => {
    const rect = el.getBoundingClientRect();
    const vw = window.innerWidth
      || (document.documentElement && document.documentElement.clientWidth)
      || 0;
    const vh = window.innerHeight
      || (document.documentElement && document.documentElement.clientHeight)
      || 0;
    if (!vw || !vh) return false;
    const centerX = vw / 2;
    const centerY = vh / 2;
    return (
      rect.left <= centerX && rect.right >= centerX
      && rect.top <= centerY && rect.bottom >= centerY
    );
  };
  const artemisModalIsEdgeBar = (el) => {
    const rect = el.getBoundingClientRect();
    const vw = window.innerWidth
      || (document.documentElement && document.documentElement.clientWidth)
      || 0;
    const vh = window.innerHeight
      || (document.documentElement && document.documentElement.clientHeight)
      || 0;
    if (!vw || !vh) return false;
    const isNarrowBar = rect.height <= vh * 0.25;
    const isWideBar = rect.width >= vw * 0.5;
    if (!isNarrowBar || !isWideBar) return false;
    const touchesTop = (
      rect.top <= vh * 0.1 && rect.bottom <= vh * 0.5
    );
    const touchesBottom = (
      rect.bottom >= vh * 0.9 && rect.top >= vh * 0.5
    );
    return touchesTop || touchesBottom;
  };
  const artemisModalIsFullPage = (el) => {
    const rect = el.getBoundingClientRect();
    const vw = window.innerWidth
      || (document.documentElement && document.documentElement.clientWidth)
      || 0;
    const vh = window.innerHeight
      || (document.documentElement && document.documentElement.clientHeight)
      || 0;
    if (!vw || !vh) return false;
    return rect.width >= vw * 0.95 && rect.height >= vh * 0.95;
  };
  const artemisModalMatchesGeometry = (el) => {
    if (artemisModalInPageStructure(el)) return false;
    if (artemisModalIsEdgeBar(el)) return false;
    if (artemisModalCoversCenter(el)) return true;
    return (
      artemisModalHasFormControl(el)
      && !artemisModalIsFullPage(el)
    );
  };
  const artemisModalIsSemantic = (el) => {
    try {
      return Boolean(
        el && el.matches
        && el.matches(ARTEMIS_MODAL_SEMANTIC_SELECTOR)
      );
    } catch (error) {
      return false;
    }
  };
  const artemisModalZIndex = (el) => {
    let zIndex = 0;
    let current = el;
    while (current && current.nodeType === 1) {
      let style = null;
      try {
        style = window.getComputedStyle(current);
      } catch (error) {
        style = null;
      }
      if (style && style.position !== 'static') {
        const value = parseInt(style.zIndex, 10);
        if (!Number.isNaN(value)) {
          zIndex = Math.max(zIndex, value);
        }
      }
      current = current.parentElement;
    }
    return zIndex;
  };
  const artemisModalCompare = (left, right) => {
    if (left === right) return 0;
    const zLeft = artemisModalZIndex(left);
    const zRight = artemisModalZIndex(right);
    if (zLeft !== zRight) return zRight - zLeft;
    const position = left.compareDocumentPosition(right);
    if (position & Node.DOCUMENT_POSITION_FOLLOWING) return 1;
    if (position & Node.DOCUMENT_POSITION_PRECEDING) return -1;
    return 0;
  };
  const artemisFindTopModal = () => {
    let semantic = [];
    try {
      semantic = Array.from(
        document.querySelectorAll(ARTEMIS_MODAL_SEMANTIC_SELECTOR)
      );
    } catch (error) {
      semantic = [];
    }
    semantic = semantic.filter((el) => {
      if (!artemisModalVisible(el)) return false;
      const rect = el.getBoundingClientRect();
      return rect.width >= 40 && rect.height >= 20;
    });
    if (semantic.length > 0) {
      semantic.sort(artemisModalCompare);
      return semantic[0];
    }
    const candidates = new Map();
    let allNodes = [];
    try {
      allNodes = Array.from(document.querySelectorAll('*'));
    } catch (error) {
      allNodes = [];
    }
    const vw = window.innerWidth
      || (document.documentElement && document.documentElement.clientWidth)
      || 0;
    const vh = window.innerHeight
      || (document.documentElement && document.documentElement.clientHeight)
      || 0;
    for (const node of allNodes) {
      const tag = node.tagName.toLowerCase();
      if (tag === 'html' || tag === 'body') continue;
      if (!artemisModalVisible(node)) continue;
      let style = null;
      try {
        style = window.getComputedStyle(node);
      } catch (error) {
        continue;
      }
      if (style.position !== 'fixed' && style.position !== 'absolute') {
        continue;
      }
      if (!artemisModalHasInteractive(node)) continue;
      if (!artemisModalMatchesGeometry(node)) continue;
      const rect = node.getBoundingClientRect();
      if (
        rect.bottom <= 0 || rect.right <= 0
        || rect.top >= vh || rect.left >= vw
      ) {
        continue;
      }
      if (artemisModalIsFullPage(node)) {
        try {
          if (node.querySelector('main, [role="main"]')) continue;
        } catch (error) {
          // ignore
        }
        let bestPanel = null;
        let bestDepth = Infinity;
        let bestArea = 0;
        for (const child of node.querySelectorAll('*')) {
          if (!artemisModalVisible(child)) continue;
          if (
            child.matches
            && child.matches('main, [role="main"]')
          ) {
            continue;
          }
          if (artemisModalInPageStructure(child)) continue;
          if (artemisModalIsFullPage(child)) continue;
          if (!artemisModalHasInteractive(child)) continue;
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
        if (bestPanel) candidates.set(bestPanel, true);
        continue;
      }
      candidates.set(node, true);
    }
    if (!candidates.size) return null;
    const sorted = Array.from(candidates.keys()).sort(artemisModalCompare);
    return sorted[0];
  };
"""

_SCROLL_HELPERS_JS = r"""
  const ARTEMIS_SCROLL_OVERFLOW = new Set(['auto', 'scroll', 'overlay']);
  const artemisScrollVisible = (el) => {
    if (!el || el.nodeType !== 1) return false;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return false;
    const style = window.getComputedStyle(el);
    return (
      style.display !== 'none'
      && style.visibility !== 'hidden'
      && parseFloat(style.opacity || '1') !== 0
    );
  };
  const artemisIsScrollContainer = (el) => {
    if (
      !el || el.nodeType !== 1
      || el === document.body || el === document.documentElement
    ) {
      return false;
    }
    if (!artemisScrollVisible(el)) return false;
    let style = null;
    try {
      style = window.getComputedStyle(el);
    } catch (error) {
      return false;
    }
    const overflowX = style.overflowX || style.overflow || '';
    const overflowY = style.overflowY || style.overflow || '';
    const canY = ARTEMIS_SCROLL_OVERFLOW.has(overflowY)
      && el.scrollHeight > el.clientHeight + 1;
    const canX = ARTEMIS_SCROLL_OVERFLOW.has(overflowX)
      && el.scrollWidth > el.clientWidth + 1;
    return canY || canX;
  };
  const artemisIsDocumentScrollable = () => {
    const doc = document.scrollingElement || document.documentElement;
    if (!doc) return false;
    const rootStyle = window.getComputedStyle(document.documentElement);
    const bodyStyle = document.body
      ? window.getComputedStyle(document.body)
      : null;
    const isHidden = (style) => Boolean(
      style && (
        style.overflow === 'hidden' || style.overflow === 'clip'
        || style.overflowY === 'hidden' || style.overflowY === 'clip'
      )
    );
    if (isHidden(rootStyle) || isHidden(bodyStyle)) return false;
    return (
      doc.scrollHeight > doc.clientHeight + 1
      || doc.scrollWidth > doc.clientWidth + 1
    );
  };
  const artemisParentOrHost = (node) => {
    if (!node) return null;
    if (node.parentElement) return node.parentElement;
    const root = node.getRootNode ? node.getRootNode() : null;
    if (typeof ShadowRoot !== 'undefined' && root instanceof ShadowRoot) {
      return root.host;
    }
    return null;
  };
  const artemisScrollSnapshot = (el) => ({
    top: Math.round(el.scrollTop || 0),
    left: Math.round(el.scrollLeft || 0),
    maxTop: Math.max(0, Math.round(el.scrollHeight - el.clientHeight)),
    maxLeft: Math.max(0, Math.round(el.scrollWidth - el.clientWidth)),
  });
  const artemisDescribeElement = (el) => {
    if (!el) return '';
    if (
      el === document.scrollingElement
      || el === document.documentElement
      || el === document.body
    ) {
      return 'document';
    }
    const tag = el.tagName ? el.tagName.toLowerCase() : '';
    const id = el.id ? `#${el.id}` : '';
    let cls = '';
    if (typeof el.className === 'string' && el.className.trim()) {
      cls = '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.');
    }
    return `${tag}${id}${cls}`;
  };
  const artemisApplyDelta = (el, dx, dy) => {
    if (
      el === document.scrollingElement
      || el === document.documentElement
      || el === document.body
    ) {
      window.scrollBy(dx, dy);
    } else {
      el.scrollBy(dx, dy);
    }
  };
  const artemisApplyEdge = (el, edge) => {
    const maxTop = Math.max(0, el.scrollHeight - el.clientHeight);
    const targetTop = edge === 'top' ? 0 : maxTop;
    if (
      el === document.scrollingElement
      || el === document.documentElement
      || el === document.body
    ) {
      window.scrollTo(el.scrollLeft || 0, targetTop);
    } else {
      el.scrollTo(el.scrollLeft || 0, targetTop);
    }
  };
  const artemisCanScrollBy = (el, dx, dy) => {
    if (dy > 0 && el.scrollTop < Math.max(0, el.scrollHeight - el.clientHeight) - 0.5) {
      return true;
    }
    if (dy < 0 && el.scrollTop > 0.5) return true;
    if (dx > 0 && el.scrollLeft < Math.max(0, el.scrollWidth - el.clientWidth) - 0.5) {
      return true;
    }
    if (dx < 0 && el.scrollLeft > 0.5) return true;
    return false;
  };
  const artemisCanScrollEdge = (el, edge) => {
    const maxTop = Math.max(0, el.scrollHeight - el.clientHeight);
    if (edge === 'top') return el.scrollTop > 0.5;
    return el.scrollTop < maxTop - 0.5;
  };
  const artemisBuildResult = (before, after, container, extra) => {
    const applied = (
      Math.abs(after.top - before.top) > 0.5
      || Math.abs(after.left - before.left) > 0.5
    );
    return Object.assign({
      ok: true,
      applied,
      container,
      before,
      after,
    }, extra || {});
  };
"""

_MODAL_TEXT_JS = (
    "() => {"
    + _MODAL_DETECTION_JS
    + r"""
      const modal = artemisFindTopModal();
      const root = modal || document.body;
      return (root ? root.innerText : '') || '';
    }"""
)

_SCROLL_SIGNATURE_JS = r"""
() => {
  const parts = [];
  const doc = document.scrollingElement || document.documentElement;
  if (doc) {
    parts.push(
      `doc:${Math.round(doc.scrollTop)}:${Math.round(doc.scrollLeft)}`
    );
  }
  let index = 0;
  for (const element of document.querySelectorAll('*')) {
    index += 1;
    if (element.scrollTop || element.scrollLeft) {
      parts.push(
        `${index}:${Math.round(element.scrollTop)}:`
        + `${Math.round(element.scrollLeft)}`
      );
    }
  }
  return parts.join('|');
}
"""

_FIND_MODAL_JS = (
    "() => {"
    + _MODAL_DETECTION_JS
    + r"""
      return Boolean(artemisFindTopModal());
    }"""
)

_REF_SCROLL_SCRIPT = (
    "(el, params) => {"
    + _SCROLL_HELPERS_JS
    + r"""
      const findScrollable = (start) => {
        let node = start;
        while (node && node.nodeType === 1) {
          if (artemisIsScrollContainer(node)) return node;
          node = artemisParentOrHost(node);
        }
        if (artemisIsDocumentScrollable()) {
          return document.scrollingElement || document.documentElement;
        }
        return null;
      };
      const target = findScrollable(el);
      if (!target) {
        return {ok: false, reason: 'no_scrollable'};
      }
      const before = artemisScrollSnapshot(target);
      if (params.mode === 'edge') {
        artemisApplyEdge(target, params.edge);
      } else {
        artemisApplyDelta(target, params.dx, params.dy);
      }
      const after = artemisScrollSnapshot(target);
      return artemisBuildResult(
        before,
        after,
        artemisDescribeElement(target),
        {mode: params.mode}
      );
    }"""
)

_MODAL_SCROLL_SCRIPT = (
    "(params) => {"
    + _MODAL_DETECTION_JS
    + _SCROLL_HELPERS_JS
    + r"""
      const modal = artemisFindTopModal();
      if (!modal) {
        return {ok: false, hasModal: false, reason: 'no_modal'};
      }
      const isSemantic = artemisModalIsSemantic(modal);
      const wantsVertical = (
        params.mode === 'edge' || params.dy !== 0
      );
      const wantsHorizontal = (
        params.mode !== 'edge' && params.dx !== 0
      );
      const candidates = [];
      const pushCandidate = (node, depth) => {
        if (!artemisIsScrollContainer(node)) return;
        let canMove = false;
        if (params.mode === 'edge') {
          canMove = artemisCanScrollEdge(node, params.edge);
        } else {
          canMove = artemisCanScrollBy(node, params.dx, params.dy);
        }
        let axisMatch = false;
        if (wantsVertical
          && node.scrollHeight > node.clientHeight + 1) {
          axisMatch = true;
        }
        if (wantsHorizontal
          && node.scrollWidth > node.clientWidth + 1) {
          axisMatch = true;
        }
        const rect = node.getBoundingClientRect();
        const vw = window.innerWidth || 0;
        const vh = window.innerHeight || 0;
        const interW = Math.max(
          0,
          Math.min(rect.right, vw) - Math.max(rect.left, 0)
        );
        const interH = Math.max(
          0,
          Math.min(rect.bottom, vh) - Math.max(rect.top, 0)
        );
        candidates.push({
          el: node,
          canMove,
          axisMatch,
          area: interW * interH,
          depth,
        });
      };
      pushCandidate(modal, 0);
      let depth = 0;
      for (const node of modal.querySelectorAll('*')) {
        depth += 1;
        pushCandidate(node, depth);
      }
      if (!candidates.length) {
        return {
          ok: false,
          hasModal: true,
          isSemantic,
          reason: 'modal_no_scrollable',
        };
      }
      candidates.sort((left, right) => {
        if (left.canMove !== right.canMove) {
          return Number(right.canMove) - Number(left.canMove);
        }
        if (left.axisMatch !== right.axisMatch) {
          return Number(right.axisMatch) - Number(left.axisMatch);
        }
        if (left.area !== right.area) return right.area - left.area;
        return right.depth - left.depth;
      });
      const target = candidates[0].el;
      const before = artemisScrollSnapshot(target);
      if (params.mode === 'edge') {
        artemisApplyEdge(target, params.edge);
      } else {
        artemisApplyDelta(target, params.dx, params.dy);
      }
      const after = artemisScrollSnapshot(target);
      return artemisBuildResult(
        before,
        after,
        artemisDescribeElement(target),
        {hasModal: true, isSemantic, mode: params.mode}
      );
    }"""
)

_VIEWPORT_SCROLL_SCRIPT = (
    "(params) => {"
    + _SCROLL_HELPERS_JS
    + r"""
      const doc = document.scrollingElement || document.documentElement;
      const vw = window.innerWidth
        || (doc && doc.clientWidth) || 0;
      const vh = window.innerHeight
        || (doc && doc.clientHeight) || 0;
      const candidates = [];
      if (artemisIsDocumentScrollable() && doc) {
        candidates.push({
          el: doc,
          area: vw * vh,
          priority: 1,
          order: -1,
        });
      }
      let order = 0;
      for (const node of document.querySelectorAll('*')) {
        order += 1;
        if (
          node === doc
          || node === document.documentElement
          || node === document.body
        ) {
          continue;
        }
        if (!artemisIsScrollContainer(node)) continue;
        const rect = node.getBoundingClientRect();
        const interW = Math.max(
          0,
          Math.min(rect.right, vw) - Math.max(rect.left, 0)
        );
        const interH = Math.max(
          0,
          Math.min(rect.bottom, vh) - Math.max(rect.top, 0)
        );
        const area = interW * interH;
        if (area <= 0) continue;
        candidates.push({
          el: node,
          area,
          priority: 0,
          order,
        });
      }
      if (!candidates.length) {
        if (params.mode === 'edge' && params.allowDocumentFallback && doc) {
          const before = artemisScrollSnapshot(doc);
          artemisApplyEdge(doc, params.edge);
          const after = artemisScrollSnapshot(doc);
          return artemisBuildResult(
            before,
            after,
            'document',
            {mode: 'edge', fallback: 'document'}
          );
        }
        return {ok: false, reason: 'no_scrollable'};
      }
      candidates.sort((left, right) => {
        if (left.area !== right.area) return right.area - left.area;
        if (left.priority !== right.priority) {
          return right.priority - left.priority;
        }
        return left.order - right.order;
      });
      const target = candidates[0].el;
      const before = artemisScrollSnapshot(target);
      if (params.mode === 'edge') {
        artemisApplyEdge(target, params.edge);
      } else {
        artemisApplyDelta(target, params.dx, params.dy);
      }
      const after = artemisScrollSnapshot(target);
      return artemisBuildResult(
        before,
        after,
        artemisDescribeElement(target),
        {mode: params.mode}
      );
    }"""
)


_DATE_VALUE_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$"
)
_CHOICE_POLL_INTERVAL_SECONDS = 0.05
_DATE_POLL_INTERVAL_SECONDS = 0.05
_DATE_CELL_ATTRS = (
    "data-date",
    "data-value",
    "aria-label",
    "title",
)

_CHOICE_COMMON_OPTION_SELECTOR = ", ".join(
    [
        '[role="listbox"] li',
        '[role="listbox"] > *',
        '[role="menu"] li',
        '[role="menu"] > *',
        ".dropdown-menu li",
        ".select-options li",
        ".options li",
        '[class*="option-item"]',
        '[class*="dropdown"] [class*="option"]',
        '[class*="listbox"] [class*="option"]',
        ".select2-results__option",
        '[class*="select2-results__option"]',
    ]
)

# 点击候选项后通用读取触发器当前显示值（不依赖特定组件类名）。
_READ_TRIGGER_DISPLAY_JS = r"""
(el) => {
  const normalize = (value) =>
    String(value || "").replace(/\s+/g, " ").trim();
  const tag = (el.tagName || "").toLowerCase();
  const pushSelectTexts = (select, sink) => {
    try {
      const options = Array.from(select.selectedOptions || []);
      for (const option of options) {
        const text = normalize(
          option.label || option.textContent || option.innerText
        );
        if (text) sink.push(text);
      }
    } catch (error) {}
  };
  const values = [];
  const push = (value) => {
    const cleaned = normalize(value);
    if (cleaned && !values.includes(cleaned)) values.push(cleaned);
  };
  try {
    push(el.getAttribute && el.getAttribute("aria-valuetext"));
    if (tag === "input" || tag === "textarea") {
      push(el.value);
    }
    if (tag === "select") {
      const selected = [];
      pushSelectTexts(el, selected);
      for (const text of selected) push(text);
    }
    const activeId = el.getAttribute
      ? el.getAttribute("aria-activedescendant")
      : "";
    if (activeId) {
      const active = document.getElementById(activeId);
      if (active) push(active.innerText || active.textContent);
    }
    for (const attr of ["aria-controls", "aria-owns"]) {
      const raw = (el.getAttribute && el.getAttribute(attr)) || "";
      for (const id of raw.split(/\s+/).filter(Boolean)) {
        const node = document.getElementById(id);
        if (!node) continue;
        const nodeTag = (node.tagName || "").toLowerCase();
        if (nodeTag === "input" || nodeTag === "textarea") {
          push(node.value);
        } else if (nodeTag === "select") {
          const selected = [];
          pushSelectTexts(node, selected);
          for (const text of selected) push(text);
        }
        if (node.querySelector) {
          const selectedNode = node.querySelector(
            '[role="option"][aria-selected="true"], option:checked'
          );
          if (selectedNode) {
            push(selectedNode.getAttribute("aria-label"));
            push(selectedNode.innerText || selectedNode.textContent);
          }
        }
      }
    }
    if (el.querySelector) {
      for (const node of Array.from(
        el.querySelectorAll("input, textarea, select")
      )) {
        const nodeTag = (node.tagName || "").toLowerCase();
        if (nodeTag === "select") {
          const selected = [];
          pushSelectTexts(node, selected);
          for (const text of selected) push(text);
        } else {
          push(node.value);
        }
      }
    }
    push(el.innerText || el.textContent);
    push(el.getAttribute && el.getAttribute("aria-label"));
    push(el.getAttribute && el.getAttribute("title"));
  } catch (error) {}
  return values.length ? values[0] : "";
}
"""

# 仅从当前触发元素自己的下拉作用域收集选项根，避免混入页面其他弹层或下拉。
_OPTION_SCOPE_JS = r"""
(trigger) => {
  const isVisible = (el) => {
    if (!el || el.nodeType !== 1 || !el.isConnected) return false;
    let rect = null;
    try {
      rect = el.getBoundingClientRect();
    } catch (error) {
      return false;
    }
    if (!rect || rect.width <= 0 || rect.height <= 0) return false;
    let style = null;
    try {
      style = window.getComputedStyle(el);
    } catch (error) {
      return false;
    }
    if (!style || style.display === 'none') return false;
    if (style.visibility === 'hidden' || style.visibility === 'collapse') {
      return false;
    }
    if (parseFloat(style.opacity || '1') === 0) return false;
    return true;
  };
  const OPTION_LIKE_SELECTOR = [
    '[role="option"]',
    '[role="menuitem"]',
    '[role="menuitemradio"]',
    '[role="menuitemcheckbox"]',
    '.select2-results__option',
    'li',
  ].join(',');
  const hasOptionLike = (el) => {
    try {
      return Boolean(el.querySelector(OPTION_LIKE_SELECTOR))
        || el.matches(OPTION_LIKE_SELECTOR);
    } catch (error) {
      return false;
    }
  };
  const POPUP_SELECTOR = [
    'dialog[open]',
    '[role="dialog"]',
    '[role="alertdialog"]',
    '[aria-modal="true"]',
    '[role="listbox"]',
    '[role="menu"]',
  ].join(',');
  const POPUP_MARKER = new RegExp(
    '(dropdown|popup|popover|listbox|menu|autocomplete|suggest|typeahead'
    + '|select2-dropdown|select2-results)',
    'i'
  );
  const isPopupLike = (el) => {
    if (!el || el.nodeType !== 1) return false;
    try {
      if (el.matches(POPUP_SELECTOR)) return true;
      const marker = `${el.className || ''} ${el.id || ''}`;
      if (POPUP_MARKER.test(marker)) return true;
      const style = window.getComputedStyle(el);
      if (
        style
        && (style.position === 'absolute' || style.position === 'fixed')
        && hasOptionLike(el)
      ) {
        return true;
      }
    } catch (error) {
      return false;
    }
    return false;
  };
  const pushRoot = (roots, el) => {
    if (!el || el.nodeType !== 1) return;
    if (el === document.body || el === document.documentElement) return;
    if (!isVisible(el)) return;
    if (roots.some((existing) => existing === el)) return;
    if (roots.some((existing) => existing.contains(el))) return;
    for (let index = roots.length - 1; index >= 0; index--) {
      if (el.contains(roots[index])) roots.splice(index, 1);
    }
    roots.push(el);
  };
  const containsTrigger = (node, triggerNode) => {
    try {
      return node === triggerNode || node.contains(triggerNode);
    } catch (error) {
      return false;
    }
  };
  const expandPopupContainer = (target, triggerNode) => {
    let best = isVisible(target) ? target : null;
    let node = target.parentElement;
    let depth = 0;
    while (
      node
      && node !== document.body
      && node !== document.documentElement
      && depth < 8
    ) {
      if (containsTrigger(node, triggerNode)) break;
      if (isVisible(node) && isPopupLike(node)) best = node;
      node = node.parentElement;
      depth++;
    }
    return best;
  };
  const ownRoots = [];
  const isTriggerNode = trigger && trigger.nodeType === 1;
  let hasExplicitOwnTarget = false;
  if (isTriggerNode) {
    const triggerNodes = [trigger];
    try {
      const combobox = trigger.closest('[role="combobox"]');
      if (combobox && combobox !== trigger) triggerNodes.push(combobox);
    } catch (error) {
      // ignore
    }
    let ancestor = trigger.parentElement;
    let depth = 0;
    while (ancestor && ancestor !== document.body && depth < 4) {
      let isCombobox = false;
      try {
        isCombobox = (
          (ancestor.getAttribute('role') || '').toLowerCase() === 'combobox'
        );
      } catch (error) {
        isCombobox = false;
      }
      if (
        ancestor.hasAttribute('aria-controls')
        || ancestor.hasAttribute('aria-owns')
        || isCombobox
      ) {
        if (!triggerNodes.includes(ancestor)) triggerNodes.push(ancestor);
      }
      ancestor = ancestor.parentElement;
      depth++;
    }
    for (const node of triggerNodes) {
      for (const attr of ['aria-controls', 'aria-owns']) {
        const raw = (node.getAttribute && node.getAttribute(attr)) || '';
        for (const id of raw.split(/\s+/).filter(Boolean)) {
          let target = null;
          try {
            target = document.getElementById(id);
          } catch (error) {
            target = null;
          }
          if (!target) continue;
          hasExplicitOwnTarget = true;
          const container = expandPopupContainer(target, trigger) || target;
          if (isVisible(container)) pushRoot(ownRoots, container);
        }
      }
    }
    let select2Container = null;
    try {
      select2Container = trigger.closest('.select2-container');
    } catch (error) {
      select2Container = null;
    }
    if (select2Container) {
      hasExplicitOwnTarget = true;
      let ownDropdown = null;
      try {
        ownDropdown = select2Container.querySelector(
          '.select2-dropdown, .select2-results'
        );
      } catch (error) {
        ownDropdown = null;
      }
      if (ownDropdown && isVisible(ownDropdown)) {
        pushRoot(ownRoots, select2Container);
      } else if (
        select2Container.classList
        && select2Container.classList.contains('select2-container--open')
      ) {
        pushRoot(ownRoots, select2Container);
      }
      let isExpanded = null;
      for (const node of triggerNodes) {
        const expanded = node.getAttribute
          && node.getAttribute('aria-expanded');
        if (expanded === 'true') {
          isExpanded = true;
          break;
        }
        if (expanded === 'false') isExpanded = false;
      }
      if (!ownRoots.length && isExpanded !== false) {
        let openContainers = [];
        try {
          openContainers = Array.from(
            document.querySelectorAll('.select2-container--open')
          ).filter(isVisible);
        } catch (error) {
          openContainers = [];
        }
        if (!openContainers.length) {
          try {
            openContainers = Array.from(
              document.querySelectorAll('.select2-dropdown')
            ).filter(isVisible);
          } catch (error) {
            openContainers = [];
          }
        }
        let chosen = null;
        if (openContainers.length === 1) {
          chosen = openContainers[0];
        } else if (openContainers.length > 1) {
          const ownDataId = (
            select2Container.getAttribute('data-select2-id')
            || trigger.getAttribute('data-select2-id')
            || ''
          );
          if (ownDataId) {
            chosen = openContainers.find(
              (node) => node.getAttribute('data-select2-id') === ownDataId
            ) || null;
          }
          if (!chosen) {
            const triggerRect = trigger.getBoundingClientRect();
            const distance = (el) => {
              try {
                const rect = el.getBoundingClientRect();
                const dx = Math.max(
                  0,
                  Math.max(
                    triggerRect.left - rect.right,
                    rect.left - triggerRect.right
                  )
                );
                const dy = Math.max(
                  0,
                  Math.max(
                    triggerRect.top - rect.bottom,
                    rect.top - triggerRect.bottom
                  )
                );
                return dx * dx + dy * dy;
              } catch (error) {
                return Number.MAX_SAFE_INTEGER;
              }
            };
            chosen = openContainers.slice().sort(
              (left, right) => distance(left) - distance(right)
            )[0];
          }
        }
        if (chosen) pushRoot(ownRoots, chosen);
      }
    }
  }
  if (ownRoots.length) return ownRoots;
  if (hasExplicitOwnTarget) return [];

  const siblingRoots = [];
  if (isTriggerNode) {
    let container = trigger;
    for (
      let level = 0;
      level < 4 && container && container !== document.body;
      level++
    ) {
      const levelRoots = [];
      for (const direction of [
        'nextElementSibling',
        'previousElementSibling',
      ]) {
        let sibling = container[direction];
        let checked = 0;
        while (sibling && checked < 8) {
          if (
            isVisible(sibling)
            && hasOptionLike(sibling)
            && isPopupLike(sibling)
          ) {
            pushRoot(levelRoots, sibling);
          }
          sibling = sibling[direction];
          checked++;
        }
      }
      if (levelRoots.length) {
        for (const root of levelRoots) pushRoot(siblingRoots, root);
        break;
      }
      container = container.parentElement;
    }
  }
  if (siblingRoots.length) return siblingRoots;

  const candidates = [];
  const pushCandidate = (el) => {
    if (!el || el.nodeType !== 1) return;
    if (el === document.body || el === document.documentElement) return;
    if (!isVisible(el)) return;
    if (candidates.some((existing) => existing === el)) return;
    if (candidates.some((existing) => existing.contains(el))) return;
    for (let index = candidates.length - 1; index >= 0; index--) {
      if (el.contains(candidates[index])) candidates.splice(index, 1);
    }
    candidates.push(el);
  };
  const candidateSelectors = [
    '.select2-container--open',
    '.select2-dropdown',
    POPUP_SELECTOR,
    '[class*="autocomplete"]',
    '[class*="suggest"]',
    '[class*="typeahead"]',
  ];
  for (const selector of candidateSelectors) {
    let nodes = [];
    try {
      nodes = Array.from(document.querySelectorAll(selector));
    } catch (error) {
      nodes = [];
    }
    for (const node of nodes) {
      if (!isVisible(node)) continue;
      let tag = '';
      try {
        tag = (node.tagName || '').toLowerCase();
      } catch (error) {
        tag = '';
      }
      if (['input', 'textarea', 'select', 'option'].includes(tag)) continue;
      let isSelect2Layer = false;
      try {
        isSelect2Layer = node.matches(
          '.select2-container--open, .select2-dropdown'
        );
      } catch (error) {
        isSelect2Layer = false;
      }
      if (!isSelect2Layer && !hasOptionLike(node)) continue;
      pushCandidate(node);
    }
  }
  if (!isTriggerNode) return candidates;
  const distanceToTrigger = (el) => {
    try {
      const a = trigger.getBoundingClientRect();
      const b = el.getBoundingClientRect();
      const dx = Math.max(
        0,
        Math.max(a.left - b.right, b.left - a.right)
      );
      const dy = Math.max(
        0,
        Math.max(a.top - b.bottom, b.top - a.bottom)
      );
      return dx * dx + dy * dy;
    } catch (error) {
      return Number.MAX_SAFE_INTEGER;
    }
  };
  candidates.sort(
    (left, right) => distanceToTrigger(left) - distanceToTrigger(right)
  );
  return candidates.length ? [candidates[0]] : [];
}
"""

_OPTION_CANDIDATES_JS = r"""
(root, trigger) => {
  const isVisible = (el) => {
    if (!el || el.nodeType !== 1 || !el.isConnected) return false;
    let rect = null;
    try {
      rect = el.getBoundingClientRect();
    } catch (error) {
      return false;
    }
    if (!rect || rect.width <= 0 || rect.height <= 0) return false;
    let style = null;
    try {
      style = window.getComputedStyle(el);
    } catch (error) {
      return false;
    }
    if (!style || style.display === 'none') return false;
    if (style.visibility === 'hidden' || style.visibility === 'collapse') {
      return false;
    }
    if (parseFloat(style.opacity || '1') === 0) return false;
    return true;
  };
  const OPTION_SELECTOR = [
    '[role="option"]',
    '[role="menuitem"]',
    '[role="menuitemradio"]',
    '[role="menuitemcheckbox"]',
    '.select2-results__option',
    '[class*="select2-results__option"]',
    '[class*="option-item"]',
    '[class*="dropdown"] [class*="option"]',
    '[class*="listbox"] [class*="option"]',
    '[role="listbox"] li',
    '[role="listbox"] > *',
    '[role="menu"] li',
    '[role="menu"] > *',
    'li',
  ].join(',');
  const BLOCKED_ROLES = new Set([
    'presentation', 'none', 'separator', 'group', 'heading',
  ]);
  const isHiddenByAria = (el) => {
    let node = el;
    while (node && node !== root) {
      if (
        node.getAttribute
        && node.getAttribute('aria-hidden') === 'true'
      ) {
        return true;
      }
      node = node.parentElement;
    }
    return false;
  };
  const isDisabled = (el) => {
    if (el.disabled) return true;
    if (el.getAttribute('aria-disabled') === 'true') return true;
    const cls = String(el.getAttribute('class') || '').toLowerCase();
    if (/(^|[\s_-])(disabled|is-disabled|forbidden)([\s_-]|$)/.test(cls)) {
      return true;
    }
    try {
      const style = window.getComputedStyle(el);
      if (style.pointerEvents === 'none') return true;
    } catch (error) {
      return false;
    }
    return false;
  };
  const isDecorative = (el) => {
    const role = (el.getAttribute('role') || '').toLowerCase();
    if (BLOCKED_ROLES.has(role)) return true;
    const cls = String(el.getAttribute('class') || '').toLowerCase();
    if (cls.includes('select2-results__message')) return true;
    if (cls.includes('select2-results__group')) return true;
    if (cls.includes('select2-results__option--disabled')) return true;
    if (isHiddenByAria(el)) return true;
    const text = String(el.innerText || el.textContent || '').trim();
    if (!text) return true;
    return false;
  };
  const isInTrigger = (el) => {
    if (!trigger || trigger.nodeType !== 1) return false;
    try {
      return el === trigger || trigger.contains(el);
    } catch (error) {
      return false;
    }
  };
  const matchesOption = (node) => {
    try {
      return node.matches(OPTION_SELECTOR);
    } catch (error) {
      return false;
    }
  };
  const hasOptionAncestor = (el) => {
    let node = el.parentElement;
    while (node && node !== root) {
      if (matchesOption(node)) return true;
      node = node.parentElement;
    }
    return false;
  };
  let nodes = [];
  try {
    nodes = Array.from(root.querySelectorAll(OPTION_SELECTOR));
  } catch (error) {
    nodes = [];
  }
  const result = [];
  for (const el of nodes) {
    if (isInTrigger(el)) continue;
    if (!isVisible(el)) continue;
    if (isDisabled(el)) continue;
    if (isDecorative(el)) continue;
    if (hasOptionAncestor(el)) continue;
    result.push(el);
  }
  return result;
}
"""

# 在触发器自己的下拉作用域内查找可见可用的搜索输入框。
_FIND_SCOPED_SEARCH_INPUT_JS = r"""
(trigger) => {
  const isVisible = (el) => {
    if (!el || el.nodeType !== 1 || !el.isConnected) return false;
    let rect = null;
    try {
      rect = el.getBoundingClientRect();
    } catch (error) {
      return false;
    }
    if (!rect || rect.width <= 0 || rect.height <= 0) return false;
    let style = null;
    try {
      style = window.getComputedStyle(el);
    } catch (error) {
      return false;
    }
    if (!style || style.display === 'none') return false;
    if (style.visibility === 'hidden' || style.visibility === 'collapse') {
      return false;
    }
    if (parseFloat(style.opacity || '1') === 0) return false;
    return true;
  };
  const isUsableInput = (el) => {
    if (!el || el.nodeType !== 1 || !isVisible(el)) return false;
    if (el.disabled) return false;
    if (el.getAttribute('aria-disabled') === 'true') return false;
    if (el.getAttribute('aria-hidden') === 'true') return false;
    const tag = (el.tagName || '').toLowerCase();
    if (tag === 'textarea') {
      return !(el.readOnly || el.hasAttribute('readonly'));
    }
    if (tag === 'input') {
      const type = String(
        el.getAttribute('type') || el.type || 'text'
      ).toLowerCase();
      if ([
        'hidden', 'checkbox', 'radio', 'file', 'button', 'submit',
        'reset', 'image', 'range', 'color',
      ].includes(type)) {
        return false;
      }
      if (
        el.readOnly
        || el.hasAttribute('readonly')
        || el.getAttribute('aria-readonly') === 'true'
      ) {
        return false;
      }
      return true;
    }
    return el.isContentEditable === true;
  };
  const INPUT_SELECTORS = [
    '.select2-search__field',
    'input[type="search"]',
    [
      'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"])',
      ':not([type="file"]):not([type="button"]):not([type="submit"])',
      ':not([type="reset"]):not([type="image"]):not([type="range"])',
      ':not([type="color"])',
    ].join(''),
    'textarea',
    '[contenteditable="true"]',
  ];
  const pickInput = (root) => {
    if (!root || root.nodeType !== 1) return null;
    const found = [];
    for (const selector of INPUT_SELECTORS) {
      try {
        if (root.matches && root.matches(selector)) found.push(root);
      } catch (error) {
        // ignore
      }
      let nodes = [];
      try {
        nodes = Array.from(root.querySelectorAll(selector));
      } catch (error) {
        nodes = [];
      }
      for (const node of nodes) {
        if (!found.includes(node)) found.push(node);
      }
    }
    for (const node of found) {
      if (isUsableInput(node)) return node;
    }
    return null;
  };
  const pushRoot = (roots, el) => {
    if (!el || el.nodeType !== 1) return;
    if (el === document.body || el === document.documentElement) return;
    if (!isVisible(el)) return;
    if (roots.some((existing) => existing === el)) return;
    if (roots.some((existing) => existing.contains(el))) return;
    for (let index = roots.length - 1; index >= 0; index--) {
      if (el.contains(roots[index])) roots.splice(index, 1);
    }
    roots.push(el);
  };
  const containsTrigger = (node, triggerNode) => {
    try {
      return node === triggerNode || node.contains(triggerNode);
    } catch (error) {
      return false;
    }
  };
  const OPTION_LIKE_SELECTOR = [
    '[role="option"]',
    '[role="menuitem"]',
    '[role="menuitemradio"]',
    '[role="menuitemcheckbox"]',
    '.select2-results__option',
    'li',
  ].join(',');
  const hasOptionLike = (el) => {
    try {
      return Boolean(el.querySelector(OPTION_LIKE_SELECTOR))
        || el.matches(OPTION_LIKE_SELECTOR);
    } catch (error) {
      return false;
    }
  };
  const POPUP_SELECTOR = [
    'dialog[open]',
    '[role="dialog"]',
    '[role="alertdialog"]',
    '[aria-modal="true"]',
    '[role="listbox"]',
    '[role="menu"]',
  ].join(',');
  const POPUP_MARKER = new RegExp(
    '(dropdown|popup|popover|listbox|menu|autocomplete|suggest|typeahead'
    + '|select2-dropdown|select2-results)',
    'i'
  );
  const isPopupLike = (el) => {
    if (!el || el.nodeType !== 1) return false;
    try {
      if (el.matches(POPUP_SELECTOR)) return true;
      const marker = `${el.className || ''} ${el.id || ''}`;
      if (POPUP_MARKER.test(marker)) return true;
      const style = window.getComputedStyle(el);
      if (
        style
        && (style.position === 'absolute' || style.position === 'fixed')
        && hasOptionLike(el)
      ) {
        return true;
      }
    } catch (error) {
      return false;
    }
    return false;
  };
  const expandPopupContainer = (target, triggerNode) => {
    let best = isVisible(target) ? target : null;
    let node = target.parentElement;
    let depth = 0;
    while (
      node
      && node !== document.body
      && node !== document.documentElement
      && depth < 8
    ) {
      if (containsTrigger(node, triggerNode)) break;
      if (isVisible(node) && isPopupLike(node)) best = node;
      node = node.parentElement;
      depth++;
    }
    return best;
  };
  if (!trigger || trigger.nodeType !== 1) return null;
  if (isUsableInput(trigger)) {
    const triggerTag = (trigger.tagName || '').toLowerCase();
    if (
      triggerTag === 'input'
      || triggerTag === 'textarea'
      || trigger.isContentEditable === true
    ) {
      return trigger;
    }
  }
  const ownRoots = [];
  let hasExplicitOwnTarget = false;
  const triggerNodes = [trigger];
  try {
    const combobox = trigger.closest('[role="combobox"]');
    if (combobox && combobox !== trigger) triggerNodes.push(combobox);
  } catch (error) {
    // ignore
  }
  let ancestor = trigger.parentElement;
  let depth = 0;
  while (ancestor && ancestor !== document.body && depth < 4) {
    let isCombobox = false;
    try {
      isCombobox = (
        (ancestor.getAttribute('role') || '').toLowerCase() === 'combobox'
      );
    } catch (error) {
      isCombobox = false;
    }
    if (
      ancestor.hasAttribute('aria-controls')
      || ancestor.hasAttribute('aria-owns')
      || isCombobox
    ) {
      if (!triggerNodes.includes(ancestor)) triggerNodes.push(ancestor);
    }
    ancestor = ancestor.parentElement;
    depth++;
  }
  for (const node of triggerNodes) {
    for (const attr of ['aria-controls', 'aria-owns']) {
      const raw = (node.getAttribute && node.getAttribute(attr)) || '';
      for (const id of raw.split(/\s+/).filter(Boolean)) {
        let target = null;
        try {
          target = document.getElementById(id);
        } catch (error) {
          target = null;
        }
        if (!target) continue;
        hasExplicitOwnTarget = true;
        const container = expandPopupContainer(target, trigger) || target;
        if (isVisible(container)) pushRoot(ownRoots, container);
      }
    }
  }
  let select2Container = null;
  try {
    select2Container = trigger.closest('.select2-container');
  } catch (error) {
    select2Container = null;
  }
  if (select2Container) {
    hasExplicitOwnTarget = true;
    let ownDropdown = null;
    try {
      ownDropdown = select2Container.querySelector(
        '.select2-dropdown, .select2-results'
      );
    } catch (error) {
      ownDropdown = null;
    }
    if (ownDropdown && isVisible(ownDropdown)) {
      pushRoot(ownRoots, select2Container);
    } else if (
      select2Container.classList
      && select2Container.classList.contains('select2-container--open')
    ) {
      pushRoot(ownRoots, select2Container);
    }
    let isExpanded = null;
    for (const node of triggerNodes) {
      const expanded = node.getAttribute
        && node.getAttribute('aria-expanded');
      if (expanded === 'true') {
        isExpanded = true;
        break;
      }
      if (expanded === 'false') isExpanded = false;
    }
    if (ownRoots.length === 0 && isExpanded !== false) {
      let openContainers = [];
      try {
        openContainers = Array.from(
          document.querySelectorAll('.select2-container--open')
        ).filter(isVisible);
      } catch (error) {
        openContainers = [];
      }
      if (!openContainers.length) {
        try {
          openContainers = Array.from(
            document.querySelectorAll('.select2-dropdown')
          ).filter(isVisible);
        } catch (error) {
          openContainers = [];
        }
      }
      let chosen = null;
      if (openContainers.length === 1) {
        chosen = openContainers[0];
      } else if (openContainers.length > 1) {
        const ownDataId = (
          select2Container.getAttribute('data-select2-id')
          || trigger.getAttribute('data-select2-id')
          || ''
        );
        if (ownDataId) {
          chosen = openContainers.find(
            (node) => node.getAttribute('data-select2-id') === ownDataId
          ) || null;
        }
        if (!chosen) {
          const triggerRect = trigger.getBoundingClientRect();
          const distance = (el) => {
            try {
              const rect = el.getBoundingClientRect();
              const dx = Math.max(
                0,
                Math.max(
                  triggerRect.left - rect.right,
                  rect.left - triggerRect.right
                )
              );
              const dy = Math.max(
                0,
                Math.max(
                  triggerRect.top - rect.bottom,
                  rect.top - triggerRect.bottom
                )
              );
              return dx * dx + dy * dy;
            } catch (error) {
              return Number.MAX_SAFE_INTEGER;
            }
          };
          chosen = openContainers.slice().sort(
            (left, right) => distance(left) - distance(right)
          )[0];
        }
      }
      if (chosen) pushRoot(ownRoots, chosen);
    }
  }
  if (ownRoots.length) {
    for (const root of ownRoots) {
      const input = pickInput(root);
      if (input) return input;
    }
    return pickInput(trigger);
  }
  if (hasExplicitOwnTarget) return pickInput(trigger);
  const subtreeInput = pickInput(trigger);
  if (subtreeInput) return subtreeInput;

  const siblingRoots = [];
  let container = trigger;
  for (
    let level = 0;
    level < 4 && container && container !== document.body;
    level++
  ) {
    const levelRoots = [];
    for (const direction of [
      'nextElementSibling',
      'previousElementSibling',
    ]) {
      let sibling = container[direction];
      let checked = 0;
      while (sibling && checked < 8) {
        if (
          isVisible(sibling)
          && hasOptionLike(sibling)
          && isPopupLike(sibling)
        ) {
          pushRoot(levelRoots, sibling);
        }
        sibling = sibling[direction];
        checked++;
      }
    }
    if (levelRoots.length) {
      for (const root of levelRoots) pushRoot(siblingRoots, root);
      break;
    }
    container = container.parentElement;
  }
  if (siblingRoots.length) {
    for (const root of siblingRoots) {
      const input = pickInput(root);
      if (input) return input;
    }
    return null;
  }

  const candidates = [];
  const pushCandidate = (el) => {
    if (!el || el.nodeType !== 1) return;
    if (el === document.body || el === document.documentElement) return;
    if (!isVisible(el)) return;
    if (candidates.some((existing) => existing === el)) return;
    if (candidates.some((existing) => existing.contains(el))) return;
    for (let index = candidates.length - 1; index >= 0; index--) {
      if (el.contains(candidates[index])) candidates.splice(index, 1);
    }
    candidates.push(el);
  };
  for (const selector of [
    '.select2-container--open',
    '.select2-dropdown',
    POPUP_SELECTOR,
    '[class*="autocomplete"]',
    '[class*="suggest"]',
    '[class*="typeahead"]',
  ]) {
    let nodes = [];
    try {
      nodes = Array.from(document.querySelectorAll(selector));
    } catch (error) {
      nodes = [];
    }
    for (const node of nodes) {
      if (!isVisible(node)) continue;
      let tag = '';
      try {
        tag = (node.tagName || '').toLowerCase();
      } catch (error) {
        tag = '';
      }
      if (['input', 'textarea', 'select', 'option'].includes(tag)) continue;
      let isSelect2Layer = false;
      try {
        isSelect2Layer = node.matches(
          '.select2-container--open, .select2-dropdown'
        );
      } catch (error) {
        isSelect2Layer = false;
      }
      if (!isSelect2Layer && !hasOptionLike(node)) continue;
      pushCandidate(node);
    }
  }
  if (!candidates.length) return null;
  const triggerRect = trigger.getBoundingClientRect();
  const distanceToTrigger = (el) => {
    try {
      const rect = el.getBoundingClientRect();
      const dx = Math.max(
        0,
        Math.max(triggerRect.left - rect.right, rect.left - triggerRect.right)
      );
      const dy = Math.max(
        0,
        Math.max(triggerRect.top - rect.bottom, rect.top - triggerRect.bottom)
      );
      return dx * dx + dy * dy;
    } catch (error) {
      return Number.MAX_SAFE_INTEGER;
    }
  };
  candidates.sort(
    (left, right) => distanceToTrigger(left) - distanceToTrigger(right)
  );
  return pickInput(candidates[0]);
}
"""

# 在下拉作用域内逐步滚动可滚动容器，返回是否成功向下滚动。
_SCROLL_OPTION_SCOPE_JS = r"""
(scope) => {
  const isVisible = (el) => {
    if (!el || el.nodeType !== 1 || !el.isConnected) return false;
    let rect = null;
    try {
      rect = el.getBoundingClientRect();
    } catch (error) {
      return false;
    }
    if (!rect || rect.width <= 0 || rect.height <= 0) return false;
    let style = null;
    try {
      style = window.getComputedStyle(el);
    } catch (error) {
      return false;
    }
    if (!style || style.display === 'none') return false;
    if (style.visibility === 'hidden' || style.visibility === 'collapse') {
      return false;
    }
    if (parseFloat(style.opacity || '1') === 0) return false;
    return true;
  };
  const isScrollable = (el) => {
    if (!isVisible(el)) return false;
    let style = null;
    try {
      style = window.getComputedStyle(el);
    } catch (error) {
      return false;
    }
    if (!style) return false;
    const overflow = `${style.overflowY || ''} ${style.overflow || ''}`;
    if (!/(auto|scroll|overlay)/.test(overflow)) return false;
    return el.scrollHeight > el.clientHeight + 1;
  };
  const nodes = [scope];
  try {
    for (const node of scope.querySelectorAll('*')) nodes.push(node);
  } catch (error) {
    // ignore
  }
  for (const node of nodes) {
    if (!isScrollable(node)) continue;
    const maxScroll = node.scrollHeight - node.clientHeight;
    if (node.scrollTop >= maxScroll - 1) continue;
    const before = node.scrollTop;
    const step = Math.max(40, Math.floor(node.clientHeight * 0.8));
    node.scrollTop = Math.min(maxScroll, before + step);
    if (node.scrollTop !== before) {
      try {
        node.dispatchEvent(new Event('scroll', {bubbles: false}));
      } catch (error) {
        // ignore
      }
      return true;
    }
  }
  return false;
}
"""

# 读取触发器或其最近 combobox 的 aria-expanded / Select2 展开状态。
_TRIGGER_EXPANDED_JS = r"""
(el) => {
  const nodes = [el];
  try {
    const combobox = el.closest('[role="combobox"]');
    if (combobox && combobox !== el) nodes.push(combobox);
  } catch (error) {
    // ignore
  }
  let ancestor = el.parentElement;
  let depth = 0;
  while (ancestor && ancestor !== document.body && depth < 3) {
    if (
      ancestor.getAttribute
      && ancestor.getAttribute('aria-expanded') !== null
    ) {
      nodes.push(ancestor);
    }
    ancestor = ancestor.parentElement;
    depth++;
  }
  let sawFalse = false;
  for (const node of nodes) {
    const value = node.getAttribute && node.getAttribute('aria-expanded');
    if (value === 'true') return true;
    if (value === 'false') sawFalse = true;
    if (
      node.classList
      && node.classList.contains('select2-container--open')
    ) {
      return true;
    }
  }
  try {
    const container = el.closest('.select2-container');
    if (
      container
      && container.classList
      && container.classList.contains('select2-container--open')
    ) {
      return true;
    }
  } catch (error) {
    // ignore
  }
  for (const node of nodes) {
    for (const attr of ['aria-controls', 'aria-owns']) {
      const raw = (node.getAttribute && node.getAttribute(attr)) || '';
      for (const id of raw.split(/\s+/).filter(Boolean)) {
        let target = null;
        try {
          target = document.getElementById(id);
        } catch (error) {
          target = null;
        }
        if (!target) continue;
        const style = window.getComputedStyle(target);
        if (style.display === 'none' || style.visibility === 'hidden') {
          continue;
        }
        const rect = target.getBoundingClientRect();
        if (rect.width > 0 && rect.height > 0) return true;
      }
    }
  }
  if (sawFalse) return false;
  return null;
}
"""

# 在可见弹出层/自动完成浮层中按文本重新查找瞬时选项。
_FIND_TRANSIENT_OPTION_JS = r"""
(payload) => {
  const data = payload || {};
  const roleHint = String(data.role || '').toLowerCase();
  const rawTexts = Array.isArray(data.texts) ? data.texts : [];
  const normalize = (value) => String(value || '')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase();
  const targets = rawTexts
    .map(normalize)
    .filter((item) => Boolean(item));
  const isVisible = (el) => {
    if (!el || el.nodeType !== 1 || !el.isConnected) return false;
    let rect = null;
    try {
      rect = el.getBoundingClientRect();
    } catch (error) {
      return false;
    }
    if (!rect || rect.width <= 0 || rect.height <= 0) return false;
    let style = null;
    try {
      style = window.getComputedStyle(el);
    } catch (error) {
      return false;
    }
    if (!style || style.display === 'none') return false;
    if (style.visibility === 'hidden' || style.visibility === 'collapse') {
      return false;
    }
    if (parseFloat(style.opacity || '1') === 0) return false;
    return true;
  };
  const OVERLAY_SELECTOR = [
    '[role="listbox"]',
    '[role="menu"]',
    '[role="dialog"]',
    '[role="alertdialog"]',
    '[aria-modal="true"]',
    '.select2-container--open',
    '.select2-dropdown',
    '.select2-results',
    '.dropdown-menu',
    '[class*="autocomplete"]',
    '[class*="suggest"]',
    '[class*="typeahead"]',
    '[class*="dropdown"]',
    '[class*="popup"]',
    '[id*="autocomplete"]',
    '[id*="suggest"]',
    '[id*="dropdown"]',
    '[id*="popup"]',
  ].join(',');
  const OPTION_SELECTOR = [
    '[role="option"]',
    '[role="menuitem"]',
    '[role="menuitemradio"]',
    '[role="menuitemcheckbox"]',
    '.select2-results__option',
    '[role="listbox"] li',
    '[role="menu"] li',
    '[role="listbox"] > *',
    '[role="menu"] > *',
  ].join(',');
  const OPTION_ROLES = new Set([
    'option', 'menuitem', 'menuitemradio', 'menuitemcheckbox', 'treeitem',
  ]);
  const INTERACTIVE_LINK_BUTTON_SELECTOR = [
    'a',
    '[role="link"]',
    'button',
    '[role="button"]',
    'input[type="button"]',
    'input[type="submit"]',
  ].join(',');
  const isOptionNode = (node) => {
    const role = (node.getAttribute('role') || '').toLowerCase();
    if (OPTION_ROLES.has(role)) return true;
    const cls = String(node.className || '').toLowerCase();
    if (cls.includes('select2-results__option')) return true;
    const tag = (node.tagName || '').toLowerCase();
    if (tag === 'li') {
      try {
        return Boolean(node.closest(
          '[role="listbox"], [role="menu"], .select2-results, .dropdown-menu,'
          + ' [class*="autocomplete"], [class*="suggest"], [class*="dropdown"]'
        ));
      } catch (error) {
        return false;
      }
    }
    return false;
  };
  const overlays = [];
  try {
    for (const node of document.querySelectorAll(OVERLAY_SELECTOR)) {
      if (isVisible(node)) overlays.push(node);
    }
  } catch (error) {
    // ignore
  }
  if (!overlays.length) return null;
  const seen = new Set();
  let best = null;
  let bestScore = -1;
  for (const overlay of overlays) {
    const nodes = [];
    if (overlay.matches) {
      try {
        if (
          overlay.matches(OPTION_SELECTOR)
          || overlay.matches(INTERACTIVE_LINK_BUTTON_SELECTOR)
        ) {
          nodes.push(overlay);
        }
      } catch (error) {
        // ignore
      }
    }
    for (const selector of [
      OPTION_SELECTOR,
      INTERACTIVE_LINK_BUTTON_SELECTOR,
    ]) {
      try {
        for (const node of overlay.querySelectorAll(selector)) {
          nodes.push(node);
        }
      } catch (error) {
        // ignore
      }
    }
    for (const node of nodes) {
      if (seen.has(node)) continue;
      seen.add(node);
      if (!isVisible(node)) continue;
      if (node.disabled) continue;
      if (node.getAttribute('aria-disabled') === 'true') continue;
      if (node.getAttribute('aria-hidden') === 'true') continue;
      const tag = (node.tagName || '').toLowerCase();
      const role = (node.getAttribute('role') || '').toLowerCase();
      const type = (node.getAttribute('type') || '').toLowerCase();
      if (roleHint === 'link') {
        if (!(tag === 'a' || role === 'link')) continue;
      } else if (roleHint === 'button') {
        const isButton = (
          tag === 'button'
          || role === 'button'
          || (tag === 'input' && ['button', 'submit', 'reset'].includes(type))
        );
        if (!isButton) continue;
      } else if (!isOptionNode(node)) {
        continue;
      }
      const texts = [
        normalize(node.innerText || node.textContent || ''),
        normalize(node.getAttribute('aria-label') || ''),
        normalize(node.getAttribute('title') || ''),
      ].filter(Boolean);
      let score = -1;
      if (!targets.length) {
        score = 1;
      } else {
        for (const target of targets) {
          for (const text of texts) {
            if (text === target) {
              score = Math.max(score, 3);
            } else if (text.includes(target) || target.includes(text)) {
              score = Math.max(score, 2);
            }
          }
        }
      }
      if (score < 0) continue;
      if (score > bestScore) {
        best = node;
        bestScore = score;
      }
    }
  }
  return best;
}
"""

# 判断当前是否仍有可见的选项浮层/弹出层。
_HAS_VISIBLE_OPTION_OVERLAY_JS = r"""
() => {
  const isVisible = (el) => {
    if (!el || el.nodeType !== 1 || !el.isConnected) return false;
    let rect = null;
    try {
      rect = el.getBoundingClientRect();
    } catch (error) {
      return false;
    }
    if (!rect || rect.width <= 0 || rect.height <= 0) return false;
    let style = null;
    try {
      style = window.getComputedStyle(el);
    } catch (error) {
      return false;
    }
    if (!style || style.display === 'none') return false;
    if (style.visibility === 'hidden' || style.visibility === 'collapse') {
      return false;
    }
    if (parseFloat(style.opacity || '1') === 0) return false;
    return true;
  };
  const OVERLAY_SELECTOR = [
    '[role="listbox"]',
    '[role="menu"]',
    '[role="dialog"]',
    '[role="alertdialog"]',
    '[aria-modal="true"]',
    '.select2-container--open',
    '.select2-dropdown',
    '.select2-results',
    '.dropdown-menu',
    '[class*="autocomplete"]',
    '[class*="suggest"]',
    '[class*="typeahead"]',
    '[class*="dropdown"]',
    '[class*="popup"]',
    '[id*="autocomplete"]',
    '[id*="suggest"]',
    '[id*="dropdown"]',
    '[id*="popup"]',
  ].join(',');
  try {
    return Array.from(document.querySelectorAll(OVERLAY_SELECTOR)).some(
      (node) => isVisible(node)
    );
  } catch (error) {
    return false;
  }
}
"""

# 在浮层已关闭时读取已体现选中结果的输入框当前值。
_FIND_INPUT_VALUE_MATCHING_OPTION_JS = r"""
(payload) => {
  const data = payload || {};
  const normalize = (value) => String(value || '')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase();
  const rawTexts = Array.isArray(data.texts) ? data.texts : [];
  const targets = rawTexts
    .map(normalize)
    .filter((item) => Boolean(item));
  const isVisible = (el) => {
    if (!el || el.nodeType !== 1 || !el.isConnected) return false;
    let rect = null;
    try {
      rect = el.getBoundingClientRect();
    } catch (error) {
      return false;
    }
    if (!rect || rect.width <= 0 || rect.height <= 0) return false;
    let style = null;
    try {
      style = window.getComputedStyle(el);
    } catch (error) {
      return false;
    }
    if (!style || style.display === 'none') return false;
    if (style.visibility === 'hidden' || style.visibility === 'collapse') {
      return false;
    }
    if (parseFloat(style.opacity || '1') === 0) return false;
    return true;
  };
  const inputs = [];
  const active = document.activeElement;
  if (
    active
    && (
      active.tagName === 'INPUT'
      || active.tagName === 'TEXTAREA'
      || active.isContentEditable
    )
  ) {
    inputs.push(active);
  }
  try {
    for (const node of document.querySelectorAll(
      'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"])'
      + ':not([type="file"]), textarea, [contenteditable="true"]'
    )) {
      if (!inputs.includes(node)) inputs.push(node);
    }
  } catch (error) {
    // ignore
  }
  for (const el of inputs) {
    if (!isVisible(el)) continue;
    if (el.disabled) continue;
    const value = el.isContentEditable
      ? String(el.innerText || el.textContent || '')
      : String(el.value || '');
    const normalized = normalize(value);
    if (!normalized) continue;
    let matched = false;
    if (!targets.length) {
      matched = true;
    } else {
      matched = targets.some(
        (target) => (
          normalized === target
          || normalized.includes(target)
          || target.includes(normalized)
        )
      );
    }
    if (!matched) continue;
    const label = String(
      el.getAttribute('aria-label')
      || el.getAttribute('placeholder')
      || el.getAttribute('name')
      || el.id
      || ''
    ).trim();
    return {
      value: value.trim(),
      label,
      isContentEditable: Boolean(el.isContentEditable),
    };
  }
  return null;
}
"""

# 自定义下拉/组合框内部真实输入框、Select2 搜索框与选项。
_COMPOUND_INPUT_SELECTOR = (
    "input:not([type='hidden']):not([type='checkbox'])"
    ":not([type='radio']):not([type='file']), textarea,"
    " [contenteditable='true']"
)
_OPEN_SELECT2_SEARCH_SELECTOR = (
    ".select2-container--open .select2-search__field,"
    " .select2-dropdown .select2-search__field"
)

_COVERED_FALLBACK_JS = r"""
(el) => {
  const isCheckable = (node) => {
    if (!node) return false;
    const tag = (node.tagName || "").toLowerCase();
    const type = (
      node.getAttribute ? node.getAttribute("type") || "" : ""
    ).toLowerCase();
    if (tag === "input" && (type === "checkbox" || type === "radio")) {
      return true;
    }
    const role = (
      node.getAttribute ? node.getAttribute("role") || "" : ""
    ).toLowerCase();
    return role === "checkbox" || role === "radio" || role === "switch";
  };
  const findLabel = (node) => {
    if (!node) return null;
    let label = null;
    try {
      label = node.closest("label");
    } catch (error) {
      label = null;
    }
    if (label) return label;
    const id = node.getAttribute ? node.getAttribute("id") : "";
    if (id) {
      try {
        label = document.querySelector(
          `label[for="${CSS.escape(id)}"]`
        );
      } catch (error) {
        label = null;
      }
      if (label) return label;
    }
    return null;
  };
  const label = findLabel(el);
  if (label) return label;
  const roleControl = el.closest
    ? el.closest('[role="checkbox"], [role="radio"], [role="switch"]')
    : null;
  if (roleControl) return roleControl;
  if (isCheckable(el)) return el;
  const controls = el.getAttribute
    ? el.getAttribute("aria-controls")
    : "";
  if (controls) {
    const node = document.getElementById(controls);
    if (node && isCheckable(node)) return node;
  }
  const parent = el.parentElement;
  if (parent) {
    const native = parent.querySelector(
      'input[type="checkbox"], input[type="radio"]'
    );
    if (native) return native;
  }
  return null;
}
"""

_INPUT_LIKE_JS = r"""
(el) => {
  const tag = (el.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") {
    return {kind: tag};
  }
  const editable = el.getAttribute
    ? el.getAttribute("contenteditable")
    : null;
  if (
    el.isContentEditable
    || editable === "true"
    || editable === ""
    || editable === "plaintext-only"
  ) {
    return {kind: "contenteditable"};
  }
  return {
    kind: "other",
    role: (el.getAttribute ? el.getAttribute("role") || "" : "")
      .toLowerCase(),
    marker: `${el.className || ""} ${el.id || ""}`.toLowerCase(),
  };
}
"""

_EDITABLE_TARGET_JS = r"""
(el) => {
  if (!el || el.nodeType !== 1) return null;
  const tag = (el.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") {
    return null;
  }
  const isEditableNode = (node) => {
    if (!node || node.nodeType !== 1 || !node.getAttribute) return false;
    const attr = node.getAttribute("contenteditable");
    if (attr === null) return false;
    const value = String(attr).trim().toLowerCase();
    return value === "" || value === "true" || value === "plaintext-only";
  };
  let current = el;
  while (current && current.nodeType === 1) {
    if (isEditableNode(current)) return current;
    current = current.parentElement;
  }
  const doc = el.ownerDocument;
  if (!doc) return null;
  if (String(doc.designMode || "").toLowerCase() === "on") {
    return doc.body || doc.documentElement;
  }
  const body = doc.body;
  if (body) {
    if (isEditableNode(body)) return body;
    let ancestor = body.parentElement;
    while (ancestor && ancestor.nodeType === 1) {
      if (isEditableNode(ancestor)) return ancestor;
      ancestor = ancestor.parentElement;
    }
  }
  return null;
}
"""

_READ_VALUE_FALLBACK_JS = r"""
(el) => {
  const text = String(el.innerText || el.textContent || "")
    .replace(/\s+/g, " ")
    .trim();
  if (text) return text;
  const inner = el.querySelector
    ? el.querySelector("input, textarea")
    : null;
  if (inner && typeof inner.value === "string" && inner.value) {
    return String(inner.value);
  }
  if (typeof el.value === "string" && el.value) {
    return String(el.value);
  }
  const attrs = [
    "aria-valuetext",
    "aria-valuenow",
    "data-value",
    "aria-label",
    "title",
    "aria-checked",
  ];
  for (const attr of attrs) {
    const value = el.getAttribute ? el.getAttribute(attr) : null;
    if (value !== null && value !== "") return String(value);
  }
  return "";
}
"""

_FIND_DATE_CELL_BY_DAY_JS = r"""
({value, year, month, day, trigger}) => {
  const isVisible = (el) => {
    if (!el || !(el instanceof Element)) return false;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return false;
    const style = window.getComputedStyle(el);
    return (
      style.display !== 'none'
      && style.visibility !== 'hidden'
      && style.visibility !== 'collapse'
      && style.pointerEvents !== 'none'
    );
  };
  const isDisabled = (el) => {
    if (el.disabled) return true;
    if (el.getAttribute('aria-disabled') === 'true') return true;
    const cls = String(el.className || '').toLowerCase();
    return /(^|[\s_-])(disabled|is-disabled|forbidden)([\s_-]|$)/.test(cls);
  };
  const norm = (text) => String(text || '').replace(/\s+/g, '').trim();
  const dayNoPad = String(day);
  const dayPad = dayNoPad.padStart(2, '0');
  const monthNoPad = String(month);
  const monthPad = monthNoPad.padStart(2, '0');
  const targetTexts = new Set([
    dayNoPad,
    dayPad,
    `${dayNoPad}日`,
    `${dayPad}日`,
    `${dayNoPad}号`,
    `${dayPad}号`,
    `${monthNoPad}月${dayNoPad}日`,
    `${monthPad}月${dayPad}日`,
    `${monthNoPad}月${dayNoPad}号`,
    `${monthPad}月${dayPad}号`,
    `${monthNoPad}/${dayNoPad}`,
    `${monthPad}/${dayPad}`,
    `${year}年${monthNoPad}月${dayNoPad}日`,
    `${year}年${monthPad}月${dayPad}日`,
    `${year}-${monthPad}-${dayPad}`,
    `${year}/${monthPad}/${dayPad}`,
    value,
  ]);
  const candidateSelector = [
    '[role="gridcell"]',
    '[role="button"]',
    'button',
    'td',
    '[data-day]',
    '[class*="day"]',
    '[class*="date"]',
    '[class*="calendar"] li',
    '[class*="picker"] li',
    'li',
  ].join(',');
  const containerSelector = [
    '[role="grid"]',
    '[role="dialog"]',
    '[class*="calendar"]',
    '[class*="datepicker"]',
    '[class*="date-picker"]',
    '[class*="date-panel"]',
    '[class*="picker"]',
  ].join(',');
  const isTriggerRelated = (el) => {
    if (!trigger) return false;
    try {
      return el === trigger || trigger.contains(el);
    } catch (error) {
      return false;
    }
  };
  const collect = (roots) => {
    const found = [];
    const seen = new Set();
    for (const root of roots) {
      for (const el of Array.from(root.querySelectorAll(candidateSelector))) {
        if (seen.has(el) || isTriggerRelated(el)) continue;
        seen.add(el);
        if (!isVisible(el) || isDisabled(el)) continue;
        const role = String(el.getAttribute('role') || '').toLowerCase();
        if (role === 'combobox' || el.getAttribute('aria-haspopup')) continue;
        const cls = String(el.className || '').toLowerCase();
        if (/(header|month|year|weekday|week-name|caption|title|prev|next|nav)/.test(cls)) continue;
        const dataDate = el.getAttribute('data-date') || el.getAttribute('data-value') || '';
        if (dataDate && dataDate !== value) continue;
        const text = norm(el.innerText || el.textContent || '');
        if (!text) continue;
        let matched = targetTexts.has(text);
        if (!matched) {
          const suffixes = [
            `${monthNoPad}月${dayNoPad}日`,
            `${monthPad}月${dayPad}日`,
            `${monthNoPad}月${dayNoPad}号`,
            `${monthPad}月${dayPad}号`,
          ];
          matched = suffixes.some((suffix) => text.endsWith(suffix))
            && !/\d+\s*[-~至]\s*\d+/.test(text);
        }
        if (!matched) continue;
        let score = 0;
        if (role === 'gridcell') score += 6;
        else if (role === 'button') score += 5;
        else if (role === 'option') score += 4;
        if (el.tagName === 'BUTTON' || el.tagName === 'TD') score += 2;
        else if (el.tagName === 'A') score += 1;
        if (/day|date/.test(cls)) score += 1;
        found.push({el, score});
      }
    }
    found.sort((left, right) => right.score - left.score);
    return found;
  };
  const panels = Array.from(document.querySelectorAll(containerSelector))
    .filter((el) => isVisible(el) && !isTriggerRelated(el));
  const fromPanels = panels.length ? collect(panels) : [];
  const matched = fromPanels.length ? fromPanels : collect([document]);
  return matched.length ? matched[0].el : null;
}
"""

_HIGHLIGHT_JS = """
({x, y, width, height}) => {
  const existing = document.getElementById('__artemis_web_highlight__');
  if (existing) existing.remove();
  const box = document.createElement('div');
  box.id = '__artemis_web_highlight__';
  Object.assign(box.style, {
    position: 'fixed',
    left: `${x}px`,
    top: `${y}px`,
    width: `${width}px`,
    height: `${height}px`,
    border: '3px solid #ff2d55',
    borderRadius: '3px',
    boxShadow: '0 0 0 2px rgba(255, 45, 85, 0.35)',
    pointerEvents: 'none',
    zIndex: '2147483647',
    boxSizing: 'border-box',
  });
  document.body.appendChild(box);
}
"""

_CLEAR_HIGHLIGHT_JS = """
() => {
  const existing = document.getElementById('__artemis_web_highlight__');
  if (existing) existing.remove();
}
"""

_FIND_CAPTCHA_IMAGE_JS = """
(input) => {
  const isVisible = (element) => {
    const rect = element.getBoundingClientRect();
    if (rect.width < 20 || rect.height < 10) return false;
    const style = window.getComputedStyle(element);
    return style.display !== 'none' && style.visibility !== 'hidden';
  };
  const container =
    input.closest('form') || input.parentElement || document.body;
  const images = Array.from(container.querySelectorAll('img')).filter(
    isVisible
  );
  if (!images.length) return null;
  const inputRect = input.getBoundingClientRect();
  images.sort((first, second) => {
    const firstRect = first.getBoundingClientRect();
    const secondRect = second.getBoundingClientRect();
    const firstDistance = Math.abs(firstRect.top - inputRect.top)
      + Math.abs(firstRect.left - inputRect.right);
    const secondDistance = Math.abs(secondRect.top - inputRect.top)
      + Math.abs(secondRect.left - inputRect.right);
    return firstDistance - secondDistance;
  });
  const target = images[0];
  const segments = [];
  let current = target;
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
  return '/' + segments.join('/');
}
"""

_TABLE_TEXT_JS = """
() => {
  const isVisible = (element) => {
    if (!element) return false;
    const rect = element.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return false;
    const style = window.getComputedStyle(element);
    return style.display !== 'none' && style.visibility !== 'hidden';
  };
  const tables = Array.from(
    document.querySelectorAll('table, [role="table"], [role="grid"]')
  ).filter(isVisible);
  const lines = [];
  for (const table of tables) {
    const rows = table.querySelectorAll(
      'tr, [role="row"], [class*="table-row"]'
    );
    for (const row of rows) {
      const cells = row.querySelectorAll(
        'th, td, [role="cell"], [role="gridcell"],'
        + ' [role="columnheader"],'
        + ' [class*="table-cell"]'
      );
      const texts = Array.from(cells)
        .map((cell) => (cell.innerText || '').replace(/\\s+/g, ' ').trim())
        .filter(Boolean);
      if (texts.length) lines.push(texts.join(' | '));
    }
  }
  return lines.join('\\n');
}
"""

_DISMISS_OVERLAYS_JS = """
async ({maxCount}) => {
  const overlaySelector = '[role="dialog"],[aria-modal="true"],'
    + '[class*="modal"],[class*="dialog"],[class*="overlay"],'
    + '[class*="popup"],[class*="mask"]';
  const closeSelectors = [
    '[aria-label*="关闭"]',
    '[aria-label*="close"]',
    '[aria-label*="Close"]',
    'button[class*="close"]',
    '[class*="close"]',
    '[class*="Close"]',
  ];
  const isVisible = (element) => {
    const rect = element.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return false;
    const style = window.getComputedStyle(element);
    return style.display !== 'none' && style.visibility !== 'hidden';
  };
  const hasForm = (element) =>
    Boolean(element.querySelector(
      'input,textarea,select,[contenteditable="true"]'
    ));
  const results = [];
  const seen = new Set();
  for (let index = 0; index < maxCount; index += 1) {
    const candidates = Array.from(
      document.querySelectorAll(overlaySelector)
    ).filter(
      (element) =>
        isVisible(element) && !hasForm(element) && !seen.has(element)
    );
    let clicked = false;
    for (const overlay of candidates) {
      let closeElement = null;
      for (const selector of closeSelectors) {
        try {
          closeElement = overlay.querySelector(selector);
        } catch (error) {
          closeElement = null;
        }
        if (closeElement && isVisible(closeElement)) break;
      }
      if (!closeElement) continue;
      if (closeElement.tagName.toLowerCase() === 'a') continue;
      const text = String(overlay.innerText || '')
        .replace(/\\s+/g, ' ')
        .trim()
        .slice(0, 80);
      seen.add(overlay);
      closeElement.click();
      results.push({
        text,
        className: String(overlay.className || '').slice(0, 60),
      });
      clicked = true;
      await new Promise((resolve) => setTimeout(resolve, 180));
      break;
    }
    if (!clicked) break;
  }
  return results;
}
"""


def _sanitize_filename(name: str, *, default: str = "download") -> str:
    """清洗下载文件名：去除路径分隔符、``..`` 与控制字符。

    :param name: 原始文件名（可能来自页面建议名或模型输入）。
    :param default: 清洗后为空时的兜底文件名。
    :return: 可安全拼接在下载目录下的文件名。
    """
    cleaned = "".join(
        character
        for character in str(name or "")
        if ord(character) >= 32 and ord(character) != 127
    )
    cleaned = cleaned.replace("/", "").replace("\\", "")
    while ".." in cleaned:
        cleaned = cleaned.replace("..", "")
    cleaned = cleaned.strip().strip(".").strip()
    if not cleaned:
        cleaned = default
    if len(cleaned) > 200:
        suffix = Path(cleaned).suffix[:20]
        cleaned = cleaned[: 200 - len(suffix)] + suffix
    return cleaned


def _unique_download_path(directory: Path, filename: str) -> Path:
    """生成不覆盖已有文件的下载目标路径。

    :param directory: 下载目录。
    :param filename: 已清洗的文件名。
    :return: 唯一目标路径。
    """
    target = directory / filename
    if not target.exists():
        return target
    stem = target.stem
    suffix = target.suffix
    index = 1
    while True:
        candidate = directory / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def _match_url_pattern(pattern: str, url: str) -> bool:
    """匹配 URL：支持子串与简单 ``*`` 通配符。

    :param pattern: URL 子串或含 ``*`` 的通配模式。
    :param url: 待匹配的完整 URL。
    :return: 是否匹配。
    """
    if not pattern:
        return False
    if "*" in pattern:
        regex = ".*".join(
            re.escape(part) for part in pattern.split("*")
        )
        return re.search(regex, url) is not None
    return pattern in url


_DATE_FORMAT_TOKEN_PATTERN = re.compile(
    r"(?<![A-Za-z])(yyyy|yy|mm|m|dd|d)"
    r"(\s*[/\-.]\s*|年|月|日)"
    r"(yyyy|yy|mm|m|dd|d)"
    r"(\s*[/\-.]\s*|年|月|日)"
    r"(yyyy|yy|mm|m|dd|d)(?![A-Za-z])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _DateFormatSpec:
    """从输入框属性中解析出的日期格式。"""

    tokens: tuple[str, str, str]
    separators: tuple[str, str]

    def format(self, *, year: int, month: int, day: int) -> str:
        """把年月日按解析出的格式拼接为字符串。

        :param year: 四位年份。
        :param month: 月份（1-12）。
        :param day: 日期（1-31）。
        :return: 按目标格式写入的日期文本。
        """
        values = {"y": year, "m": month, "d": day}
        parts: list[str] = []
        for index, token in enumerate(self.tokens):
            value = values[token[0]]
            if token[0] == "y":
                if token == "yy":
                    parts.append(f"{value % 100:02d}")
                else:
                    parts.append(f"{value:04d}")
            elif len(token) == 2:
                parts.append(f"{value:02d}")
            else:
                parts.append(str(value))
            if index < len(self.separators):
                parts.append(self.separators[index])
        text = "".join(parts)
        if self.separators == ("年", "月"):
            text += "日"
        return text


def _extract_date_format_specs(
    attributes: dict[str, Any],
) -> list[_DateFormatSpec]:
    """从输入框属性字符串中提取候选日期格式（保持属性优先级）。

    :param attributes: 输入框属性字典（placeholder/pattern/onchange 等）。
    :return: 去重后的日期格式候选列表；无法识别时为空列表。
    """
    priority_keys = (
        "onchange",
        "oninput",
        "onblur",
        "pattern",
        "placeholder",
        "aria-label",
        "title",
    )
    specs: list[_DateFormatSpec] = []
    seen: set[tuple[tuple[str, str, str], tuple[str, str]]] = set()
    for key in priority_keys:
        raw = str(attributes.get(key) or "")
        if not raw:
            continue
        for match in _DATE_FORMAT_TOKEN_PATTERN.finditer(raw):
            tokens = (
                match.group(1).lower(),
                match.group(3).lower(),
                match.group(5).lower(),
            )
            if len({token[0] for token in tokens}) != 3:
                continue
            if {token[0] for token in tokens} != {"y", "m", "d"}:
                continue
            separators = (
                match.group(2).strip(),
                match.group(4).strip(),
            )
            key_tuple = (tokens, separators)
            if key_tuple in seen:
                continue
            seen.add(key_tuple)
            specs.append(
                _DateFormatSpec(tokens=tokens, separators=separators)
            )
    return specs


class _HandleLocator:
    """把元素句柄适配为驱动内部常用的 Locator 子集。"""

    def __init__(self, handle: ElementHandle) -> None:
        self._handle = handle

    async def fill(
        self,
        value: str,
        *,
        timeout: float | None = None,
    ) -> None:
        """填写输入框值。"""
        kwargs: dict[str, Any] = {}
        if timeout is not None:
            kwargs["timeout"] = timeout
        await self._handle.fill(value, **kwargs)

    async def press_sequentially(
        self,
        text: str,
        *,
        delay: int = 0,
        timeout: float | None = None,
    ) -> None:
        """逐字输入文本。"""
        del timeout
        await self._handle.type(text, delay=delay)

    async def press(self, key: str, *, timeout: float | None = None) -> None:
        """按下键盘按键。"""
        del timeout
        await self._handle.press(key)

    async def wait_for(
        self,
        *,
        state: str = "visible",
        timeout: float | None = None,
    ) -> None:
        """等待元素进入指定状态。"""
        await self._handle.wait_for_element_state(state, timeout=timeout)

    async def element_handle(
        self,
        *,
        timeout: float | None = None,
    ) -> ElementHandle:
        """返回底层元素句柄。"""
        del timeout
        return self._handle

    async def dispose(self) -> None:
        """释放底层句柄。"""
        await self._handle.dispose()

    def __getattr__(self, name: str) -> Any:
        """委托其余方法到 ElementHandle。"""
        return getattr(self._handle, name)


class PlaywrightDriver(BaseWebDriver):
    """Playwright 异步驱动。"""

    def __init__(
        self,
        *,
        engine: str = DEFAULT_BROWSER_ENGINE,
        headless: bool = DEFAULT_BROWSER_HEADLESS,
        timeout_ms: int = DEFAULT_BROWSER_TIMEOUT_MS,
        viewport_width: int = DEFAULT_VIEWPORT_WIDTH,
        viewport_height: int = DEFAULT_VIEWPORT_HEIGHT,
        trace_dir: Path | None = None,
        video_dir: Path | None = None,
        action_timeout_ms: int = DEFAULT_INPUT_ACTION_TIMEOUT_MS,
        storage_state: Path | str | None = None,
        save_storage_state: Path | str | None = None,
        download_dir: Path | None = None,
        response_buffer_size: int = DEFAULT_RESPONSE_BUFFER_SIZE,
    ) -> None:
        self._engine = engine
        self._headless = headless
        self._timeout_ms = timeout_ms
        self._action_timeout_ms = action_timeout_ms
        self._viewport_width = viewport_width
        self._viewport_height = viewport_height
        self._trace_dir = trace_dir
        self._video_dir = video_dir
        self._storage_state = (
            Path(storage_state) if storage_state is not None else None
        )
        self._save_storage_state = (
            Path(save_storage_state)
            if save_storage_state is not None
            else None
        )
        if download_dir is not None:
            self._download_dir = Path(download_dir)
        elif trace_dir is not None:
            trace_path = Path(trace_dir)
            task_root = (
                trace_path.parent
                if trace_path.name == "playwright"
                else trace_path
            )
            self._download_dir = task_root / "downloads"
        else:
            self._download_dir = None
        self._downloads: list[dict] = []
        self._network_records: deque[dict] = deque(
            maxlen=max(1, int(response_buffer_size))
        )
        self._observed_pages: set[int] = set()
        self._custom_js_extractor: CustomJsExtractor | None = None
        if settings.ARTEMIS_WEB_CUSTOM_JS_ENABLED:
            custom_js_path = (
                Path(settings.ARTEMIS_WEB_CUSTOM_JS_DIR)
                / CUSTOM_JS_FILENAME
            )
            if not custom_js_path.is_file():
                raise CustomJsConfigError(
                    f"自定义 JS 文件不存在：{custom_js_path}"
                )
            self._custom_js_extractor = CustomJsExtractor(
                js_source=custom_js_path.read_text(encoding="utf-8"),
                empty_timeout_seconds=(
                    settings.ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS
                ),
                max_frames=settings.ARTEMIS_WEB_MAX_FRAMES,
                max_frame_depth=settings.ARTEMIS_WEB_MAX_FRAME_DEPTH,
            )
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._is_tracing = False
        self._ref_counter = 0
        self._last_resolution_strategy: str | None = None
        self._last_refs: list[ElementDescriptor] = []
        self._hidden_refs: list[ElementDescriptor] = []
        self._last_snapshot_url: str = ""
        self._dialog_messages: list[str] = []
        self._dialog_events: list[dict] = []
        self._pending_dialog_text: str | None = None
        self._pending_dialog_action: str = "accept"
        self._alert_extractor = AlertExtractor()
        self._last_alerts: list[AlertDescriptor] = []
        self._page_switch_token = 0
        self._page_switch_tasks: set[asyncio.Task[None]] = set()
        self._page_switch_task_pages: dict[asyncio.Task[None], Page] = {}
        self._pending_switch_page: Page | None = None
        self._pending_switch_page_id: int | None = None
        # 新页面 -> opener 映射，用于弹窗自行关闭后切回原页面。
        self._page_openers: dict[int, Page] = {}
        self._closed_pages: set[int] = set()
        self._is_closing = False
        self._page_videos: list[tuple[Page, Any]] = []
        self._highlight_frame: Frame | None = None
        self._last_feedback_ms = 0
        self._clipboard_permissions: dict[str, set[str]] = {}
        self._last_failure_scene: dict[str, Any] = {}
        self._covered_counts: dict[str, int] = {}

    @classmethod
    def from_page(cls, page: Page) -> "PlaywrightDriver":
        """用已有页面构造轻量驱动，主要用于测试。"""
        driver = cls()
        driver._page = page
        driver._context = page.context
        driver._browser = page.context.browser
        driver._attach_page_listeners(page)
        return driver

    @property
    def page(self) -> Page:
        """返回当前活动页面；当前页已关闭时自动回退到可用页面。"""
        if self._page is None:
            fallback = self._pick_fallback_page()
            if fallback is not None:
                self._page = fallback
                return fallback
            if self._context is not None:
                raise RuntimeError("所有页面均已关闭，没有可用页面")
            raise RuntimeError("浏览器尚未启动，请先调用 launch()")
        if self._is_page_closed(self._page):
            closed = self._page
            opener = self._page_openers.pop(id(closed), None)
            fallback = self._pick_fallback_page(
                preferred=opener,
                exclude=closed,
            )
            self._page = fallback
            if fallback is None:
                raise RuntimeError("当前页面已关闭，且没有其他可用页面")
            logger.info(
                "当前活动页面已关闭，自动回退到可用页面：{}",
                self._safe_page_url(fallback),
            )
        return self._page

    def _is_page_closed(self, page: Page | None) -> bool:
        """安全判断页面是否已关闭（兼容测试假页面）。"""
        if page is None:
            return True
        try:
            checker = getattr(page, "is_closed", None)
            if callable(checker):
                return bool(checker())
        except Exception:  # noqa: BLE001
            return True
        return False

    def _safe_page_url(self, page: Page | None) -> str:
        """安全读取页面 URL，页面关闭后返回空字符串。"""
        if page is None:
            return ""
        try:
            return str(page.url or "")
        except Exception:  # noqa: BLE001
            return ""

    def _pick_fallback_page(
        self,
        *,
        preferred: Page | None = None,
        exclude: Page | None = None,
    ) -> Page | None:
        """选择可回退的活动页面：优先 opener，其次最近未关闭的页面。"""
        if (
            preferred is not None
            and preferred is not exclude
            and not self._is_page_closed(preferred)
        ):
            return preferred
        context = self._context
        if context is None:
            return None
        try:
            pages = list(getattr(context, "pages", []) or [])
        except Exception:  # noqa: BLE001
            pages = []
        for candidate in reversed(pages):
            if candidate is exclude:
                continue
            if not self._is_page_closed(candidate):
                return candidate
        return None

    def _is_page_closed_error(self, error: BaseException) -> bool:
        """判断异常是否由页面/目标关闭竞态导致。"""
        message = str(error).lower()
        markers = (
            "target closed",
            "target page, context or browser has been closed",
            "page has been closed",
            "browser has been closed",
            "context has been closed",
        )
        return any(marker in message for marker in markers)

    def _recover_page_after_close(self) -> bool:
        """当前页已关闭时自动切换到 opener 或最近可用页面。"""
        closed = self._page
        if closed is None:
            fallback = self._pick_fallback_page()
            if fallback is None:
                return False
            self._page = fallback
            return True
        if not self._is_page_closed(closed):
            return False
        opener = self._page_openers.pop(id(closed), None)
        fallback = self._pick_fallback_page(
            preferred=opener,
            exclude=closed,
        )
        self._page = fallback
        if fallback is None:
            return False
        logger.info(
            "当前活动页面已关闭，已回退到可用页面：{}",
            self._safe_page_url(fallback),
        )
        return True

    @property
    def context(self) -> BrowserContext:
        """返回当前浏览器上下文。"""
        if self._context is None:
            raise RuntimeError("浏览器尚未启动，请先调用 launch()")
        return self._context

    @property
    def current_url(self) -> str:
        """返回当前页面 URL。"""
        return self.page.url

    @property
    def is_headless(self) -> bool:
        """当前浏览器是否无头运行。"""
        return self._headless

    @property
    def is_highlight_enabled(self) -> bool:
        """是否在操作元素上绘制红框标记。"""
        return settings.ARTEMIS_WEB_HIGHLIGHT_TARGET

    @property
    def last_feedback_ms(self) -> int:
        """最近一次反馈等待耗时（毫秒）。"""
        return self._last_feedback_ms

    def reset_feedback_timer(self) -> None:
        """重置反馈等待计时，避免把上一步耗时带入当前步骤。"""
        self._last_feedback_ms = 0

    @property
    def last_resolution_strategy(self) -> str | None:
        """最近一次元素解析命中的定位策略。"""
        return self._last_resolution_strategy

    @property
    def dialog_messages(self) -> list[str]:
        """已自动处理的弹窗消息。"""
        return list(self._dialog_messages)

    @property
    def dialog_events(self) -> list[dict]:
        """已处理的对话框类型与消息。"""
        return [dict(event) for event in self._dialog_events]

    @property
    def downloads(self) -> list[dict]:
        """本次任务的下载记录。"""
        return [dict(item) for item in self._downloads]

    @property
    def responses(self) -> list[dict]:
        """最近网络响应记录（环形缓冲区内的副本）。"""
        return [dict(item) for item in self._network_records]

    @property
    def viewport_size(self) -> dict[str, int]:
        """驱动记录的最新视口尺寸。"""
        return {
            "width": self._viewport_width,
            "height": self._viewport_height,
        }

    @property
    def last_alerts(self) -> list[AlertDescriptor]:
        """最近一次提取/反馈等待得到的页面提示。"""
        return list(self._last_alerts)

    def clear_last_alerts(self) -> None:
        """清空最近提示，避免跨动作复用。"""
        self._last_alerts = []

    async def get_alerts(
        self,
        *,
        page: Page | None = None,
    ) -> list[AlertDescriptor]:
        """提取页面可见提示。

        :param page: 指定页面；默认使用当前活动页面。
        :return: 提示列表。
        """
        target = page or self.page
        alerts = await self._alert_extractor.extract(target)
        self._last_alerts = alerts
        return alerts

    async def wait_for_feedback(
        self,
        *,
        before_url: str,
        timeout_ms: int,
        early_exit_on_dom_change: bool = False,
        before_signature: str | None = None,
    ) -> list[AlertDescriptor]:
        """等待导航、可见提示或 DOM 变化。

        :param before_url: 动作前的 URL。
        :param timeout_ms: 最长等待毫秒数。
        :param early_exit_on_dom_change: DOM 变化时是否提前结束（普通点击）。
        :param before_signature: 动作前的 DOM 签名；缺省时在调用时采样。
        :return: 出现提示时返回提示列表；导航/变化/超时返回空列表。
        """
        started = time.monotonic()
        try:
            deadline = started + timeout_ms / 1000
            if early_exit_on_dom_change:
                baseline = (
                    before_signature
                    if before_signature is not None
                    else await self._quick_dom_signature()
                )
            else:
                baseline = None
            while True:
                alerts = await self.get_alerts()
                if alerts:
                    return alerts
                if self.page.url != before_url:
                    self._last_alerts = []
                    return []
                if (
                    baseline is not None
                    and await self._quick_dom_signature() != baseline
                ):
                    return []
                if time.monotonic() >= deadline:
                    return []
                await asyncio.sleep(0.15)
        finally:
            self._last_feedback_ms = int(
                (time.monotonic() - started) * 1000
            )

    async def _quick_dom_signature(self) -> str:
        """返回轻量 DOM 签名，用于判断点击后页面是否发生变化。"""
        try:
            return str(
                await self.page.evaluate(
                    "() => `${document.querySelectorAll('*').length}:"
                    "${document.body ? document.body.textContent.length : 0}`"
                )
            )
        except Exception:  # noqa: BLE001
            return ""

    async def _scroll_signature(self, page: Page) -> str:
        """返回页面与各 frame 滚动容器的滚动位置签名。"""
        try:
            frames = list(page.frames)
        except Exception:  # noqa: BLE001
            return ""
        parts: list[str] = []
        for frame_index, frame in enumerate(frames):
            try:
                value = await frame.evaluate(_SCROLL_SIGNATURE_JS)
            except Exception:  # noqa: BLE001
                continue
            if value:
                parts.append(f"f{frame_index}:{value}")
        return "|".join(parts)

    async def launch(self) -> None:
        """启动浏览器并创建上下文。"""
        if (
            self._storage_state is not None
            and not self._storage_state.is_file()
        ):
            raise FileNotFoundError(
                f"storage_state 文件不存在：{self._storage_state}"
            )
        self._playwright = await async_playwright().start()
        browser_type = getattr(self._playwright, self._engine)
        self._browser = await browser_type.launch(headless=self._headless)

        context_options: dict[str, Any] = {
            "viewport": {
                "width": self._viewport_width,
                "height": self._viewport_height,
            }
        }
        if self._storage_state is not None:
            context_options["storage_state"] = str(self._storage_state)
        if self._video_dir is not None:
            self._video_dir.mkdir(parents=True, exist_ok=True)
            context_options["record_video_dir"] = str(self._video_dir)

        self._context = await self._browser.new_context(**context_options)
        self._page = await self._context.new_page()
        self._page.set_default_timeout(self._timeout_ms)
        self._remember_page_video(self._page)
        self._context.on("page", self._on_new_page)
        self._attach_page_listeners(self._page)

        if self._trace_dir is not None:
            await self.start_trace()

    def _attach_page_listeners(self, page: Page) -> None:
        """为页面挂载对话框、网络与关闭监听，避免重复挂载。"""
        page_key = id(page)
        if page_key in self._observed_pages:
            return
        self._observed_pages.add(page_key)
        page.on("dialog", self._on_dialog)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_request_failed)
        page.on("close", self._on_page_close)

    def _on_response(self, response) -> None:
        """记录页面响应到有上限的环形缓冲区。"""
        try:
            request = response.request
            record = {
                "url": response.url,
                "method": request.method,
                "status": response.status,
                "ok": response.ok,
                "resource_type": request.resource_type,
                "failure": None,
                "timestamp": time.time(),
            }
        except Exception as error:  # noqa: BLE001
            logger.debug("记录网络响应失败：{}", error)
            return
        self._network_records.append(record)

    def _on_request_failed(self, request) -> None:
        """记录失败的请求（无状态码）。"""
        try:
            failure = request.failure
        except Exception:  # noqa: BLE001
            failure = None
        try:
            record = {
                "url": request.url,
                "method": request.method,
                "status": None,
                "ok": False,
                "resource_type": request.resource_type,
                "failure": failure,
                "timestamp": time.time(),
            }
        except Exception as error:  # noqa: BLE001
            logger.debug("记录失败请求异常：{}", error)
            return
        self._network_records.append(record)

    def _on_new_page(self, page: Page) -> None:
        """新标签页出现后，等待其加载完成再切换。

        新页刚创建时文档为空，立刻切换会让紧接着的页面快照
        抽到空元素；因此这里先等 ``load`` 事件与一小段渲染时间。
        关闭 ``ARTEMIS_WEB_AUTO_SWITCH_NEW_PAGE`` 时只登记新页不切换。
        """
        self._attach_page_listeners(page)
        self._remember_page_video(page)
        self._remember_page_opener(page)
        if not settings.ARTEMIS_WEB_AUTO_SWITCH_NEW_PAGE:
            logger.info("新标签页未自动切换（开关关闭）：{}", self._safe_page_url(page))
            return
        self._page_switch_token += 1
        token = self._page_switch_token
        self._pending_switch_page = page
        self._pending_switch_page_id = id(page)
        task = asyncio.create_task(
            self._switch_to_new_page(page=page, token=token)
        )
        self._page_switch_tasks.add(task)
        self._page_switch_task_pages[task] = page
        task.add_done_callback(self._on_page_switch_task_done)

    def _remember_page_opener(self, page: Page) -> None:
        """记录新页面与当前活跃页面的 opener 关系。"""
        active = self._page
        if (
            active is not None
            and active is not page
            and not self._is_page_closed(active)
        ):
            self._page_openers.setdefault(id(page), active)

    def _on_page_switch_task_done(
        self,
        task: asyncio.Task[None],
    ) -> None:
        """清理已完成的切换任务记录。"""
        self._page_switch_tasks.discard(task)
        page = self._page_switch_task_pages.pop(task, None)
        if page is not None and self._pending_switch_page is page:
            self._pending_switch_page = None
            self._pending_switch_page_id = None
        if task.cancelled():
            return
        try:
            task.exception()
        except Exception:  # noqa: BLE001
            pass

    def _on_page_close(self, page: Page) -> None:
        """页面关闭时更新关系记录，并在活动页关闭时回退到可用页面。"""
        page_id = id(page)
        if page_id in self._closed_pages:
            return
        self._closed_pages.add(page_id)
        opener = self._page_openers.pop(page_id, None)
        if self._is_closing:
            if self._page is page:
                self._page = None
            return
        # 作废并取消针对该页的待执行自动切换任务。
        if self._pending_switch_page is page or self._pending_switch_page_id == page_id:
            self._page_switch_token += 1
            self._pending_switch_page = None
            self._pending_switch_page_id = None
        for task, target in list(self._page_switch_task_pages.items()):
            if target is page:
                self._page_switch_task_pages.pop(task, None)
                self._page_switch_tasks.discard(task)
                task.cancel()
        if self._page is not page:
            logger.debug(
                "非活动页面已关闭，不影响当前页：{}",
                self._safe_page_url(page),
            )
            return
        fallback = self._pick_fallback_page(
            preferred=opener,
            exclude=page,
        )
        self._page = fallback
        if fallback is not None:
            logger.info(
                "当前活动页面已关闭，已切换到可用页面：{}",
                self._safe_page_url(fallback),
            )
        else:
            logger.warning("所有页面均已关闭，当前没有可用活动页面")

    async def _switch_to_new_page(self, *, page: Page, token: int) -> None:
        """等待新标签页加载完成后切换为当前页。

        :param page: 新创建的标签页。
        :param token: 切换序号，只有最新一次切换才生效。
        """
        try:
            opener = await page.opener()
        except Exception:  # noqa: BLE001
            opener = None
        if (
            opener is not None
            and opener is not page
            and not self._is_page_closed(opener)
        ):
            self._page_openers[id(page)] = opener
        try:
            await page.wait_for_load_state(
                "load",
                timeout=DEFAULT_NEW_PAGE_LOAD_TIMEOUT_MS,
            )
        except Exception as error:  # noqa: BLE001
            logger.warning(
                "新标签页等待 load 超时，仍尝试切换：{}，原因：{}",
                self._safe_page_url(page),
                error,
            )
        if self._is_page_closed(page) or id(page) in self._closed_pages:
            return
        await asyncio.sleep(DEFAULT_NEW_PAGE_SETTLE_MS / 1000)
        if self._is_page_closed(page) or id(page) in self._closed_pages:
            return
        if token != self._page_switch_token:
            return
        self._page = page
        logger.info("已切换到新标签页：{}", self._safe_page_url(page))

    def _remember_page_video(self, page: Page) -> None:
        """记录页面与其录屏对象，供关闭时生成录屏清单。"""
        if any(existing is page for existing, _ in self._page_videos):
            return
        try:
            video = page.video
        except Exception:  # noqa: BLE001
            video = None
        if video is not None:
            self._page_videos.append((page, video))

    async def _write_video_manifest(
        self,
        *,
        page_urls: dict[int, str] | None = None,
        active_page_id: int | None = None,
        is_context_closed: bool = True,
    ) -> None:
        """写入录屏清单，标记当前活动页面对应的录屏。

        Playwright 为每个标签页单独录制视频；报告需要知道哪一个是
        当前活动页，否则多标签页任务会展示最早（通常是旧页面）的录屏。
        关闭上下文前先缓存页面 URL，避免上下文关闭后无法读取。

        上下文关闭失败/超时或录屏文件缺失、为空时不写入可播放条目，
        并记录 warning，避免报告引用未完成或空的录屏文件。
        """
        if self._video_dir is None or not self._page_videos:
            return
        if not is_context_closed:
            logger.warning(
                "浏览器上下文未正常关闭，录屏可能未完成封装，已跳过写入录屏清单"
            )
            return
        entries: list[dict] = []
        urls = page_urls or {}
        for page, video in self._page_videos:
            try:
                path = Path(await video.path())
            except Exception as error:  # noqa: BLE001
                logger.warning(
                    "读取录屏路径失败，已跳过该条录屏：{}",
                    error,
                )
                continue
            video_parent = self._video_dir.parent.resolve()
            try:
                relative = path.resolve().relative_to(video_parent)
            except ValueError:
                relative = Path(path.name)
            if page_urls is not None:
                url = urls.get(id(video), "")
            else:
                try:
                    url = page.url
                except Exception:  # noqa: BLE001
                    url = ""
            try:
                size = path.stat().st_size if path.is_file() else 0
            except OSError:
                size = 0
            if size <= 0:
                logger.warning(
                    "录屏文件缺失或为空，已跳过写入清单：path={}, url={}",
                    path,
                    url,
                )
                continue
            if active_page_id is not None:
                is_active = id(page) == active_page_id
            else:
                is_active = page is self._page
            entries.append(
                {
                    "file": str(relative).replace("\\", "/"),
                    "url": url,
                    "is_active": is_active,
                }
            )
        if not entries:
            return
        manifest = self._video_dir.parent / "videos.json"
        try:
            manifest.write_text(
                json.dumps(
                    {"videos": entries},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except Exception as error:  # noqa: BLE001
            logger.warning("写入录屏清单失败：{}", error)

    def _on_dialog(self, dialog) -> None:
        """按待处理策略接受或取消弹窗，并记录消息与处理方式。"""
        dialog_action = self._pending_dialog_action
        prompt_text = self._pending_dialog_text
        self._pending_dialog_text = None
        self._pending_dialog_action = "accept"
        handled = "dismissed" if dialog_action == "dismiss" else "accepted"
        self._dialog_messages.append(dialog.message)
        self._dialog_events.append(
            {
                "type": dialog.type,
                "message": dialog.message,
                "action": handled,
                "handled": handled,
            }
        )

        async def _handle() -> None:
            try:
                if dialog_action == "dismiss":
                    await dialog.dismiss()
                elif dialog.type == "prompt" and prompt_text is not None:
                    await dialog.accept(prompt_text)
                else:
                    await dialog.accept()
            except Exception as error:  # noqa: BLE001
                logger.debug("处理原生对话框失败：{}", error)

        asyncio.create_task(_handle())

    async def _persist_storage_state(
        self,
        context: BrowserContext,
    ) -> None:
        """保存 context 的 storage_state，不输出文件内容。"""
        if self._save_storage_state is None:
            return
        state = await context.storage_state()
        path = self._save_storage_state
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("已保存登录态文件：{}", path)

    @staticmethod
    async def _close_step(
        name: str,
        awaitable: Awaitable[Any],
        timeout_seconds: float,
    ) -> bool:
        """执行关闭步骤，超时后放弃等待，避免进程被挂起的协程拖住。

        :return: 步骤是否成功完成（未超时且未抛出异常）。
        """
        task = asyncio.create_task(awaitable)
        try:
            done, pending = await asyncio.wait(
                {task},
                timeout=timeout_seconds,
            )
        except asyncio.CancelledError:
            task.cancel()
            raise
        if pending:
            task.cancel()
            logger.warning(
                "关闭步骤超时：{}（{} 秒），已放弃等待",
                name,
                timeout_seconds,
            )
            return False
        try:
            task.result()
        except Exception as error:  # noqa: BLE001
            logger.warning("关闭步骤失败：{}：{}", name, error)
            return False
        return True

    async def close(self) -> None:
        """停止 trace 并关闭浏览器。

        先关闭上下文再读取录屏路径；每一步都有超时保护，
        避免活动页面或视频收尾导致调用进程长时间挂起。
        """
        for task in list(self._page_switch_tasks):
            task.cancel()
        self._page_switch_tasks.clear()
        self._page_switch_task_pages.clear()
        self._pending_switch_page = None
        self._pending_switch_page_id = None
        self._is_closing = True
        close_timeout = settings.ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS
        page_urls: dict[int, str] = {}
        for page, video in self._page_videos:
            try:
                page_urls[id(video)] = page.url
            except Exception:  # noqa: BLE001
                page_urls[id(video)] = ""
        active_page_id = id(self._page) if self._page is not None else None
        if self._is_tracing:
            await self._close_step(
                "停止 trace",
                self.stop_trace(),
                close_timeout,
            )
        is_context_closed = True
        if self._context is not None:
            context = self._context
            if self._save_storage_state is not None:
                await self._close_step(
                    "保存 storage_state",
                    self._persist_storage_state(context),
                    close_timeout,
                )
            self._context = None
            is_context_closed = await self._close_step(
                "关闭浏览器上下文",
                context.close(),
                close_timeout,
            )
            if not is_context_closed:
                logger.warning(
                    "关闭浏览器上下文失败或超时，录屏可能未完成封装"
                )
        await self._close_step(
            "写入录屏清单",
            self._write_video_manifest(
                page_urls=page_urls,
                active_page_id=active_page_id,
                is_context_closed=is_context_closed,
            ),
            close_timeout,
        )
        if self._browser is not None:
            browser = self._browser
            self._browser = None
            await self._close_step(
                "关闭浏览器",
                browser.close(),
                close_timeout,
            )
        if self._playwright is not None:
            playwright = self._playwright
            self._playwright = None
            await self._close_step(
                "停止 Playwright",
                playwright.stop(),
                close_timeout,
            )
        self._page = None
        self._page_openers.clear()
        self._closed_pages.clear()
        self._is_closing = False


    async def navigate(self, url: str) -> None:
        """导航到指定 URL。"""
        try:
            await self.page.goto(url, wait_until="domcontentloaded")
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.NAVIGATION_ERROR,
                message=f"导航失败：{url}，原因：{error}",
            ) from error
        await self._auto_dismiss_overlays()

    async def snapshot(
        self,
        *,
        screenshot: bool = False,
        deadline: float | None = None,
    ) -> PageSnapshot:
        """采集当前页面快照；页面关闭竞态时自动回退并重试一次。

        :param screenshot: 是否附带截图。
        :param deadline: 可选的单步截止时间（``time.monotonic()``）。
        :return: 页面快照。
        """
        self._last_failure_scene = {}
        for attempt in range(2):
            if self._page is not None and self._is_page_closed(self._page):
                self._recover_page_after_close()
            try:
                return await self._build_snapshot(
                    screenshot=screenshot,
                    deadline=deadline,
                )
            except Exception as error:
                if attempt == 0 and self._is_page_closed_error(error):
                    recovered = self._recover_page_after_close()
                    has_active = (
                        self._page is not None
                        and not self._is_page_closed(self._page)
                    )
                    if recovered or has_active:
                        logger.info(
                            "快照遇到页面关闭竞态，已切换回可用页面并重试一次：{}",
                            error,
                        )
                        continue
                try:
                    if getattr(error, "block_page", None) is None:
                        block_info = await self._detect_block_page_on_page()
                        if block_info is not None:
                            setattr(error, "block_page", block_info)
                except Exception:  # noqa: BLE001
                    pass
                try:
                    scene = await self.capture_failure_scene()
                    setattr(error, "failure_scene", scene)
                except Exception as capture_error:  # noqa: BLE001
                    logger.warning(
                        "保存失败现场异常，已忽略：{}", capture_error
                    )
                raise
        raise RuntimeError("快照重试失败")

    async def _detect_block_page_on_page(self) -> BlockPageInfo | None:
        """轻量检测当前页面是否为反爬/安全验证页。

        快照失败（例如持续 reload 的验证页导致上下文销毁）时用于避免
        误报为普通 ``execution_failed``。
        """
        page = self._page
        if page is None:
            return None
        try:
            if page.is_closed():
                return None
        except Exception:  # noqa: BLE001
            return None
        try:
            title = str(
                await asyncio.wait_for(page.title(), timeout=2.0)
            )
        except Exception:  # noqa: BLE001
            title = ""
        try:
            url = str(page.url or "")
        except Exception:  # noqa: BLE001
            url = ""
        text = ""
        try:
            body_text = await asyncio.wait_for(
                page.evaluate(
                    "() => document.body ? document.body.innerText : ''"
                ),
                timeout=2.0,
            )
            text = str(body_text or "")[:4000]
        except Exception:  # noqa: BLE001
            text = ""
        return detect_block_page(title=title, url=url, text=text)

    async def _build_snapshot(
        self,
        *,
        screenshot: bool = False,
        deadline: float | None = None,
    ) -> PageSnapshot:
        """执行快照采集的具体流程。"""
        # 快照全过程锁定同一个页面对象：新标签页可能在稳定等待期间
        # 出现并触发切换，若各处重新读取 self.page，会出现
        # “等待旧页、抽取新页”的错位，抽到刚打开尚未渲染的空 DOM。
        page = self.page
        await self._wait_for_page_ready(page)
        is_stable = await wait_for_dom_stable(
            page,
            timeout_ms=DEFAULT_SETTLE_TIMEOUT_MS,
            interval_ms=DEFAULT_SETTLE_INTERVAL_MS,
        )
        extraction_warning = ""
        if self._custom_js_extractor is not None:
            try:
                raw_elements = await self._custom_js_extractor.extract(
                    page,
                    deadline=deadline,
                )
                extraction_mode = "custom_js"
                custom_js_sha256 = self._custom_js_extractor.sha256
            except CustomJsError as error:
                if (
                    error.code != "empty_result"
                    or not settings.ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN
                ):
                    raise
                extraction_warning = (
                    "自定义 JS 返回空结果，已降级到内置提取器："
                    f"{error.code}"
                )
                logger.warning(
                    "自定义 JS 提取为空，已从 custom_js 降级到内置提取器"
                    "（builtin）：url={}, error={}",
                    page.url,
                    error,
                )
                fallback_extractor = DomExtractor(
                    max_interactive_elements=(
                        settings.ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS
                    ),
                    max_text_elements=(
                        settings.ARTEMIS_WEB_MAX_TEXT_ELEMENTS
                    ),
                )
                raw_elements = await fallback_extractor.extract(page)
                extraction_mode = "builtin"
                custom_js_sha256 = ""
            filtered_elements = raw_elements
            dropped_refs: list[str] = []
            if extraction_mode == "custom_js":
                truncated_by_cap = False
                cap_interactive = 0
                cap_text = 0
            else:
                truncated_by_cap = False
                cap_interactive = (
                    settings.ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS
                )
                cap_text = settings.ARTEMIS_WEB_MAX_TEXT_ELEMENTS
        else:
            extractor = DomExtractor(
                max_interactive_elements=(
                    settings.ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS
                ),
                max_text_elements=(
                    settings.ARTEMIS_WEB_MAX_TEXT_ELEMENTS
                ),
            )
            raw_elements = await extractor.extract(page)
            filtered_elements = raw_elements
            dropped_refs = []
            extraction_mode = "builtin"
            custom_js_sha256 = ""
            cap_interactive = (
                settings.ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS
            )
            cap_text = settings.ARTEMIS_WEB_MAX_TEXT_ELEMENTS

        interactive_count = sum(
            1 for element in filtered_elements
            if is_interactive_element(element)
        )
        text_count = len(filtered_elements) - interactive_count
        if extraction_mode == "builtin":
            truncated_by_cap = (
                interactive_count >= cap_interactive
                or text_count >= cap_text
            )

        # 逐元素复用 ref：同一个元素在多次快照间保持同一编号，页面局部的
        # 轮播/广告变化不会让整批 ref 重新分配。身份包含定位与语义特征，
        # 元素内容变了就分配新 ref，避免用旧 ref 误点新元素。
        previous_refs: dict[tuple, str] = {}
        for previous in self._last_refs:
            previous_refs.setdefault(
                self._element_identity(previous),
                previous.ref,
            )
        next_ref = self._ref_counter + 1
        elements: list[ElementDescriptor] = []
        for element in filtered_elements:
            reused_ref = previous_refs.pop(
                self._element_identity(element),
                None,
            )
            if reused_ref is None:
                reused_ref = f"e{next_ref}"
                next_ref += 1
            elements.append(
                element.model_copy(update={"ref": reused_ref})
            )
        self._ref_counter = next_ref - 1
        previous_visible_refs = self._last_refs
        self._last_refs = elements
        hidden_elements: list[ElementDescriptor] = []
        if self._last_snapshot_url == page.url:
            current_identities = {
                self._element_identity(element) for element in elements
            }
            seen_hidden: set[tuple] = set()
            for candidate in [*previous_visible_refs, *self._hidden_refs]:
                identity = self._element_identity(candidate)
                if (
                    identity in current_identities
                    or identity in seen_hidden
                ):
                    continue
                if await self._element_is_attached(page, candidate):
                    seen_hidden.add(identity)
                    hidden_elements.append(candidate)
        self._hidden_refs = hidden_elements
        self._last_snapshot_url = page.url

        title = await page.title()
        scroll_signature = await self._scroll_signature(page)
        screenshot_base64 = ""
        if screenshot:
            screenshot_bytes = await page.screenshot()
            screenshot_base64 = base64.b64encode(screenshot_bytes).decode("utf-8")

        alerts = await self.get_alerts(page=page)
        viewport = self._current_viewport(page)
        try:
            frames = await self.collect_frames(page=page)
        except Exception as error:  # noqa: BLE001
            logger.warning("收集 frame 元数据失败，已跳过：{}", error)
            frames = []
        return PageSnapshot(
            url=page.url,
            title=title,
            elements=elements,
            frames=frames,
            hidden_elements=hidden_elements,
            alerts=alerts,
            scroll_signature=scroll_signature,
            screenshot_base64=screenshot_base64,
            width=viewport["width"],
            height=viewport["height"],
            snapshot_id=uuid.uuid4().hex,
            extracted_count=len(raw_elements),
            dropped_count=len(raw_elements) - len(filtered_elements),
            extraction_mode=extraction_mode,
            custom_js_sha256=custom_js_sha256,
            extraction_warning=extraction_warning,
            dropped_refs=dropped_refs,
            settle_timeout=not is_stable,
            interactive_count=interactive_count,
            text_count=text_count,
            truncated_by_cap=truncated_by_cap,
            cap_interactive=cap_interactive,
            cap_text=cap_text,
        )

    async def collect_frames(
        self,
        *,
        page: Page | None = None,
        include_srcdoc_full: bool = False,
        max_frames: int | None = None,
        max_depth: int | None = None,
    ) -> list[FrameDescriptor]:
        """收集页面 frame 元数据，单个 frame 失败只降级该 frame。

        ``frame_index`` 与 ``page.frames`` 下标保持一致。
        """
        target_page = page or self.page
        try:
            raw_frames = list(target_page.frames)
        except Exception as error:  # noqa: BLE001
            logger.warning("枚举页面 frame 失败，已跳过：{}", error)
            return []
        if not raw_frames:
            return []
        limit_frames = (
            settings.ARTEMIS_WEB_MAX_FRAMES
            if max_frames is None
            else max_frames
        )
        limit_depth = (
            settings.ARTEMIS_WEB_MAX_FRAME_DEPTH
            if max_depth is None
            else max_depth
        )
        index_by_id: dict[int, int] = {
            id(frame): index for index, frame in enumerate(raw_frames)
        }

        def _parent_index(frame: Frame) -> int | None:
            parent = getattr(frame, "parent_frame", None)
            if parent is None:
                return None
            return index_by_id.get(id(parent))

        def _depth(frame: Frame) -> int:
            depth = 0
            current = frame
            while getattr(current, "parent_frame", None) is not None:
                depth += 1
                current = current.parent_frame
                if depth > 32:
                    break
            return depth

        descriptors: list[FrameDescriptor] = []
        for frame_index, frame in enumerate(raw_frames):
            if len(descriptors) >= limit_frames:
                break
            try:
                depth = _depth(frame)
                if depth > limit_depth:
                    continue
                parent_index = _parent_index(frame)
                try:
                    url = str(frame.url or "")
                except Exception:  # noqa: BLE001
                    url = ""
                name = ""
                frame_id = ""
                src = ""
                srcdoc = ""
                bbox: BBox | None = None
                is_main = frame == target_page.main_frame
                if not is_main:
                    try:
                        frame_element = await frame.frame_element()
                    except Exception as error:  # noqa: BLE001
                        logger.debug(
                            "读取 iframe 元素失败，降级该 frame 信息："
                            "frame_index={}, error={}",
                            frame_index,
                            error,
                        )
                        frame_element = None
                    if frame_element is not None:
                        async def _attr(
                            attr_name: str,
                            element=frame_element,
                        ) -> str:
                            try:
                                return str(
                                    await element.get_attribute(
                                        attr_name
                                    )
                                    or ""
                                )
                            except Exception:  # noqa: BLE001
                                return ""

                        name = await _attr("name")
                        frame_id = await _attr("id")
                        src = await _attr("src")
                        srcdoc = await _attr("srcdoc")
                        try:
                            box = await frame_element.bounding_box()
                            if box:
                                bbox = BBox(
                                    x=float(box["x"]),
                                    y=float(box["y"]),
                                    width=float(box["width"]),
                                    height=float(box["height"]),
                                )
                        except Exception:  # noqa: BLE001
                            bbox = None
                if srcdoc and not include_srcdoc_full:
                    limit = DEFAULT_FRAME_SRCDOC_SUMMARY_CHARS
                    if len(srcdoc) > limit:
                        srcdoc = srcdoc[:limit] + "…"
                descriptors.append(
                    FrameDescriptor(
                        frame_index=frame_index,
                        parent_frame_index=parent_index,
                        depth=depth,
                        name=name,
                        id=frame_id,
                        src=src,
                        srcdoc=srcdoc,
                        url=url,
                        bbox=bbox,
                    )
                )
            except Exception as error:  # noqa: BLE001
                logger.warning(
                    "收集单个 frame 信息失败，已跳过："
                    "frame_index={}, error={}",
                    frame_index,
                    error,
                )
                continue
        return descriptors

    @property
    def last_failure_scene(self) -> dict[str, Any]:
        """返回最近一次快照失败时保存的失败现场信息。"""
        return dict(self._last_failure_scene)

    def _task_root_dir(self) -> Path | None:
        """根据 trace 目录推导任务根目录。"""
        if self._trace_dir is None:
            return None
        trace_path = Path(self._trace_dir)
        if trace_path.name == "playwright":
            return trace_path.parent
        return trace_path

    async def capture_failure_scene(
        self,
        *,
        task_dir: Path | None = None,
        name: str = FAILURE_SNAPSHOT_NAME,
    ) -> dict[str, Any]:
        """保存失败现场截图、DOM 与元数据，任何异常都不会向外抛出。

        :param task_dir: 任务根目录；默认根据驱动的 trace 目录推导。
        :param name: 失败现场文件名（不含扩展名）。
        :return: 失败现场信息字典，包含相对路径与采集错误。
        """
        resolved_dir = (
            Path(task_dir) if task_dir is not None else self._task_root_dir()
        )
        scene: dict[str, Any] = {
            "captured_at": time.time(),
            "url": "",
            "title": "",
            "screenshot": "",
            "dom_html": "",
            "metadata": "",
            "html_truncated": False,
            "errors": [],
        }
        errors: list[str] = scene["errors"]
        page = self._page
        if page is None:
            errors.append("页面尚未创建，无法采集失败现场")
        else:
            try:
                scene["url"] = str(page.url or "")
            except Exception as error:  # noqa: BLE001
                errors.append(f"读取当前 URL 失败：{error}")
            is_closed = False
            try:
                is_closed = page.is_closed()
            except Exception as error:  # noqa: BLE001
                errors.append(f"检查页面状态失败：{error}")
            if is_closed:
                errors.append("页面已关闭，无法截图与保存 DOM")
            else:
                try:
                    scene["title"] = str(await page.title())
                except Exception as error:  # noqa: BLE001
                    errors.append(f"读取页面标题失败：{error}")
                if resolved_dir is None:
                    errors.append(
                        "未配置 trace 目录，未保存失败现场文件"
                    )
                else:
                    try:
                        png_bytes = await page.screenshot(
                            timeout=(
                                DEFAULT_FAILURE_SNAPSHOT_SCREENSHOT_TIMEOUT_MS
                            )
                        )
                        screenshot_path = (
                            resolved_dir / "screenshots" / f"{name}.png"
                        )
                        screenshot_path.parent.mkdir(
                            parents=True, exist_ok=True
                        )
                        screenshot_path.write_bytes(png_bytes)
                        scene["screenshot"] = (
                            f"screenshots/{name}.png"
                        )
                    except Exception as error:  # noqa: BLE001
                        errors.append(f"保存失败现场截图失败：{error}")
                    try:
                        html = await page.content()
                        if (
                            len(html)
                            > DEFAULT_FAILURE_SNAPSHOT_MAX_HTML_CHARS
                        ):
                            html = (
                                html[:DEFAULT_FAILURE_SNAPSHOT_MAX_HTML_CHARS]
                                + "\n<!-- 省略：超过 "
                                + f"{DEFAULT_FAILURE_SNAPSHOT_MAX_HTML_CHARS} "
                                + "字符 -->\n"
                            )
                            scene["html_truncated"] = True
                        dom_path = resolved_dir / "dom" / f"{name}.html"
                        dom_path.parent.mkdir(parents=True, exist_ok=True)
                        dom_path.write_text(html, encoding="utf-8")
                        scene["dom_html"] = f"dom/{name}.html"
                    except Exception as error:  # noqa: BLE001
                        errors.append(f"保存失败现场 DOM 失败：{error}")
        if resolved_dir is not None:
            try:
                metadata_path = resolved_dir / "dom" / f"{name}.json"
                metadata_path.parent.mkdir(parents=True, exist_ok=True)
                scene["metadata"] = f"dom/{name}.json"
                metadata_path.write_text(
                    json.dumps(scene, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception as error:  # noqa: BLE001
                errors.append(f"写入失败现场元数据失败：{error}")
        self._last_failure_scene = dict(scene)
        return scene

    async def _element_is_attached(
        self,
        page: Page,
        element: ElementDescriptor,
    ) -> bool:
        """判断描述符指向的节点是否仍存在于页面 DOM 中。"""
        frames = page.frames
        if 0 <= element.frame_index < len(frames):
            frame = frames[element.frame_index]
        else:
            frame = page.main_frame
        if element.css_path:
            try:
                if await frame.locator(element.css_path).count() > 0:
                    return True
            except Exception:  # noqa: BLE001
                pass
        if element.xpath:
            xpath_value = element.xpath
            if not xpath_value.startswith(("/", "(", ".")):
                xpath_value = "/" + xpath_value
            try:
                if await frame.locator(f"xpath={xpath_value}").count() > 0:
                    return True
            except Exception:  # noqa: BLE001
                pass
        return False

    @staticmethod
    def _element_identity(element: ElementDescriptor) -> tuple:
        """返回元素跨快照的身份键，用于复用 ref。

        身份包含标签、唯一定位、角色与名称：定位保证指向同一节点，
        角色/名称保证节点内容没被换掉（例如轮播切换后同一位置换了一个
        不同文本的链接），内容变化时身份不同、分配新 ref。

        :param element: 元素描述符。
        :return: 可哈希的身份元组。
        """
        locator = element.xpath or element.css_path
        return (
            element.tag,
            locator,
            element.role,
            element.name,
            element.frame_index,
        )

    async def highlight_element(self, element: ElementDescriptor) -> None:
        """在目标元素上绘制红框，用于截图与有头模式观察。"""
        if not settings.ARTEMIS_WEB_HIGHLIGHT_TARGET:
            return
        if element.bbox is None:
            return
        frame = self._frame_by_index(element.frame_index)
        try:
            await frame.evaluate(
                _HIGHLIGHT_JS,
                {
                    "x": element.bbox.x,
                    "y": element.bbox.y,
                    "width": element.bbox.width,
                    "height": element.bbox.height,
                },
            )
            self._highlight_frame = frame
        except Exception as error:  # noqa: BLE001
            logger.debug("绘制元素红框失败：{}", error)

    async def clear_highlight(self) -> None:
        """移除元素红框标记。"""
        frame = self._highlight_frame
        self._highlight_frame = None
        if frame is None:
            return
        try:
            await frame.evaluate(_CLEAR_HIGHLIGHT_JS)
        except Exception:  # noqa: BLE001
            pass

    async def capture_screenshot_base64(self) -> str:
        """截取当前页面并返回 base64 PNG。"""
        screenshot_bytes = await self.page.screenshot()
        return base64.b64encode(screenshot_bytes).decode("utf-8")

    async def capture_element_screenshot_base64(
        self,
        element: ElementDescriptor,
    ) -> str:
        """截取元素并返回 base64 PNG。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法截图",
            )
        data = await resolved.locator.screenshot(type="jpeg", quality=90)
        return base64.b64encode(data).decode("utf-8")

    async def capture_selector_screenshot_base64(
        self,
        *,
        selector: str | None = None,
        xpath: str | None = None,
    ) -> str:
        """按选择器或 XPath 截取元素并返回 base64 PNG。"""
        if xpath:
            value = xpath if xpath.startswith(("/", "(", ".")) else "/" + xpath
            locator = self.page.locator(f"xpath={value}")
        elif selector:
            locator = self.page.locator(selector)
        else:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message="OCR 需要 ref / selector / xpath 之一",
            )
        if await locator.count() != 1:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message="OCR 目标图片不存在或不唯一",
            )
        data = await locator.screenshot(type="jpeg", quality=90)
        return base64.b64encode(data).decode("utf-8")

    async def capture_captcha_image_base64(
        self,
        input_element: ElementDescriptor,
    ) -> str:
        """查找验证码输入框附近的图片并截图。"""
        resolved = await self._resolve(input_element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"验证码输入框 {input_element.ref} 无法定位",
            )
        try:
            xpath = await resolved.locator.evaluate(
                _FIND_CAPTCHA_IMAGE_JS
            )
        except Exception as error:  # noqa: BLE001
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"查找验证码图片失败：{error}",
            ) from error
        if not xpath:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message="未找到验证码输入框附近的图片",
            )
        frame = self._frame_by_index(input_element.frame_index)
        locator = frame.locator(f"xpath={xpath}")
        if await locator.count() != 1:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message="验证码图片定位不唯一",
            )
        data = await locator.screenshot(type="jpeg", quality=90)
        return base64.b64encode(data).decode("utf-8")

    async def dismiss_overlays(
        self,
        *,
        max_count: int = 5,
    ) -> list[dict]:
        """关闭当前所有非表单类弹窗。

        含输入框/下拉/可编辑区域的弹窗会被保留，避免误关登录、
        验证码或任务表单。

        :param max_count: 最多关闭数量。
        :return: 已关闭弹窗的描述列表。
        """
        dismissed: list[dict] = []
        for frame_index, frame in enumerate(self.page.frames):
            try:
                results = await frame.evaluate(
                    _DISMISS_OVERLAYS_JS,
                    {"maxCount": max_count},
                )
            except Exception as error:  # noqa: BLE001
                logger.debug(
                    "关闭弹窗失败，跳过 frame：frame_index={}, error={}",
                    frame_index,
                    error,
                )
                continue
            for item in results or []:
                if isinstance(item, dict):
                    dismissed.append(
                        {**item, "frame_index": frame_index}
                    )
        if dismissed:
            await asyncio.sleep(0.2)
        return dismissed

    async def _auto_dismiss_overlays(self) -> None:
        """按配置在导航/刷新后自动关闭非表单弹窗。"""
        if not settings.ARTEMIS_WEB_AUTO_DISMISS_OVERLAYS:
            return
        try:
            dismissed = await self.dismiss_overlays()
        except Exception as error:  # noqa: BLE001
            logger.debug("自动关闭弹窗失败：{}", error)
            return
        if dismissed:
            logger.info("自动关闭 {} 个弹窗", len(dismissed))

    async def _wait_for_page_ready(self, page: Page) -> None:
        """等待页面离开 loading 状态；超时后继续快照。

        导航后的重定向链或 SPA 首屏可能仍处于 ``loading``，
        此时 DOM 稳定但内容为空，直接抽取会得到低质量快照。

        :param page: 当前页面对象。
        """
        try:
            await page.wait_for_function(
                "document.readyState !== 'loading'",
                timeout=DEFAULT_PAGE_READY_TIMEOUT_MS,
            )
        except Exception as error:  # noqa: BLE001
            logger.debug("等待页面就绪超时，继续快照：{}", error)

    async def _resolve(
        self,
        element: ElementDescriptor,
        *,
        allow_coordinate: bool = False,
    ) -> ResolvedLocator:
        self._require_element_frame(element)
        resolver = LocatorResolver(page=self.page)
        resolved = await resolver.resolve(
            element,
            allow_coordinate=allow_coordinate,
        )
        self._last_resolution_strategy = resolved.strategy
        return resolved

    @staticmethod
    def _center(bbox_x: float, bbox_y: float, width: float, height: float) -> tuple[float, float]:
        return bbox_x + width / 2, bbox_y + height / 2

    def _frame_by_index(self, frame_index: int):
        """容错按索引取 frame，越界时回退主页面（仅内部容错辅助使用）。"""
        frames = self.page.frames
        if 0 <= frame_index < len(frames):
            return frames[frame_index]
        return self.page.main_frame

    def _require_frame_by_index(self, frame_index: int):
        """严格按索引取 frame，越界时抛出明确错误。"""
        frames = self.page.frames
        total = len(frames)
        if 0 <= frame_index < total:
            return frames[frame_index]
        max_index = total - 1 if total > 0 else 0
        raise ActionError(
            error_type=ErrorType.NOT_FOUND,
            message=(
                f"frame_index={frame_index} 不存在：当前页面共有 {total} 个 "
                f"frame，可用索引范围为 0–{max_index}；"
                "请刷新快照或等待 iframe 加载后重试"
            ),
        )

    def _require_element_frame(self, element: ElementDescriptor):
        """严格校验元素所属 frame 仍存在，避免静默退回主页面。"""
        frames = self.page.frames
        total = len(frames)
        if 0 <= element.frame_index < total:
            return frames[element.frame_index]
        max_index = total - 1 if total > 0 else 0
        raise ActionError(
            error_type=ErrorType.NOT_FOUND,
            message=(
                f"元素 {element.ref} 所在 frame_index={element.frame_index} "
                f"不存在：当前页面共有 {total} 个 frame，可用索引范围为 "
                f"0–{max_index}；请刷新快照或等待 iframe 加载后重试"
            ),
        )

    async def _frame_offset(self, frame_index: int) -> tuple[float, float]:
        frame = self._frame_by_index(frame_index)
        if frame == self.page.main_frame:
            return (0.0, 0.0)
        try:
            frame_element = await frame.frame_element()
            box = await frame_element.bounding_box()
        except Exception:  # noqa: BLE001
            return (0.0, 0.0)
        if not box:
            return (0.0, 0.0)
        return (box["x"], box["y"])

    async def _coordinate_click(
        self,
        *,
        element: ElementDescriptor,
        bbox: BBox,
        frame_index: int,
    ) -> None:
        frame = self._frame_by_index(frame_index)
        local_x, local_y = self._center(
            bbox.x,
            bbox.y,
            bbox.width,
            bbox.height,
        )
        if element.css_path:
            try:
                hit = await frame.evaluate(
                    "({x, y, selector}) => {"
                    " const el = document.elementFromPoint(x, y);"
                    " return !!el && el.matches(selector);"
                    "}",
                    {"x": local_x, "y": local_y, "selector": element.css_path},
                )
            except Exception:  # noqa: BLE001
                hit = False
            if not hit:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=(
                        f"坐标兜底校验失败：{element.ref} 当前位置没有命中目标元素"
                    ),
                )
        offset_x, offset_y = await self._frame_offset(frame_index)
        await self.click_xy(local_x + offset_x, local_y + offset_y)

    @staticmethod
    def _classify_error(message: str) -> ErrorType:
        """根据 Playwright 错误文本推断更精确的错误类型。"""
        lowered = message.lower()
        if (
            "intercepts pointer events" in lowered
            or "not receiving pointer events" in lowered
        ):
            return ErrorType.COVERED
        if "not visible" in lowered or "outside of the viewport" in lowered:
            return ErrorType.NOT_VISIBLE
        if "detached" in lowered or "not attached" in lowered:
            return ErrorType.STALE_REF
        return ErrorType.UNKNOWN

    @contextmanager
    def _action_guard(
        self,
        *,
        action_name: str,
        element: ElementDescriptor | None = None,
    ) -> Iterator[None]:
        """把 Playwright 异常统一转换为 ActionError。"""
        target = f" {element.ref}" if element is not None else ""
        try:
            yield
        except ActionError:
            raise
        except PlaywrightTimeoutError as error:
            classified = self._classify_error(str(error))
            raise ActionError(
                error_type=(
                    classified
                    if classified != ErrorType.UNKNOWN
                    else ErrorType.TIMEOUT
                ),
                message=f"{action_name}{target} 超时：{error}",
            ) from error
        except PlaywrightError as error:
            classified = self._classify_error(str(error))
            raise ActionError(
                error_type=classified,
                message=f"{action_name}{target} 失败：{error}",
            ) from error

    async def click(
        self,
        element: ElementDescriptor,
        *,
        force: bool = False,
        allow_coordinate: bool | None = None,
        wait_feedback: bool = True,
        dialog_text: str | None = None,
        dialog_action: str = "accept",
    ) -> str:
        """点击元素；瞬时选项类目标失败时按当前可见选项重试一次。"""
        try:
            await self._click_core(
                element,
                force=force,
                allow_coordinate=allow_coordinate,
                wait_feedback=wait_feedback,
                dialog_text=dialog_text,
                dialog_action=dialog_action,
            )
        except ActionError as error:
            if not await self._is_transient_option_click_error(
                element, error
            ):
                raise
            return await self._retry_transient_option_click(element, error)
        return ""

    @staticmethod
    def _option_target_texts(element: ElementDescriptor) -> list[str]:
        """收集用于匹配瞬时选项的文本候选。"""
        texts: list[str] = []
        for raw in (
            element.name,
            element.text,
            element.label,
            element.value,
            element.placeholder,
        ):
            value = " ".join(str(raw or "").split())
            if value and value not in texts:
                texts.append(value)
        return texts

    async def _has_visible_option_overlay(self, frame: Frame) -> bool:
        """判断当前 frame 是否仍有可见选项浮层。"""
        try:
            return bool(
                await frame.evaluate(_HAS_VISIBLE_OPTION_OVERLAY_JS)
            )
        except PlaywrightError:
            return False

    async def _find_input_value_matching_option(
        self,
        frame: Frame,
        texts: list[str],
    ) -> dict[str, Any] | None:
        """浮层关闭时查找已体现选中结果的输入框当前值。"""
        try:
            result = await frame.evaluate(
                _FIND_INPUT_VALUE_MATCHING_OPTION_JS,
                {"texts": texts},
            )
        except PlaywrightError:
            return None
        if isinstance(result, dict):
            return result
        return None

    async def _is_transient_option_click_error(
        self,
        element: ElementDescriptor,
        error: ActionError,
    ) -> bool:
        """判断是否属于可重试的瞬时选项点击失败。"""
        if error.error_type is ErrorType.COVERED:
            return False
        retryable_types = {
            ErrorType.NOT_VISIBLE,
            ErrorType.STALE_REF,
            ErrorType.TIMEOUT,
            ErrorType.NOT_FOUND,
        }
        if error.error_type not in retryable_types:
            return False
        role = (element.role or "").lower()
        if role in {"option", "menuitem", "menuitemradio", "menuitemcheckbox"}:
            return True
        if role not in {"link", "button"}:
            return False
        try:
            frame = self._require_element_frame(element)
        except ActionError:
            frame = self.page.main_frame
        if await self._has_visible_option_overlay(frame):
            return True
        if role == "button":
            return False
        value_info = await self._find_input_value_matching_option(
            frame,
            self._option_target_texts(element),
        )
        return value_info is not None

    async def _retry_transient_option_click(
        self,
        element: ElementDescriptor,
        original_error: ActionError,
    ) -> str:
        """在可见弹层中按文本重新定位瞬时选项并短超时点击一次。"""
        try:
            frame = self._require_element_frame(element)
        except ActionError:
            frame = self.page.main_frame
        texts = self._option_target_texts(element)
        js_handle = None
        candidate: ElementHandle | None = None
        try:
            try:
                js_handle = await frame.evaluate_handle(
                    _FIND_TRANSIENT_OPTION_JS,
                    {"texts": texts, "role": (element.role or "").lower()},
                )
                candidate = js_handle.as_element()
                if candidate is None:
                    await self._dispose_handle_safely(js_handle)
                    js_handle = None
            except PlaywrightError as error:
                logger.debug("重试查找瞬时选项失败：{}", error)
                candidate = None
            if candidate is None:
                overlay_open = await self._has_visible_option_overlay(frame)
                if not overlay_open:
                    value_info = await self._find_input_value_matching_option(
                        frame, texts
                    )
                    if value_info is not None:
                        label = str(value_info.get("label") or "").strip()
                        description = f"（{label}）" if label else ""
                        return (
                            f"点击选项 {element.ref}（{element.name}）时"
                            "浮层已刷新/关闭，但输入框"
                            f"{description}当前值已为“{value_info.get('value')}”，"
                            "可能已完成选择，请读取页面确认后再继续"
                        )
                    raise ActionError(
                        error_type=original_error.error_type,
                        message=(
                            f"点击选项 {element.ref}（{element.name}）"
                            f"失败：{original_error.message}；"
                            "重试时浮层已关闭且未读取到匹配的输入值"
                        ),
                    )
                raise ActionError(
                    error_type=original_error.error_type,
                    message=(
                        f"点击选项 {element.ref}（{element.name}）"
                        f"失败：{original_error.message}；"
                        "重试时当前可见浮层中未找到匹配选项"
                    ),
                )
            retry_timeout = min(self._action_timeout_ms, 1200)
            try:
                await candidate.scroll_into_view_if_needed(
                    timeout=min(retry_timeout, 500)
                )
            except PlaywrightError:
                pass
            retry_error: BaseException | None = None
            try:
                await candidate.click(timeout=retry_timeout)
                return ""
            except PlaywrightError as error:
                retry_error = error
            if not await self._has_visible_option_overlay(frame):
                value_info = await self._find_input_value_matching_option(
                    frame, texts
                )
                if value_info is not None:
                    label = str(value_info.get("label") or "").strip()
                    description = f"（{label}）" if label else ""
                    return (
                        f"点击选项 {element.ref}（{element.name}）时"
                        "浮层已刷新/关闭，但输入框"
                        f"{description}当前值已为“{value_info.get('value')}”，"
                        "可能已完成选择，请读取页面确认后再继续"
                    )
            try:
                await candidate.click(
                    timeout=retry_timeout,
                    force=True,
                )
                return ""
            except PlaywrightError as error:
                retry_error = error
            if not await self._has_visible_option_overlay(frame):
                value_info = await self._find_input_value_matching_option(
                    frame, texts
                )
                if value_info is not None:
                    label = str(value_info.get("label") or "").strip()
                    description = f"（{label}）" if label else ""
                    return (
                        f"点击选项 {element.ref}（{element.name}）时"
                        "浮层已刷新/关闭，但输入框"
                        f"{description}当前值已为“{value_info.get('value')}”，"
                        "可能已完成选择，请读取页面确认后再继续"
                    )
            raise ActionError(
                error_type=original_error.error_type,
                message=(
                    f"点击选项 {element.ref}（{element.name}）"
                    f"失败：{original_error.message}；"
                    f"已按当前可见选项重试一次仍失败：{retry_error}"
                ),
            )
        finally:
            if candidate is not None:
                await self._dispose_handle_safely(candidate)
            if js_handle is not None:
                await self._dispose_handle_safely(js_handle)

    async def _click_core(
        self,
        element: ElementDescriptor,
        *,
        force: bool = False,
        allow_coordinate: bool | None = None,
        wait_feedback: bool = True,
        dialog_text: str | None = None,
        dialog_action: str = "accept",
    ) -> None:
        """点击元素。

        坐标兜底默认只在描述符 ``allows_coordinate_fallback`` 为真（canvas）时启用。
        普通点击使用较短的反馈等待并支持 DOM 变化提前结束；提交类按钮
        仍等待完整反馈超时。``dialog_action`` / ``dialog_text`` 控制本次点击
        触发的原生对话框处理方式，未触发对话框时会在点击结束后清理。

        点击被遮挡时，若目标位于 ``<label>`` 内或是 checkbox/radio/switch
        控件，会尝试点击最近的 label 或关联控件（必要时使用原生
        ``element.click()`` / ``force=True`` 兜底），仍失败才返回 ``covered``。
        """
        self._pending_dialog_text = dialog_text
        self._pending_dialog_action = dialog_action
        coordinate_allowed = (
            element.allows_coordinate_fallback
            if allow_coordinate is None
            else allow_coordinate
        )
        before_url = self.current_url
        is_submit = self._is_submit_like(element)
        before_signature = await self._quick_dom_signature()
        try:
            resolved = await self._resolve(
                element,
                allow_coordinate=coordinate_allowed,
            )
            try:
                await self._ensure_not_covered(element)
                if resolved.locator is None and resolved.bbox is not None:
                    await self._coordinate_click(
                        element=element,
                        bbox=resolved.bbox,
                        frame_index=resolved.frame_index,
                    )
                else:
                    assert resolved.locator is not None
                    await resolved.locator.scroll_into_view_if_needed(
                        timeout=self._action_timeout_ms,
                    )
                    blocker = await self._detect_click_blocker(
                        resolved.locator
                    )
                    if blocker is not None:
                        blocked_error = ActionError(
                            error_type=ErrorType.COVERED,
                            message=(
                                f"点击元素 {element.ref} 被遮挡："
                                f"{blocker.get('desc', '未知遮罩')}"
                            ),
                        )
                        if blocker.get("isControl"):
                            await self._click_covered_fallback(
                                element=element,
                                locator=resolved.locator,
                                original_error=blocked_error,
                            )
                        else:
                            raise self._covered_action_error(
                                element=element,
                                original_error=blocked_error,
                            )
                    else:
                        await resolved.locator.click(
                            force=force,
                            timeout=self._action_timeout_ms,
                        )
            except ActionError as error:
                if (
                    error.error_type is not ErrorType.COVERED
                    or resolved.locator is None
                ):
                    raise
                await self._click_covered_fallback(
                    element=element,
                    locator=resolved.locator,
                    original_error=error,
                )
            except PlaywrightTimeoutError as error:
                classified = self._classify_error(str(error))
                if (
                    classified is ErrorType.COVERED
                    and resolved.locator is not None
                ):
                    await self._click_covered_fallback(
                        element=element,
                        locator=resolved.locator,
                        original_error=None,
                        cause=error,
                    )
                else:
                    raise ActionError(
                        error_type=(
                            classified
                            if classified != ErrorType.UNKNOWN
                            else ErrorType.TIMEOUT
                        ),
                        message=(
                            f"点击元素 {element.ref} 超时：{element.name}"
                        ),
                    ) from error
            except PlaywrightError as error:
                classified = self._classify_error(str(error))
                if (
                    classified is ErrorType.COVERED
                    and resolved.locator is not None
                ):
                    await self._click_covered_fallback(
                        element=element,
                        locator=resolved.locator,
                        original_error=ActionError(
                            error_type=ErrorType.COVERED,
                            message=(
                                f"点击元素 {element.ref} 失败：{error}"
                            ),
                        ),
                        cause=error,
                    )
                else:
                    raise ActionError(
                        error_type=classified,
                        message=f"点击元素 {element.ref} 失败：{error}",
                    ) from error
        finally:
            self._pending_dialog_text = None
            self._pending_dialog_action = "accept"
        if wait_feedback:
            await self.wait_for_feedback(
                before_url=before_url,
                timeout_ms=(
                    settings.ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS
                    if is_submit
                    else settings.ARTEMIS_WEB_CLICK_FEEDBACK_TIMEOUT_MS
                ),
                early_exit_on_dom_change=not is_submit,
                before_signature=before_signature,
            )
            if is_submit:
                await self._probe_validation_after_submit(
                    before_url=before_url
                )

    @staticmethod
    def _element_covered_key(element: ElementDescriptor) -> str:
        """返回用于统计重复遮挡的元素稳定标识。"""
        return (
            element.css_path
            or element.xpath
            or f"{element.role}:{element.name}:{element.tag}"
        )

    def _covered_action_error(
        self,
        *,
        element: ElementDescriptor,
        original_error: ActionError | None,
        cause: BaseException | None = None,
        attempted_fallback: bool = False,
    ) -> ActionError:
        """构造 covered 错误；同一目标多次遮挡时追加替代建议。"""
        key = self._element_covered_key(element)
        count = self._covered_counts.get(key, 0) + 1
        self._covered_counts[key] = count
        if original_error is not None:
            message = original_error.message
        else:
            message = f"点击元素 {element.ref} 被遮挡：{cause or ''}"
        if attempted_fallback:
            message += "（已尝试点击关联 label/控件仍被遮挡）"
        suggestions: list[str] = []
        if count >= DEFAULT_COVERED_SUGGESTION_THRESHOLD:
            suggestions = [
                "点击目标关联的 label 或关联控件",
                "使用 click(force=true) 强制点击",
                "使用 click_xy 点击可见坐标",
            ]
            message += (
                "；同一目标已多次被遮挡，请改用可操作的 label/关联控件、"
                "设置 force=true，或使用 click_xy 点击可见坐标，"
                "不要重复同一 click"
            )
        if original_error is not None and original_error.suggestions:
            for item in original_error.suggestions:
                if item not in suggestions:
                    suggestions.append(item)
        return ActionError(
            error_type=ErrorType.COVERED,
            message=message,
            suggestions=suggestions,
        )

    async def _detect_click_blocker(
        self,
        locator: Locator,
    ) -> dict[str, Any] | None:
        """点击前快速检测目标中心是否被其它元素遮挡。

        :return: 被遮挡时返回 ``{"isControl": bool, "desc": str}``；
            未遮挡或无法判断时返回 None。
        """
        try:
            result = await locator.evaluate(
                """el => {
                  const rect = el.getBoundingClientRect();
                  if (rect.width <= 0 || rect.height <= 0) return null;
                  const style = window.getComputedStyle(el);
                  if (style.pointerEvents === 'none') return null;
                  const x = rect.left + rect.width / 2;
                  const y = rect.top + rect.height / 2;
                  const hit = document.elementFromPoint(x, y);
                  if (!hit) return null;
                  if (hit === el || el.contains(hit)) return null;
                  const tag = (el.tagName || '').toLowerCase();
                  const role = (el.getAttribute('role') || '').toLowerCase();
                  const type = (el.getAttribute('type') || '')
                    .toLowerCase();
                  const label = el.closest ? el.closest('label') : null;
                  const labelControl = label
                    ? label.querySelector(
                        'input[type="checkbox"], input[type="radio"],'
                        + ' [role="checkbox"], [role="radio"], [role="switch"]'
                      )
                    : null;
                  const isControl =
                    (tag === 'input'
                      && (type === 'checkbox' || type === 'radio'))
                    || role === 'checkbox'
                    || role === 'radio'
                    || role === 'switch'
                    || tag === 'label'
                    || Boolean(labelControl);
                  return {
                    isControl,
                    desc:
                      (hit.tagName || '').toLowerCase()
                      + (hit.id ? '#' + hit.id : '')
                      + (hit.className
                        ? '.' + String(hit.className).split(/\\s+/)[0]
                        : ''),
                  };
                }"""
            )
        except PlaywrightError:
            return None
        if isinstance(result, dict):
            return result
        return None

    async def _click_covered_fallback(
        self,
        *,
        element: ElementDescriptor,
        locator: Locator,
        original_error: ActionError | None,
        cause: BaseException | None = None,
    ) -> None:
        """covered 时尝试点击最近 label/关联控件并兜底原生 click。"""
        candidate = None
        handle = None
        try:
            handle = await locator.evaluate_handle(
                _COVERED_FALLBACK_JS
            )
            candidate = handle.as_element()
        except PlaywrightError as error:
            logger.debug("查找遮挡兜底控件失败：{}", error)
            candidate = None
        if candidate is None:
            if handle is not None:
                try:
                    await handle.dispose()
                except PlaywrightError:
                    pass
            raise self._covered_action_error(
                element=element,
                original_error=original_error,
                cause=cause,
            )
        try:
            is_checkable = False
            is_label = False
            try:
                is_checkable = bool(
                    await candidate.evaluate(
                        """el => {
                          const tag = (el.tagName || '').toLowerCase();
                          const type = (el.getAttribute('type') || '')
                            .toLowerCase();
                          if (
                            tag === 'input'
                            && (type === 'checkbox' || type === 'radio')
                          ) {
                            return true;
                          }
                          const role = (el.getAttribute('role') || '')
                            .toLowerCase();
                          return (
                            role === 'checkbox'
                            || role === 'radio'
                            || role === 'switch'
                          );
                        }"""
                    )
                )
                is_label = bool(
                    await candidate.evaluate(
                        "el => (el.tagName || '').toLowerCase() === 'label'"
                    )
                )
            except PlaywrightError:
                pass
            try:
                await candidate.scroll_into_view_if_needed(
                    timeout=min(self._action_timeout_ms, 2000)
                )
            except PlaywrightError:
                pass
            clicked = False
            last_error: BaseException | None = None
            try:
                await candidate.click(
                    timeout=min(self._action_timeout_ms, 2000)
                )
                clicked = True
            except PlaywrightError as error:
                last_error = error
            if not clicked and (is_checkable or is_label):
                try:
                    await candidate.evaluate("el => el.click()")
                    clicked = True
                except PlaywrightError as error:
                    last_error = error
            if not clicked and is_checkable:
                try:
                    await candidate.click(
                        force=True,
                        timeout=min(self._action_timeout_ms, 2000),
                    )
                    clicked = True
                except PlaywrightError as error:
                    last_error = error
            if clicked:
                self._covered_counts.pop(
                    self._element_covered_key(element),
                    None,
                )
                return
            raise self._covered_action_error(
                element=element,
                original_error=original_error,
                cause=last_error or cause,
                attempted_fallback=True,
            )
        finally:
            if handle is not None:
                try:
                    await handle.dispose()
                except PlaywrightError:
                    pass

    async def _probe_validation_after_submit(
        self,
        *,
        before_url: str,
    ) -> list[AlertDescriptor]:
        """提交/保存类点击后未导航时提取字段级校验信息。"""
        if self.current_url != before_url:
            return []
        try:
            alerts = await self._alert_extractor.extract_validation(
                self.page
            )
        except Exception as error:  # noqa: BLE001
            logger.debug("提取表单校验信息失败：{}", error)
            return []
        if not alerts:
            return []
        existing = list(self._last_alerts)
        existing_texts = [alert.text for alert in existing]
        added: list[AlertDescriptor] = []
        for alert in alerts:
            raw = alert.text.replace("页面校验失败：", "", 1)
            if any(
                alert.text in text or (raw and raw in text)
                for text in existing_texts
            ):
                continue
            existing_texts.append(alert.text)
            added.append(alert)
        if added:
            self._last_alerts = [*existing, *added]
        return added

    @staticmethod
    def _is_submit_like(element: ElementDescriptor) -> bool:
        """判断点击目标是否可能提交表单。"""
        type_value = str(element.type or "").lower()
        tag = str(element.tag or "").lower()
        if type_value == "submit":
            return True
        if tag == "button" and type_value in {"", "submit"}:
            return True
        if tag == "input" and type_value == "submit":
            return True
        return False

    @staticmethod
    def _editor_text_preview(value: str, limit: int = 80) -> str:
        """生成富文本内容校验错误中的短文本预览。"""
        text = " ".join(str(value or "").split())
        if len(text) <= limit:
            return text
        return text[:limit] + "…"

    async def _editable_handle(self, locator: Locator) -> ElementHandle | None:
        """在元素所属 frame 内解析真正可编辑的节点句柄。"""
        try:
            handle = await locator.evaluate_handle(_EDITABLE_TARGET_JS)
        except PlaywrightError:
            return None
        element_handle = handle.as_element()
        if element_handle is None:
            try:
                await handle.dispose()
            except PlaywrightError:
                pass
            return None
        return element_handle

    async def _resolve_editor_target(
        self,
        element: ElementDescriptor,
        locator: Locator,
    ) -> ElementHandle | None:
        """解析富文本输入应写入的真正可编辑节点。

        按 DOM 语义查找目标自身或最近祖先的 ``contenteditable``、所属
        frame 可编辑的 ``body``/祖先，以及 ``document.designMode=on``；
        描述符指向编辑器内部子节点时回溯到该 frame 内的可编辑容器。
        """
        editable = await self._editable_handle(locator)
        if editable is not None:
            return editable
        frame = self._frame_by_index(element.frame_index)
        selectors: list[str] = []
        if element.css_path:
            selectors.append(element.css_path)
        if element.xpath:
            xpath_value = element.xpath
            if not xpath_value.startswith(("/", "(", ".")):
                xpath_value = "/" + xpath_value
            selectors.append(f"xpath={xpath_value}")
        for selector in selectors:
            try:
                candidate = frame.locator(selector)
                if await candidate.count() != 1:
                    continue
                editable = await self._editable_handle(candidate.first)
                if editable is not None:
                    return editable
            except PlaywrightError:
                continue
        return None

    @staticmethod
    async def _read_editor_text(locator: ElementHandle) -> str:
        """读取可编辑节点当前文本内容。"""
        return str(
            await locator.evaluate(
                "el => String(el.textContent || '')"
            )
        )

    async def _editor_text_matches(
        self,
        locator: ElementHandle,
        text: str,
    ) -> bool:
        """对比可编辑节点文本与期望值（忽略空白折叠差异）。"""
        try:
            actual = await self._read_editor_text(locator)
        except PlaywrightError:
            return False
        return " ".join(actual.split()) == " ".join(text.split())

    async def _verify_editor_text(
        self,
        locator: ElementHandle,
        expected: str,
        *,
        element: ElementDescriptor,
    ) -> None:
        """在元素所属 frame 内读取内容校验写入结果，失败时抛出清晰错误。"""
        try:
            actual = await self._read_editor_text(locator)
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=(
                    f"富文本写入校验失败：无法读取元素 {element.ref}"
                    f"（{element.name}）的内容：{error}"
                ),
            ) from error
        if " ".join(actual.split()) != " ".join(expected.split()):
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=(
                    f"富文本写入校验失败：元素 {element.ref}"
                    f"（{element.name}）期望 "
                    f"{self._editor_text_preview(expected)!r}，实际 "
                    f"{self._editor_text_preview(actual)!r}"
                ),
            )

    async def _native_write_editor(
        self,
        locator: ElementHandle,
        text: str,
        *,
        clear_first: bool,
    ) -> None:
        """直接在可编辑节点写入文本并派发 input/change 事件。"""
        await locator.evaluate(
            """(el, options) => {
              try {
                el.focus();
              } catch (error) {}
              if (options.clearFirst) {
                el.textContent = options.text;
              } else {
                const doc = el.ownerDocument || document;
                el.appendChild(doc.createTextNode(options.text));
              }
              try {
                el.dispatchEvent(new InputEvent('input', {
                  bubbles: true,
                  inputType: 'insertText',
                  data: options.text,
                }));
              } catch (error) {
                el.dispatchEvent(new Event('input', {bubbles: true}));
              }
              el.dispatchEvent(new Event('change', {bubbles: true}));
            }""",
            {"text": text, "clearFirst": clear_first},
        )

    async def _input_rich_editor(
        self,
        locator: ElementHandle,
        text: str,
        *,
        element: ElementDescriptor,
        clear_first: bool = True,
    ) -> None:
        """在元素所属 frame 内写入富文本内容并校验结果。

        优先使用 Playwright ``fill``（支持 contenteditable）；失败或校验
        不一致时，在相同 frame 内原生写入文本并派发 ``input``/``change``
        事件兜底。不依赖全局 ``page.keyboard`` 焦点写入 iframe 编辑器。
        """
        if clear_first:
            try:
                await locator.fill(
                    text,
                    timeout=self._action_timeout_ms,
                )
            except PlaywrightError as error:
                logger.debug("富文本编辑器 fill 失败，改用原生写入：{}", error)
            else:
                if await self._editor_text_matches(locator, text):
                    return
                logger.debug("富文本编辑器 fill 后内容校验不一致，改用原生写入")
            await self._native_write_editor(
                locator,
                text,
                clear_first=True,
            )
            await self._verify_editor_text(
                locator,
                text,
                element=element,
            )
            return
        previous = await self._read_editor_text(locator)
        await self._native_write_editor(
            locator,
            text,
            clear_first=False,
        )
        await self._verify_editor_text(
            locator,
            previous + text,
            element=element,
        )

    async def _locator_is_attached(self, locator: Locator) -> bool:
        """判断定位器指向的元素是否仍连接在 DOM 中。"""
        try:
            return bool(
                await locator.evaluate(
                    "el => Boolean(el && el.isConnected)"
                )
            )
        except PlaywrightError:
            return False

    async def _ensure_input_ready(self, locator: Locator) -> None:
        """输入前滚动到可见并等待元素稳定（两帧 rAF）。"""
        try:
            await locator.scroll_into_view_if_needed(
                timeout=min(self._action_timeout_ms, 3000)
            )
        except PlaywrightTimeoutError:
            raise
        except PlaywrightError:
            pass
        await locator.wait_for(
            state="visible",
            timeout=self._action_timeout_ms,
        )
        try:
            await locator.evaluate(
                """el => new Promise((resolve) => {
                  if (typeof requestAnimationFrame !== 'function') {
                    resolve();
                    return;
                  }
                  requestAnimationFrame(() => {
                    requestAnimationFrame(() => resolve());
                  });
                })"""
            )
        except PlaywrightError:
            pass

    async def _run_input_with_retry(
        self,
        *,
        element: ElementDescriptor,
        locator: Locator,
        action_name: str,
        operation: Callable[[], Awaitable[None]],
    ) -> None:
        """执行输入动作；单次超时后元素仍 attached 时短暂重试一次。"""
        for attempt in range(2):
            try:
                await self._ensure_input_ready(locator)
                await operation()
                return
            except PlaywrightTimeoutError as error:
                if attempt == 0:
                    if not await self._locator_is_attached(locator):
                        raise ActionError(
                            error_type=ErrorType.STALE_REF,
                            message=(
                                f"{action_name}元素 {element.ref}"
                                f"（{element.name}）已从页面移除"
                                "（stale_ref），请刷新快照后重试"
                            ),
                        ) from error
                    await asyncio.sleep(
                        DEFAULT_ACTION_RETRY_DELAY_MS / 1000
                    )
                    continue
                raise ActionError(
                    error_type=ErrorType.TIMEOUT,
                    message=(
                        f"{action_name}元素 {element.ref} 超时："
                        f"{element.name}（已重试 1 次，超时 "
                        f"{self._action_timeout_ms}ms）"
                    ),
                ) from error
            except ActionError:
                raise
            except PlaywrightError as error:
                classified = self._classify_error(str(error))
                if classified is ErrorType.STALE_REF:
                    raise ActionError(
                        error_type=ErrorType.STALE_REF,
                        message=(
                            f"{action_name}元素 {element.ref}"
                            f"（{element.name}）已失效（stale_ref）："
                            f"{error}；请刷新快照后重试"
                        ),
                    ) from error
                raise ActionError(
                    error_type=classified,
                    message=(
                        f"{action_name}元素 {element.ref} 失败：{error}"
                    ),
                ) from error

    async def _find_select2_search_input(
        self,
        *,
        timeout_ms: int = 1000,
        trigger_locator: Locator | None = None,
    ) -> Any | None:
        """在触发器自己的下拉作用域内查找可见可用的搜索输入框。"""
        deadline = time.monotonic() + max(timeout_ms, 0) / 1000.0
        while True:
            candidate = await self._locate_trigger_search_input(
                trigger_locator
            )
            if candidate is not None:
                return candidate
            if time.monotonic() >= deadline:
                return None
            await asyncio.sleep(_CHOICE_POLL_INTERVAL_SECONDS)

    async def _locate_trigger_search_input(
        self,
        trigger_locator: Locator | None,
    ) -> Any | None:
        """解析当前触发器作用域内的搜索输入框。"""
        if trigger_locator is None:
            try:
                candidate = await self._first_visible_clickable(
                    self.page.locator(_OPEN_SELECT2_SEARCH_SELECTOR)
                )
            except PlaywrightError:
                candidate = None
            return candidate
        handle = None
        element = None
        try:
            handle = await trigger_locator.evaluate_handle(
                _FIND_SCOPED_SEARCH_INPUT_JS
            )
            element = handle.as_element()
            if element is not None:
                return _HandleLocator(element)
        except PlaywrightError:
            element = None
        if handle is not None and element is None:
            await self._dispose_handle_safely(handle)
        return None

    async def _fill_search_query(
        self,
        search_input: Any,
        option: str,
    ) -> bool:
        """向触发器自己的搜索输入框写入过滤词并触发输入事件。"""
        try:
            await search_input.fill(
                option,
                timeout=min(self._action_timeout_ms, 2000),
            )
            return True
        except PlaywrightError:
            pass
        try:
            await search_input.evaluate(
                """(el, value) => {
                  const tag = (el.tagName || '').toLowerCase();
                  const prototype = tag === 'textarea'
                    ? HTMLTextAreaElement.prototype
                    : HTMLInputElement.prototype;
                  const descriptor = Object.getOwnPropertyDescriptor(
                    prototype, 'value'
                  );
                  if (descriptor && descriptor.set) {
                    descriptor.set.call(el, String(value));
                  } else {
                    el.value = String(value);
                  }
                  el.dispatchEvent(new Event('input', {bubbles: true}));
                  el.dispatchEvent(new Event('change', {bubbles: true}));
                }""",
                option,
            )
            return True
        except PlaywrightError:
            pass
        try:
            await search_input.press_sequentially(
                option,
                delay=20,
                timeout=min(self._action_timeout_ms, 2000),
            )
            return True
        except PlaywrightError as error:
            logger.debug("下拉搜索框输入失败，继续匹配现有选项：{}", error)
            return False

    async def _wait_options_refresh(
        self,
        *,
        search_input: Any,
        option: str,
        trigger_handle: Any,
        timeout_ms: int,
    ) -> bool:
        """写入搜索词并等待当前下拉的选项列表刷新。"""
        if trigger_handle is None:
            if await self._fill_search_query(search_input, option):
                await asyncio.sleep(_CHOICE_POLL_INTERVAL_SECONDS)
                return True
            return False
        before_texts = await self._collect_scoped_option_texts(
            trigger_handle=trigger_handle,
            limit=30,
        )
        is_filled = await self._fill_search_query(search_input, option)
        if not is_filled:
            return False
        refresh_deadline = (
            time.monotonic() + min(max(timeout_ms, 0), 600) / 1000.0
        )
        while True:
            await asyncio.sleep(_CHOICE_POLL_INTERVAL_SECONDS)
            texts = await self._collect_scoped_option_texts(
                trigger_handle=trigger_handle,
                limit=30,
            )
            if texts != before_texts:
                break
            if time.monotonic() >= refresh_deadline:
                break
        return True

    async def _scroll_own_option_scopes(
        self,
        trigger_handle: Any,
    ) -> bool:
        """在当前触发器自己的选项范围内向下滚动一步。"""
        scopes = await self._option_scope_handles(trigger_handle)
        try:
            for scope in scopes:
                try:
                    moved = bool(
                        await scope.evaluate(_SCROLL_OPTION_SCOPE_JS)
                    )
                except PlaywrightError as error:
                    logger.debug("滚动下拉选项作用域失败：{}", error)
                    moved = False
                if moved:
                    return True
            return False
        finally:
            for scope in scopes:
                await self._dispose_handle_safely(scope)

    async def _is_trigger_expanded(self, trigger_locator: Locator) -> bool:
        """检查触发器/最近 combobox 的 aria-expanded 或展开状态。"""
        try:
            state = await trigger_locator.evaluate(_TRIGGER_EXPANDED_JS)
        except PlaywrightError:
            return False
        return state is True

    async def _wait_trigger_dropdown_open(
        self,
        trigger_locator: Locator,
        *,
        timeout_ms: int,
    ) -> None:
        """点击触发器后短暂等待其自己的下拉作用域出现。"""
        deadline = time.monotonic() + max(timeout_ms, 0) / 1000.0
        while True:
            handle = None
            try:
                handle = await trigger_locator.element_handle()
                if handle is None:
                    has_scope = False
                else:
                    scopes = await self._option_scope_handles(handle)
                    has_scope = bool(scopes)
                    for scope in scopes:
                        await self._dispose_handle_safely(scope)
            except PlaywrightError:
                has_scope = False
            finally:
                await self._dispose_handle_safely(handle)
            if has_scope:
                return
            if time.monotonic() >= deadline:
                return
            await asyncio.sleep(_CHOICE_POLL_INTERVAL_SECONDS)

    async def _resolve_input_locator(
        self,
        element: ElementDescriptor,
        locator: Locator,
    ) -> Locator | None:
        """把非原生输入控件解析为内部/关联的可编辑 input。"""
        try:
            info = await locator.evaluate(_INPUT_LIKE_JS)
        except PlaywrightError as error:
            raise ActionError(
                error_type=self._classify_error(str(error)),
                message=f"解析输入目标 {element.ref} 失败：{error}",
            ) from error
        kind = str(info.get("kind") or "")
        if kind in {"input", "textarea", "select", "contenteditable"}:
            return locator
        candidate = await self._first_visible_clickable(
            locator.locator(_COMPOUND_INPUT_SELECTOR)
        )
        if candidate is not None:
            return candidate
        marker = str(info.get("marker") or "")
        role = str(info.get("role") or "")
        if "select2" in marker or role == "combobox":
            try:
                await locator.click(
                    timeout=min(self._action_timeout_ms, 2000)
                )
            except PlaywrightError:
                try:
                    await locator.click(
                        force=True,
                        timeout=min(self._action_timeout_ms, 2000),
                    )
                except PlaywrightError:
                    pass
            search = await self._find_select2_search_input(
                timeout_ms=min(self._action_timeout_ms, 1500),
                trigger_locator=locator,
            )
            if search is not None:
                return search
        controls = ""
        try:
            controls = await locator.get_attribute("aria-controls") or ""
        except PlaywrightError:
            controls = ""
        if controls:
            try:
                scope = self.page.locator(
                    f'[id="{controls}"]'
                )
                candidate = await self._first_visible_clickable(
                    scope.locator(_COMPOUND_INPUT_SELECTOR)
                )
                if candidate is not None:
                    return candidate
            except PlaywrightError:
                pass
        try:
            parent = locator.locator("xpath=..")
            parent_is_combo = bool(
                await parent.evaluate(
                    """el => {
                      const role = (
                        el.getAttribute('role') || ''
                      ).toLowerCase();
                      const marker = `${el.className || ''} ${el.id || ''}`
                        .toLowerCase();
                      return role === 'combobox' || role === 'listbox'
                        || /select|combo|dropdown|field/.test(marker);
                    }"""
                )
            )
            if parent_is_combo:
                candidate = await self._first_visible_clickable(
                    parent.locator(_COMPOUND_INPUT_SELECTOR)
                )
                if candidate is not None:
                    return candidate
        except PlaywrightError:
            pass
        return None

    async def fill(
        self,
        element: ElementDescriptor,
        text: str,
        *,
        submit: bool = False,
    ) -> None:
        """向输入框填入文本；富文本编辑器优先使用 contenteditable 写入。

        目标为自定义 combobox/Select2 等非原生输入时，先定位内部/关联的
        input 再填写；无法定位时给出改用 choose 或先 click 展开的提示。
        """
        before_url = self.current_url
        resolved = await self._resolve(element, allow_coordinate=False)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=(
                    f"输入框 {element.ref}（{element.name}）无法定位，"
                    "填写动作不使用坐标兜底"
                ),
            )
        locator = resolved.locator
        editor_target = await self._resolve_editor_target(
            element,
            locator,
        )
        input_type = ""
        if editor_target is None:
            target_locator = await self._resolve_input_locator(
                element,
                locator,
            )
            if target_locator is None:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"元素 {element.ref}（{element.name}）不是原生输入框"
                        f"（tag={element.tag or '未知'}），无法直接 fill/type；"
                        "请改用 choose 选择下拉选项，或先 click 展开后操作"
                        "内部输入框"
                    ),
                )
            locator = target_locator
            editor_target = await self._resolve_editor_target(
                element,
                locator,
            )
        if editor_target is None:
            try:
                tag_name = str(
                    await locator.evaluate(
                        "el => (el.tagName || '').toLowerCase()"
                    )
                ).lower()
                if tag_name == "select":
                    raise ActionError(
                        error_type=ErrorType.UNKNOWN,
                        message=(
                            f"元素 {element.ref}（{element.name}）是原生 "
                            "<select>，无法直接 fill；请改用 select 选择选项"
                        ),
                    )
                input_type = (
                    await locator.get_attribute("type") or ""
                ).lower()
            except ActionError:
                raise
            except PlaywrightError as error:
                raise ActionError(
                    error_type=self._classify_error(str(error)),
                    message=f"填写元素 {element.ref} 失败：{error}",
                ) from error

        async def write_value() -> None:
            if editor_target is not None:
                await self._input_rich_editor(
                    editor_target,
                    text,
                    element=element,
                    clear_first=True,
                )
            elif input_type == "range":
                await locator.evaluate(
                    """(element, value) => {
                        const setter = Object.getOwnPropertyDescriptor(
                            HTMLInputElement.prototype,
                            'value'
                        ).set;
                        setter.call(element, String(value));
                        element.dispatchEvent(
                            new Event('input', {bubbles: true})
                        );
                        element.dispatchEvent(
                            new Event('change', {bubbles: true})
                        );
                    }""",
                    text,
                )
            else:
                await locator.fill(
                    text,
                    timeout=self._action_timeout_ms,
                )

        await self._run_input_with_retry(
            element=element,
            locator=locator,
            action_name="填写",
            operation=write_value,
        )
        if submit:
            submit_target = (
                editor_target
                if editor_target is not None
                else locator
            )
            try:
                await submit_target.press(
                    "Enter",
                    timeout=self._action_timeout_ms,
                )
            except PlaywrightError as error:
                raise ActionError(
                    error_type=self._classify_error(str(error)),
                    message=(
                        f"提交元素 {element.ref} 失败：{error}"
                    ),
                ) from error
            await self.wait_for_feedback(
                before_url=before_url,
                timeout_ms=settings.ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS,
            )
            await self._probe_validation_after_submit(
                before_url=before_url
            )

    async def type_text(
        self,
        element: ElementDescriptor,
        text: str,
        *,
        clear_first: bool = True,
        delay_ms: int = 50,
    ) -> None:
        """聚焦后逐字输入；富文本编辑器改用快速写入避免超时。

        非原生 combobox/Select2 会先定位其内部搜索输入框；
        单次超时后在元素仍 attached 时短暂重试一次。
        """
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"输入元素 {element.ref} 无法定位",
            )
        locator = resolved.locator
        editor_target = await self._resolve_editor_target(
            element,
            locator,
        )
        if editor_target is None:
            target_locator = await self._resolve_input_locator(
                element,
                locator,
            )
            if target_locator is None:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"元素 {element.ref}（{element.name}）不是原生输入框"
                        f"（tag={element.tag or '未知'}），无法直接 fill/type；"
                        "请改用 choose 选择下拉选项，或先 click 展开后操作"
                        "内部输入框"
                    ),
                )
            locator = target_locator
            editor_target = await self._resolve_editor_target(
                element,
                locator,
            )
        if editor_target is None:
            try:
                tag_name = str(
                    await locator.evaluate(
                        "el => (el.tagName || '').toLowerCase()"
                    )
                ).lower()
                if tag_name == "select":
                    raise ActionError(
                        error_type=ErrorType.UNKNOWN,
                        message=(
                            f"元素 {element.ref}（{element.name}）是原生 "
                            "<select>，无法直接 type；请改用 select 选择选项"
                        ),
                    )
            except ActionError:
                raise
            except PlaywrightError as error:
                raise ActionError(
                    error_type=self._classify_error(str(error)),
                    message=f"逐字输入元素 {element.ref} 失败：{error}",
                ) from error
        type_timeout = max(
            self._action_timeout_ms,
            len(text) * max(delay_ms, 0) + 2000,
        )

        async def type_value() -> None:
            if editor_target is not None:
                await self._input_rich_editor(
                    editor_target,
                    text,
                    element=element,
                    clear_first=clear_first,
                )
                return
            await locator.click(
                timeout=self._action_timeout_ms,
            )
            if clear_first:
                await locator.fill(
                    "",
                    timeout=self._action_timeout_ms,
                )
            if hasattr(locator, "press_sequentially"):
                await locator.press_sequentially(
                    text,
                    delay=delay_ms,
                    timeout=type_timeout,
                )
            else:
                await locator.type(
                    text,
                    delay=delay_ms,
                    timeout=type_timeout,
                )

        await self._run_input_with_retry(
            element=element,
            locator=locator,
            action_name="逐字输入",
            operation=type_value,
        )

    async def clear_input(self, element: ElementDescriptor) -> None:
        """清空输入框或可编辑区域。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="清空", element=element):
            await resolved.locator.fill(
                "",
                timeout=self._action_timeout_ms,
            )

    async def focus(self, element: ElementDescriptor) -> None:
        """聚焦元素。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="聚焦", element=element):
            await resolved.locator.focus(
                timeout=self._action_timeout_ms,
            )

    async def focus_and_clear(self, element: ElementDescriptor) -> None:
        """聚焦并清空。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="聚焦并清空", element=element):
            await resolved.locator.focus(
                timeout=self._action_timeout_ms,
            )
            await resolved.locator.fill(
                "",
                timeout=self._action_timeout_ms,
            )

    async def erase(self, element: ElementDescriptor, *, chars: int = 1) -> None:
        """删除指定数量的字符。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="删除字符", element=element):
            await resolved.locator.focus(
                timeout=self._action_timeout_ms,
            )
            for _ in range(max(1, chars)):
                await resolved.locator.press(
                    "Backspace",
                    timeout=self._action_timeout_ms,
                )

    async def upload(
        self,
        element: ElementDescriptor,
        files: list[str],
    ) -> None:
        """选择文件上传。

        目标是原生 ``input[type=file]`` 时直接 ``set_input_files``；
        按钮、label 等触发控件则点击并等待 file chooser 后设置文件。
        """
        resolved_paths = [
            Path(file).expanduser().resolve() for file in files
        ]
        missing = [str(path) for path in resolved_paths if not path.is_file()]
        if missing:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"上传文件不存在：{missing}",
            )
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        file_paths = [str(path) for path in resolved_paths]
        with self._action_guard(action_name="上传文件", element=element):
            is_file_input = bool(
                await resolved.locator.evaluate(
                    """el => el.tagName.toLowerCase() === 'input'
                      && String(el.type || '').toLowerCase() === 'file'"""
                )
            )
            if is_file_input:
                await resolved.locator.set_input_files(
                    file_paths,
                    timeout=self._action_timeout_ms,
                )
                return
            try:
                async with self.page.expect_file_chooser(
                    timeout=self._action_timeout_ms
                ) as chooser_info:
                    await resolved.locator.click(
                        timeout=self._action_timeout_ms,
                    )
                chooser = await chooser_info.value
            except PlaywrightTimeoutError as error:
                raise ActionError(
                    error_type=ErrorType.TIMEOUT,
                    message=(
                        f"上传元素 {element.ref} 未弹出文件选择器"
                        f"（超时 {self._action_timeout_ms}ms）"
                    ),
                ) from error
            except PlaywrightError as error:
                raise ActionError(
                    error_type=self._classify_error(str(error)),
                    message=f"上传元素 {element.ref} 等待文件选择器失败：{error}",
                ) from error
            await chooser.set_files(
                file_paths,
                timeout=self._action_timeout_ms,
            )

    async def download(
        self,
        element: ElementDescriptor,
        *,
        filename: str | None = None,
        timeout_ms: int = DEFAULT_DOWNLOAD_TIMEOUT_MS,
    ) -> dict:
        """点击目标元素并保存触发的下载文件。

        :param element: 触发下载的元素。
        :param filename: 指定保存文件名；省略时使用页面建议文件名。
        :param timeout_ms: 等待下载事件超时毫秒数。
        :return: 下载记录（保存路径、文件名、来源 URL、大小、耗时）。
        """
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"下载目标 {element.ref} 无法定位",
            )
        started = time.monotonic()
        try:
            async with self.page.expect_download(
                timeout=timeout_ms
            ) as download_info:
                await resolved.locator.click(
                    timeout=self._action_timeout_ms,
                )
            download = await download_info.value
        except PlaywrightTimeoutError as error:
            raise ActionError(
                error_type=ErrorType.TIMEOUT,
                message=(
                    f"点击下载元素 {element.ref} 后等待下载事件超时"
                    f"（{timeout_ms}ms）：未触发下载"
                ),
            ) from error
        except PlaywrightError as error:
            raise ActionError(
                error_type=self._classify_error(str(error)),
                message=f"下载元素 {element.ref} 失败：{error}",
            ) from error
        suggested = str(download.suggested_filename or "")
        requested = filename or suggested or "download"
        safe_name = _sanitize_filename(requested)
        target_dir = (
            self._download_dir
            if self._download_dir is not None
            else Path(settings.ARTEMIS_WEB_DOWNLOAD_DIR)
        )
        target_dir.mkdir(parents=True, exist_ok=True)
        target = _unique_download_path(target_dir, safe_name)
        try:
            await download.save_as(str(target))
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"保存下载文件失败：{error}",
            ) from error
        duration_ms = int((time.monotonic() - started) * 1000)
        try:
            size: int | None = target.stat().st_size
        except OSError:
            size = None
        record = {
            "filename": target.name,
            "path": str(target),
            "suggested_filename": suggested,
            "url": download.url,
            "size": size,
            "duration_ms": duration_ms,
            "timestamp": time.time(),
        }
        self._downloads.append(record)
        return record

    async def long_press(
        self,
        element: ElementDescriptor,
        *,
        duration_ms: int = 800,
    ) -> None:
        """长按元素。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="长按", element=element):
            await resolved.locator.click(
                delay=duration_ms,
                timeout=self._action_timeout_ms,
            )

    async def double_click(self, element: ElementDescriptor) -> None:
        """双击元素。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="双击", element=element):
            await resolved.locator.dblclick(
                timeout=self._action_timeout_ms,
            )

    async def right_click(self, element: ElementDescriptor) -> None:
        """右键点击元素。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="右键", element=element):
            await resolved.locator.click(
                button="right",
                timeout=self._action_timeout_ms,
            )

    async def drag(
        self,
        from_element: ElementDescriptor,
        to_element: ElementDescriptor,
        *,
        duration_ms: int = 500,
    ) -> None:
        """把元素拖拽到另一个元素。"""
        from_resolved = await self._resolve(from_element)
        to_resolved = await self._resolve(to_element)
        if from_resolved.locator is None or to_resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message="拖拽源或目标无法定位",
            )
        with self._action_guard(action_name="拖拽", element=from_element):
            await from_resolved.locator.drag_to(
                to_resolved.locator,
                timeout=self._action_timeout_ms,
            )

    async def swipe(
        self,
        *,
        element: ElementDescriptor | None = None,
        direction: str = "up",
        distance_percent: int = 60,
        duration_ms: int = 500,
    ) -> None:
        """执行页面或容器滑动手势。"""
        if element is not None:
            resolved = await self._resolve(element)
            if resolved.locator is None:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"元素 {element.ref} 无法定位",
                )
            box = await resolved.locator.bounding_box()
            if not box:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"元素 {element.ref} 没有可用包围盒",
                )
            offset_x, offset_y = await self._frame_offset(
                resolved.frame_index
            )
            center_x = box["x"] + box["width"] / 2 + offset_x
            center_y = box["y"] + box["height"] / 2 + offset_y
            half_width = box["width"] * distance_percent / 200
            half_height = box["height"] * distance_percent / 200
        else:
            viewport = self.page.viewport_size or {
                "width": self._viewport_width,
                "height": self._viewport_height,
            }
            center_x = viewport["width"] / 2
            center_y = viewport["height"] / 2
            half_width = viewport["width"] * distance_percent / 200
            half_height = viewport["height"] * distance_percent / 200

        if direction == "up":
            start = (center_x, center_y + half_height)
            end = (center_x, center_y - half_height)
        elif direction == "down":
            start = (center_x, center_y - half_height)
            end = (center_x, center_y + half_height)
        elif direction == "left":
            start = (center_x + half_width, center_y)
            end = (center_x - half_width, center_y)
        else:
            start = (center_x - half_width, center_y)
            end = (center_x + half_width, center_y)

        steps = max(1, int(duration_ms / 30))
        with self._action_guard(action_name="滑动", element=element):
            await self.page.mouse.move(*start)
            await self.page.mouse.down()
            await self.page.mouse.move(*end, steps=steps)
            await self.page.mouse.up()

    async def history(self, direction: str) -> None:
        """浏览器前进/后退。"""
        with self._action_guard(action_name="浏览历史"):
            if direction == "back":
                await self.page.go_back()
            else:
                await self.page.go_forward()

    async def reload(self) -> None:
        """刷新页面。"""
        with self._action_guard(action_name="刷新页面"):
            await self.page.reload(wait_until="domcontentloaded")
        await self._auto_dismiss_overlays()

    async def list_tabs(self) -> list[dict]:
        """列出所有标签页。"""
        tabs: list[dict] = []
        for index, page in enumerate(self.context.pages):
            try:
                title = await page.title()
            except Exception:  # noqa: BLE001
                title = ""
            tabs.append(
                {
                    "index": index,
                    "url": page.url,
                    "title": title,
                    "is_active": page is self.page,
                }
            )
        return tabs

    async def new_tab(self, url: str | None = None):
        """新建标签页并切换过去。"""
        previous_page = self._page
        new_page = await self.context.new_page()
        new_page.set_default_timeout(self._timeout_ms)
        self._attach_page_listeners(new_page)
        self._remember_page_video(new_page)
        if (
            previous_page is not None
            and previous_page is not new_page
            and not self._is_page_closed(previous_page)
        ):
            self._page_openers.setdefault(id(new_page), previous_page)
        if url:
            await new_page.goto(url, wait_until="domcontentloaded")
        self._page = new_page
        return new_page

    async def switch_tab(self, index: int) -> None:
        """切换到指定标签页。"""
        pages = self.context.pages
        if not 0 <= index < len(pages):
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"标签页索引越界：{index}",
            )
        # 显式切换优先，作废尚未完成的新页自动切换任务。
        self._page_switch_token += 1
        self._page = pages[index]
        await self._page.bring_to_front()

    async def close_tab(self, index: int | None = None) -> None:
        """关闭指定标签页；关闭活动页时优先回退到 opener。"""
        pages = self.context.pages
        if len(pages) <= 1:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message="不能关闭最后一个标签页",
            )
        if index is None:
            target = self.page
        elif 0 <= index < len(pages):
            target = pages[index]
        else:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"标签页索引越界：{index}",
            )
        was_active = target is self._page
        await target.close()
        # 关闭事件可能已由监听器处理；这里兜底确保活动页状态正确。
        self._on_page_close(target)
        if was_active and (
            self._page is None
            or self._page is target
            or self._is_page_closed(self._page)
        ):
            self._page = self._pick_fallback_page(exclude=target)

    async def wait_for(
        self,
        *,
        kind: str,
        element: ElementDescriptor | None = None,
        value: str | None = None,
        seconds: float = 1.0,
        timeout_ms: int = 5000,
        status: int | None = None,
        method: str | None = None,
    ) -> None:
        """等待时间或页面条件。"""
        if kind == "seconds":
            await asyncio.sleep(max(0.0, seconds))
            return
        if kind == "network_idle":
            with self._action_guard(action_name="等待网络空闲"):
                await self.page.wait_for_load_state(
                    "networkidle",
                    timeout=timeout_ms,
                )
            return
        if kind == "url":
            with self._action_guard(action_name="等待 URL"):
                await self.page.wait_for_url(
                    f"**{value or ''}**",
                    timeout=timeout_ms,
                )
            return
        if kind == "response":
            await self._wait_for_response(
                pattern=value or "",
                status=status,
                method=method,
                timeout_ms=timeout_ms,
            )
            return
        if kind in ("element_visible", "element_hidden"):
            if element is None:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"等待条件 {kind} 缺少目标元素",
                )
            resolved = await self._resolve(element)
            if resolved.locator is None:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"元素 {element.ref} 无法定位",
                )
            state = (
                "visible"
                if kind == "element_visible"
                else "hidden"
            )
            with self._action_guard(
                action_name="等待元素",
                element=element,
            ):
                await resolved.locator.wait_for(
                    state=state,
                    timeout=timeout_ms,
                )
            return
        if kind == "text":
            with self._action_guard(action_name="等待文本"):
                await self.page.get_by_text(
                    value or "",
                    exact=False,
                ).first.wait_for(
                    state="visible",
                    timeout=timeout_ms,
                )
            return
        raise ActionError(
            error_type=ErrorType.UNKNOWN,
            message=f"未知等待条件：{kind}",
        )

    @staticmethod
    def _response_matches(
        record: dict,
        *,
        pattern: str,
        status: int | None = None,
        method: str | None = None,
    ) -> bool:
        """判断响应记录是否满足 URL/状态码/方法条件。"""
        if record.get("status") is None:
            return False
        if not _match_url_pattern(pattern, str(record.get("url") or "")):
            return False
        if status is not None and record.get("status") != status:
            return False
        if method is not None:
            record_method = str(record.get("method") or "").upper()
            if record_method != method.upper():
                return False
        return True

    def find_latest_response(self, *, url_pattern: str) -> dict | None:
        """在缓冲区中查找最近一条 URL 匹配的响应记录。"""
        for record in reversed(self._network_records):
            if _match_url_pattern(
                url_pattern,
                str(record.get("url") or ""),
            ):
                return dict(record)
        return None

    async def _wait_for_response(
        self,
        *,
        pattern: str,
        status: int | None,
        method: str | None,
        timeout_ms: int,
    ) -> dict:
        """等待 URL/状态码/方法匹配的网络响应，先检查已有缓冲区。"""
        if not pattern:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message="wait(kind='response') 缺少 URL 匹配模式 value",
            )
        deadline = time.monotonic() + max(0, timeout_ms) / 1000
        while True:
            for record in reversed(self._network_records):
                if self._response_matches(
                    record,
                    pattern=pattern,
                    status=status,
                    method=method,
                ):
                    return dict(record)
            if time.monotonic() >= deadline:
                break
            await asyncio.sleep(
                DEFAULT_RESPONSE_POLL_INTERVAL_MS / 1000
            )
        observed = [
            record
            for record in self._network_records
            if _match_url_pattern(
                pattern,
                str(record.get("url") or ""),
            )
        ][-5:]
        conditions = [f"url~{pattern}"]
        if status is not None:
            conditions.append(f"status={status}")
        if method is not None:
            conditions.append(f"method={method}")
        if observed:
            observed_text = "；".join(
                f"{item.get('url')} "
                f"[{item.get('method')} "
                f"{item.get('status')}]"
                for item in observed
            )
            hint = f"已观察到的匹配 URL：{observed_text}"
        else:
            recent = list(self._network_records)[-5:]
            recent_text = "；".join(
                f"{item.get('url')} "
                f"[{item.get('method')} "
                f"{item.get('status')}]"
                for item in recent
            )
            hint = (
                "已观察到的匹配 URL：无"
                + (f"；最近响应：{recent_text}" if recent_text else "")
            )
        raise ActionError(
            error_type=ErrorType.TIMEOUT,
            message=(
                f"等待响应超时（{timeout_ms}ms，条件 "
                f"{' '.join(conditions)}）：{hint}"
            ),
        )

    async def read(
        self,
        *,
        kind: str,
        element: ElementDescriptor | None = None,
        attribute: str | None = None,
        frame_index: int | None = None,
    ) -> str:
        """读取页面或元素信息。

        :param kind: 读取类型。
        :param element: 目标元素；页面级读取时为空。
        :param attribute: 读取属性名。
        :param frame_index: 读取 iframe 正文/表格时的 frame 序号。
        """
        if kind == "title":
            return await self.page.title()
        if kind == "url":
            return self.page.url
        if kind == "alerts":
            alerts = await self.get_alerts()
            if not alerts:
                return ""
            return "\n".join(
                f"[{alert.level}] {alert.text}" for alert in alerts
            )
        if kind == "downloads":
            return json.dumps(self._downloads, ensure_ascii=False)
        if kind == "native_dialogs":
            return json.dumps(self._dialog_events, ensure_ascii=False)
        if kind == "responses":
            recent = list(self._network_records)[
                -DEFAULT_RESPONSE_SUMMARY_LIMIT:
            ]
            return json.dumps(recent, ensure_ascii=False)
        if kind == "frame":
            if frame_index is not None:
                self._require_frame_by_index(frame_index)
            frames = await self.collect_frames(include_srcdoc_full=True)
            if frame_index is not None:
                matched = [
                    frame
                    for frame in frames
                    if frame.frame_index == frame_index
                ]
                if not matched:
                    total = len(self.page.frames)
                    max_index = total - 1 if total > 0 else 0
                    raise ActionError(
                        error_type=ErrorType.NOT_FOUND,
                        message=(
                            f"frame_index={frame_index} 不存在：当前页面共有 "
                            f"{total} 个 frame，可用索引范围为 "
                            f"0–{max_index}；请刷新快照或等待 iframe 加载后重试"
                        ),
                    )
                frames = matched
            return json.dumps(
                [frame.model_dump() for frame in frames],
                ensure_ascii=False,
            )
        if kind == "attribute" and element is None and frame_index is not None:
            if not attribute:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        "读取属性缺少 attribute；必须提供 attribute 字段，"
                        '例如 {"action": "read", "kind": "attribute", '
                        '"frame_index": 1, "attribute": "src"}'
                    ),
                )
            frame = self._require_frame_by_index(frame_index)
            if frame == self.page.main_frame:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message="主页面没有 iframe 元素属性",
                )
            with self._action_guard(action_name="读取 iframe 属性"):
                frame_element = await frame.frame_element()
                return (
                    await frame_element.get_attribute(attribute)
                ) or ""
        if kind == "text" and element is None:
            if frame_index is not None:
                frame = self._require_frame_by_index(frame_index)
                with self._action_guard(action_name="读取页面正文"):
                    page_text = await frame.evaluate(_MODAL_TEXT_JS)
                return str(page_text)[:10000]
            with self._action_guard(action_name="读取页面正文"):
                page_text = await self.page.main_frame.evaluate(
                    _MODAL_TEXT_JS
                )
            body_text = str(page_text)[:10000]
            frames_summary = await self._collect_child_frames_text_summary()
            if not frames_summary:
                return body_text
            return f"{body_text}\n\n{frames_summary}"
        if kind == "table":
            frame = (
                self._require_frame_by_index(frame_index)
                if frame_index is not None
                else self.page.main_frame
            )
            with self._action_guard(action_name="读取表格"):
                table_text = await frame.evaluate(_TABLE_TEXT_JS)
            return str(table_text)[:6000]
        if element is None:
            if kind == "count":
                return str(await self.page.locator("body *").count())
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"读取条件 {kind} 缺少目标元素",
            )
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        locator = resolved.locator
        with self._action_guard(action_name="读取", element=element):
            if kind == "text":
                return await locator.inner_text()
            if kind == "value":
                is_form_control = bool(
                    await locator.evaluate(
                        """el => ['input', 'textarea', 'select']
                          .includes((el.tagName || '').toLowerCase())"""
                    )
                )
                if is_form_control:
                    return await locator.input_value()
                return str(
                    await locator.evaluate(_READ_VALUE_FALLBACK_JS)
                )
            if kind == "attribute":
                if not attribute:
                    raise ActionError(
                        error_type=ErrorType.UNKNOWN,
                        message=(
                            "读取属性缺少 attribute；必须提供 attribute 字段，"
                            '例如 {"action": "read", "kind": "attribute", '
                            '"ref": "e1", "attribute": "id"}'
                        ),
                    )
                return (await locator.get_attribute(attribute)) or ""
            if kind == "count":
                return str(await locator.count())
        raise ActionError(
            error_type=ErrorType.UNKNOWN,
            message=f"未知读取类型：{kind}",
        )

    @staticmethod
    def _truncate_frame_summary_text(text: str, limit: int) -> str:
        """按单 frame 文本上限截断摘要文本。"""
        if limit <= 0:
            return ""
        if len(text) <= limit:
            return text
        if limit == 1:
            return "…"
        return text[: limit - 1] + "…"

    async def _collect_child_frames_text_summary(self) -> str:
        """收集可见子 frame 的文本摘要（跨域或读取失败静默跳过）。"""
        parts: list[str] = []
        used_chars = 0
        for frame_index, frame in enumerate(self.page.frames):
            if frame == self.page.main_frame or frame_index == 0:
                continue
            separator_chars = 1 if parts else 0
            prefix = f"[frame={frame_index}] "
            available = (
                DEFAULT_FRAMES_TEXT_TOTAL_LIMIT
                - used_chars
                - separator_chars
                - len(prefix)
            )
            if available <= 0:
                break
            try:
                frame_element = await frame.frame_element()
                if not await frame_element.is_visible():
                    continue
            except Exception as error:  # noqa: BLE001
                logger.debug(
                    "跳过不可见或无法访问的子 frame：frame_index={}, error={}",
                    frame_index,
                    error,
                )
                continue
            try:
                raw_text = await frame.evaluate(_MODAL_TEXT_JS)
            except Exception as error:  # noqa: BLE001
                logger.debug(
                    "读取子 frame 文本失败，已跳过：frame_index={}, error={}",
                    frame_index,
                    error,
                )
                continue
            text = " ".join(str(raw_text or "").split())
            if not text:
                continue
            text_limit = min(
                DEFAULT_FRAME_TEXT_SUMMARY_LIMIT,
                available,
            )
            truncated = self._truncate_frame_summary_text(
                text,
                text_limit,
            )
            if not truncated:
                continue
            line = f"{prefix}{truncated}"
            parts.append(line)
            used_chars += separator_chars + len(line)
        return "\n".join(parts)

    async def _ensure_not_covered(
        self,
        element: ElementDescriptor,
    ) -> None:
        """目标被弹窗遮挡时快速返回 covered，而不是等待超时。"""
        if element.bbox is None:
            return
        frame = self._frame_by_index(element.frame_index)
        point_x = element.bbox.x + element.bbox.width / 2
        point_y = element.bbox.y + element.bbox.height / 2
        xpath_value = element.xpath
        if xpath_value and not xpath_value.startswith(("/", "(", ".")):
            xpath_value = "/" + xpath_value
        cover_script = (
            "({x, y, selector, xpath}) => {"
            + _MODAL_DETECTION_JS
            + r"""
              const hit = document.elementFromPoint(x, y);
              if (!hit) return null;
              const modal = artemisFindTopModal();
              if (!modal) return null;
              let layer = modal;
              let ancestor = modal.parentElement;
              while (ancestor && ancestor !== document.body) {
                let ancestorStyle = null;
                try {
                  ancestorStyle = window.getComputedStyle(ancestor);
                } catch (error) {
                  ancestorStyle = null;
                }
                if (
                  ancestorStyle
                  && (ancestorStyle.position === 'fixed'
                    || ancestorStyle.position === 'absolute')
                ) {
                  layer = ancestor;
                }
                ancestor = ancestor.parentElement;
              }
              let target = null;
              if (xpath) {
                try {
                  target = document.evaluate(
                    xpath,
                    document,
                    null,
                    XPathResult.FIRST_ORDERED_NODE_TYPE,
                    null
                  ).singleNodeValue;
                } catch (error) {
                  target = null;
                }
              } else if (selector) {
                target = document.querySelector(selector);
              }
              if (!target) return null;
              if (
                target === hit
                || target.contains(hit)
                || target.contains(modal)
              ) {
                return null;
              }
              if (!modal.contains(hit) && !layer.contains(hit)) {
                return null;
              }
              return (
                modal.innerText
                || modal.getAttribute('aria-label')
                || 'dialog'
              ).slice(0, 80);
            }"""
        )
        try:
            modal_text = await frame.evaluate(
                cover_script,
                {
                    "x": point_x,
                    "y": point_y,
                    "selector": element.css_path,
                    "xpath": xpath_value,
                },
            )
        except Exception:  # noqa: BLE001
            return
        if modal_text:
            raise ActionError(
                error_type=ErrorType.COVERED,
                message=(
                    f"目标 {element.ref} 被弹窗遮挡"
                    f"（{modal_text}），请操作弹窗内元素"
                ),
            )

    async def is_visible(self, element: ElementDescriptor) -> bool:
        """检查元素是否可见；隐藏或已不存在的元素返回 False。"""
        try:
            resolved = await self._resolve(element)
        except ActionError as error:
            if error.error_type in {
                ErrorType.NOT_VISIBLE,
                ErrorType.NOT_FOUND,
                ErrorType.STALE_REF,
            }:
                return False
            raise
        if resolved.locator is None:
            return False
        with self._action_guard(
            action_name="可见性检查",
            element=element,
        ):
            return await resolved.locator.is_visible()

    async def is_checked(self, element: ElementDescriptor) -> bool:
        """检查元素是否被勾选。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="勾选检查", element=element):
            if await self._is_native_checkable(resolved.locator):
                return await resolved.locator.is_checked()
            state = await self._read_checked_state(resolved.locator)
            if state is None:
                label = element.name or element.tag or element.ref
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"无法判断元素 {element.ref}（{label}）的勾选状态："
                        "该元素既不是原生 checkbox/radio，也没有 "
                        "aria-checked 或 checked/selected/active 标记，"
                        "无法确定当前状态；请检查元素定位或改用可识别的"
                        "勾选控件"
                    ),
                )
            return state

    async def is_enabled(self, element: ElementDescriptor) -> bool:
        """检查元素是否可用。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="可用性检查", element=element):
            return await resolved.locator.is_enabled()

    async def screenshot(
        self,
        *,
        path: Path,
        full_page: bool = False,
    ) -> Path:
        """截图并保存。"""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._action_guard(action_name="截图"):
            await self.page.screenshot(
                path=str(path),
                full_page=full_page,
            )
        return path

    async def eval_js(
        self,
        *,
        script: str,
        element: ElementDescriptor | None = None,
    ) -> str:
        """执行 JS，默认关闭。"""
        if not settings.ALLOW_EVAL_JS:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message="eval_js 未启用，请设置 ALLOW_EVAL_JS=true",
            )
        if element is not None:
            resolved = await self._resolve(element)
            if resolved.locator is None:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"元素 {element.ref} 无法定位",
                )
            result = await resolved.locator.evaluate(script)
        else:
            result = await self.page.evaluate(script)
        if isinstance(result, str):
            return result
        return json.dumps(result, ensure_ascii=False)

    async def select(
        self,
        element: ElementDescriptor,
        value: str | None = None,
        *,
        by: str = "value",
        label: str | None = None,
        index: int | None = None,
    ) -> None:
        """选择下拉选项，支持 value/label/index。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法使用坐标选择下拉项",
            )
        has_value = value is not None and bool(str(value).strip())
        has_label = label is not None and bool(str(label).strip())
        if by == "value":
            if not has_value:
                hint = (
                    '；检测到已提供 label，可设置 by="label" 使用 label 选择'
                    if has_label
                    else '；请提供 value，或改用 by="label"/by="index"'
                )
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f'select(by="value") 缺少 value 字段{hint}',
                )
            option = {"value": value}
        elif by == "label":
            if not has_label:
                hint = (
                    '；检测到已提供 value，请把选项文本放入 label 字段'
                    '（by="label"），或设置 by="value"'
                    if has_value
                    else '；请提供 label，或改用 by="value"/by="index"'
                )
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f'select(by="label") 缺少 label 字段{hint}',
                )
            option = {"label": label}
        else:
            if index is None:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        'select(by="index") 缺少 index 字段；'
                        "请提供从 0 开始的 index"
                    ),
                )
            option = {"index": index}
        is_native_select = True
        try:
            is_native_select = bool(
                await resolved.locator.evaluate(
                    "el => (el.tagName || '').toLowerCase() === 'select'"
                )
            )
        except PlaywrightError:
            is_native_select = True
        try:
            with self._action_guard(action_name="选择下拉项", element=element):
                await resolved.locator.select_option(
                    **option,
                    timeout=self._action_timeout_ms,
                )
        except ActionError as error:
            if not is_native_select:
                hint = (
                    "目标元素不是原生 <select>；自定义下拉请改用 choose，"
                    "或先 click 展开后按 option 选择"
                )
                if hint not in error.message:
                    error.message = f"{error.message}；{hint}"
            raise

    async def _first_visible_clickable(
        self,
        locator: Locator,
        *,
        exclude_handle: Any = None,
    ) -> Locator | None:
        """返回第一个可见、可用的候选元素定位器。"""
        items = await self._collect_visible_clickables(
            locator,
            exclude_handle=exclude_handle,
            limit=1,
        )
        return items[0] if items else None

    async def _collect_visible_clickables(
        self,
        locator: Locator,
        *,
        exclude_handle: Any = None,
        limit: int = 100,
    ) -> list[Locator]:
        """收集可见、可用且非触发元素的候选定位器。"""
        items: list[Locator] = []
        try:
            count = await locator.count()
        except PlaywrightError:
            return items
        for index in range(min(count, limit)):
            candidate = locator.nth(index)
            try:
                if not await candidate.is_visible():
                    continue
                if not await candidate.is_enabled():
                    continue
                if (
                    await candidate.get_attribute("aria-disabled")
                ) == "true":
                    continue
                disabled_like = await candidate.evaluate(
                    "(el) => {"
                    " const cls = String("
                    "el.getAttribute('class') || '').toLowerCase();"
                    " if (cls.includes('select2-results__message'))"
                    " return true;"
                    " if (/(^|[\\s_-])(disabled|is-disabled|forbidden)"
                    "([\\s_-]|$)/.test(cls)) return true;"
                    " const style = window.getComputedStyle(el);"
                    " return style.pointerEvents === 'none';"
                    "}"
                )
                if disabled_like:
                    continue
                if exclude_handle is not None:
                    try:
                        is_trigger = await candidate.evaluate(
                            "(el, trigger) => el === trigger"
                            " || !!(trigger && trigger.contains(el))",
                            exclude_handle,
                        )
                    except PlaywrightError:
                        is_trigger = False
                    if is_trigger:
                        continue
                items.append(candidate)
            except PlaywrightError:
                continue
        return items

    @staticmethod
    async def _dispose_handle_safely(handle: Any) -> None:
        """安全释放 Playwright JS 句柄。"""
        if handle is None:
            return
        try:
            await handle.dispose()
        except Exception:  # noqa: BLE001
            pass

    async def _array_handle_elements(
        self,
        array_handle: Any,
    ) -> list[ElementHandle]:
        """把 JS 数组句柄转换为元素句柄列表，并释放非元素句柄。"""
        elements: list[ElementHandle] = []
        try:
            properties = await array_handle.get_properties()
        except PlaywrightError as error:
            logger.debug("解析选项句柄数组失败：{}", error)
            return elements
        for property_handle in properties.values():
            try:
                element = property_handle.as_element()
            except PlaywrightError:
                element = None
            if element is not None:
                elements.append(element)
            else:
                await self._dispose_handle_safely(property_handle)
        return elements

    async def _option_scope_handles(
        self,
        trigger_handle: Any = None,
    ) -> list[ElementHandle]:
        """查找当前激活的选项区域根节点句柄。"""
        try:
            if trigger_handle is not None:
                array_handle = await trigger_handle.evaluate_handle(
                    _OPTION_SCOPE_JS
                )
            else:
                array_handle = await self.page.evaluate_handle(
                    _OPTION_SCOPE_JS,
                    None,
                )
        except Exception as error:  # noqa: BLE001
            logger.debug("查找下拉选项作用域失败：{}", error)
            return []
        try:
            return await self._array_handle_elements(array_handle)
        finally:
            await self._dispose_handle_safely(array_handle)

    async def _collect_scoped_option_handles(
        self,
        *,
        trigger_handle: Any = None,
        limit: int = 200,
    ) -> list[ElementHandle]:
        """仅从当前激活的选项区域收集可见可点击选项句柄。"""
        scopes = await self._option_scope_handles(trigger_handle)
        if not scopes:
            return []
        try:
            for index, scope in enumerate(scopes):
                array_handle = None
                try:
                    array_handle = await scope.evaluate_handle(
                        _OPTION_CANDIDATES_JS,
                        trigger_handle,
                    )
                    candidates = await self._array_handle_elements(
                        array_handle
                    )
                except Exception as error:  # noqa: BLE001
                    logger.debug("读取下拉选项作用域失败：{}", error)
                    candidates = []
                finally:
                    await self._dispose_handle_safely(array_handle)
                if candidates:
                    for extra in scopes[index + 1:]:
                        await self._dispose_handle_safely(extra)
                    return candidates[:limit]
            return []
        finally:
            for scope in scopes:
                await self._dispose_handle_safely(scope)

    @staticmethod
    async def _option_candidate_text(candidate: Any) -> str:
        """读取选项候选元素的可见文本。"""
        text = ""
        try:
            text = await candidate.inner_text()
        except PlaywrightError:
            text = ""
        if not str(text or "").strip():
            try:
                text = await candidate.get_attribute("aria-label") or ""
            except PlaywrightError:
                text = ""
        return " ".join(str(text or "").split())

    async def _collect_scoped_option_texts(
        self,
        *,
        trigger_handle: Any = None,
        limit: int = DEFAULT_CHOICE_OPTION_LIST_LIMIT,
    ) -> list[str]:
        """仅从当前激活的选项区域收集可见、可点击、非装饰选项文本。"""
        handles = await self._collect_scoped_option_handles(
            trigger_handle=trigger_handle,
            limit=200,
        )
        texts: list[str] = []
        seen: set[str] = set()
        try:
            for handle in handles:
                text = await self._option_candidate_text(handle)
                if not text or text in seen:
                    continue
                seen.add(text)
                texts.append(text)
                if len(texts) >= limit:
                    break
        finally:
            for handle in handles:
                await self._dispose_handle_safely(handle)
        return texts[:limit]

    @staticmethod
    def _normalize_choice_text(value: str) -> str:
        """归一化选项/显示文本用于比较。"""
        return " ".join(str(value or "").split()).lower()

    async def _find_choices_by_text(
        self,
        option: str,
        *,
        exact: bool,
        trigger_handle: Any,
        limit: int = 1,
        exclude_texts: set[str] | None = None,
    ) -> list[tuple[Any, str]]:
        """按可见文本在当前选项作用域内查找候选，优先精确匹配与更短文本。"""
        target = self._normalize_choice_text(option)
        if not target:
            return []
        excluded = {
            self._normalize_choice_text(item)
            for item in (exclude_texts or set())
            if self._normalize_choice_text(item)
        }
        handles = await self._collect_scoped_option_handles(
            trigger_handle=trigger_handle,
            limit=200,
        )
        scored: list[tuple[int, int, int, Any, str]] = []
        for order, item in enumerate(handles):
            item_text = await self._option_candidate_text(item)
            if not item_text:
                continue
            lowered = self._normalize_choice_text(item_text)
            if lowered in excluded:
                continue
            if exact:
                if lowered != target:
                    continue
                score = 3
            else:
                if target not in lowered:
                    continue
                if lowered == target:
                    score = 3
                elif lowered.startswith(target):
                    score = 2
                else:
                    score = 1
            scored.append((score, len(lowered), order, item, item_text))
        scored.sort(key=lambda entry: (-entry[0], entry[1], entry[2]))
        selected = scored[: max(0, limit)]
        selected_ids = {id(entry[3]) for entry in selected}
        for item in handles:
            if id(item) not in selected_ids:
                await self._dispose_handle_safely(item)
        return [(entry[3], entry[4]) for entry in selected]

    async def _find_choice_by_text(
        self,
        option: str,
        *,
        exact: bool,
        trigger_handle: Any,
    ) -> Any | None:
        """按可见文本在当前激活的选项区域内查找单个选项。"""
        matches = await self._find_choices_by_text(
            option,
            exact=exact,
            trigger_handle=trigger_handle,
            limit=1,
        )
        return matches[0][0] if matches else None

    async def _read_trigger_display_value(
        self,
        trigger_locator: Locator,
    ) -> str:
        """读取下拉触发器当前显示值。"""
        try:
            value = await trigger_locator.evaluate(
                _READ_TRIGGER_DISPLAY_JS
            )
        except PlaywrightError:
            return ""
        return " ".join(str(value or "").split())

    def _choice_display_matches(
        self,
        *,
        display_after: str,
        display_before: str,
        target: str,
        exact: bool,
        available_texts: list[str] | None = None,
    ) -> bool:
        """判断点击候选项后的显示值是否与目标一致。

        触发器显示未变化时无法据此确认失效，保持原有成功行为；显示值发生
        变化但与目标不一致（尤其选中了另一个完整候选项）时判定为不一致。
        """
        after = self._normalize_choice_text(display_after)
        before = self._normalize_choice_text(display_before)
        wanted = self._normalize_choice_text(target)
        if not after or not wanted:
            return True
        if after == before:
            return True
        if after == wanted:
            return True
        if exact:
            return False
        if wanted not in after:
            return False
        normalized_available = {
            self._normalize_choice_text(item)
            for item in (available_texts or [])
            if self._normalize_choice_text(item)
        }
        if after in normalized_available and wanted in normalized_available:
            return False
        return True

    async def _check_choice_display(
        self,
        *,
        trigger_locator: Locator,
        display_before: str,
        target: str,
        exact: bool,
        available_texts: list[str],
    ) -> tuple[bool, str]:
        """点击候选项后短暂等待并回读触发器显示值。"""
        await asyncio.sleep(_CHOICE_POLL_INTERVAL_SECONDS)
        display_after = await self._read_trigger_display_value(
            trigger_locator
        )
        is_match = self._choice_display_matches(
            display_after=display_after,
            display_before=display_before,
            target=target,
            exact=exact,
            available_texts=available_texts,
        )
        return is_match, display_after

    @staticmethod
    def _choice_mismatch_message(
        *,
        clicked_text: str,
        display_after: str,
        target: str,
        attempts: int,
    ) -> str:
        """生成候选项点击后显示值不一致的明确错误信息。"""
        return (
            f"choose 已点击候选“{clicked_text or '未知'}”后实际选中值"
            f"“{display_after or '空'}”，期望接近“{target or '未知'}”；"
            f"已尝试 {attempts} 个候选项仍不一致，"
            "请核对候选项文本或使用 exact 精确匹配"
        )

    async def _reopen_trigger_for_choice_retry(
        self,
        *,
        element: ElementDescriptor,
        trigger_locator: Locator,
        timeout_ms: int,
    ) -> None:
        """候选项显示不一致后，必要时重新展开下拉以尝试下一个候选。"""
        try:
            if await self._is_trigger_expanded(trigger_locator):
                return
            handle = None
            has_scope = False
            try:
                handle = await trigger_locator.element_handle()
                if handle is not None:
                    scopes = await self._option_scope_handles(handle)
                    has_scope = bool(scopes)
                    for scope in scopes:
                        await self._dispose_handle_safely(scope)
            except PlaywrightError:
                has_scope = False
            finally:
                await self._dispose_handle_safely(handle)
            if has_scope:
                return
            await self.click(element, wait_feedback=False)
            await self._wait_trigger_dropdown_open(
                trigger_locator,
                timeout_ms=min(max(timeout_ms, 0), 1000),
            )
        except Exception as error:  # noqa: BLE001
            logger.debug("重新打开下拉以重试候选项失败：{}", error)

    async def _collect_available_option_texts(
        self,
        *,
        trigger_handle: Any = None,
        limit: int = DEFAULT_CHOICE_OPTION_LIST_LIMIT,
    ) -> list[str]:
        """收集当前选项区域的真实候选文本，用于 choose 失败提示。"""
        return await self._collect_scoped_option_texts(
            trigger_handle=trigger_handle,
            limit=limit,
        )

    @staticmethod
    def _format_option_list(texts: list[str]) -> str:
        """格式化当前可选选项文本列表。"""
        if not texts:
            return "未检测到可见选项（下拉可能未展开或页面没有可选项）"
        return " / ".join(texts)

    async def _is_select2_trigger(self, locator: Locator) -> bool:
        """判断触发元素是否属于 Select2 容器。"""
        try:
            return bool(
                await locator.evaluate(
                    """el => {
                      const marker = `${el.className || ''} ${el.id || ''}`
                        .toLowerCase();
                      if (marker.includes('select2')) return true;
                      return Boolean(
                        el.closest
                        && el.closest(
                          '.select2-container, .select2-selection'
                        )
                      );
                    }"""
                )
            )
        except PlaywrightError:
            return False

    async def _collect_choice_group_by_index(
        self,
        trigger_handle: Any,
    ) -> list[Any]:
        """按作用域收集当前可见选项元素。"""
        return await self._collect_scoped_option_handles(
            trigger_handle=trigger_handle,
            limit=200,
        )

    async def _click_choice(
        self,
        candidate: Any,
        *,
        fallback_text: str,
    ) -> str:
        """点击选中的下拉选项并返回可读文本。"""
        selected_text = ""
        try:
            selected_text = " ".join((await candidate.inner_text()).split())
        except PlaywrightError:
            selected_text = ""
        if not selected_text:
            try:
                selected_text = (
                    await candidate.get_attribute("aria-label") or ""
                ).strip()
            except PlaywrightError:
                selected_text = ""
        with self._action_guard(action_name="选择自定义下拉选项"):
            await candidate.click(timeout=self._action_timeout_ms)
        await asyncio.sleep(_CHOICE_POLL_INTERVAL_SECONDS)
        return selected_text or fallback_text

    def _descriptor_for_ref(self, ref: str) -> ElementDescriptor | None:
        """在当前/隐藏快照元素中按 ref 查找描述符。"""
        for candidate in [*self._last_refs, *self._hidden_refs]:
            if candidate.ref == ref:
                return candidate
        return None

    async def choose(
        self,
        element: ElementDescriptor,
        *,
        option: str | None = None,
        option_element: ElementDescriptor | None = None,
        option_ref: str | None = None,
        index: int | None = None,
        exact: bool = False,
        timeout_ms: int = DEFAULT_ACTION_TIMEOUT_MS,
    ) -> str:
        """选择自定义下拉/Combobox 选项，返回选中项文本。

        :param element: 下拉触发元素。
        :param option: 按可见选项文本选择。
        :param option_element: 按当前快照中的选项元素选择。
        :param option_ref: 按当前快照中的选项 ref 查找并选择。
        :param index: 按可见选项序号选择（>=0）。
        :param exact: 文本精确匹配还是子串匹配。
        :param timeout_ms: 等待选项出现的超时毫秒数。
        :return: 选中项的可见文本。
        """
        if (
            option is None
            and option_element is None
            and option_ref is None
            and index is None
        ):
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message="choose 需要 option / option_ref / index 之一",
            )
        if option_element is None and option_ref is not None:
            option_element = self._descriptor_for_ref(option_ref)
            if option_element is None:
                raise ActionError(
                    error_type=ErrorType.STALE_REF,
                    message=(
                        f"选项 ref {option_ref} 不在当前快照中，"
                        "请先获取包含该选项的新快照"
                    ),
                )
        trigger = await self._resolve(element, allow_coordinate=False)
        if trigger.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"下拉触发元素 {element.ref} 无法定位",
            )
        try:
            trigger_info = await trigger.locator.evaluate(
                """el => ({
                  tag: (el.tagName || '').toLowerCase(),
                  role: (
                    el.getAttribute('role') || ''
                  ).toLowerCase(),
                })"""
            )
            trigger_tag = str(
                (trigger_info or {}).get("tag") or ""
            ).lower()
            trigger_role = str(
                (trigger_info or {}).get("role") or ""
            ).lower()
        except PlaywrightError:
            trigger_tag = ""
            trigger_role = ""
        if trigger_tag == "select":
            return await self._choose_native_select(
                element=element,
                option=option,
                option_element=option_element,
                index=index,
                exact=exact,
            )
        is_select2 = await self._is_select2_trigger(trigger.locator)
        display_before = await self._read_trigger_display_value(
            trigger.locator
        )
        attempted_texts: set[str] = set()
        attempt_count = 0
        max_choice_candidates = 2
        mismatch_clicked = ""
        mismatch_display = ""
        mismatch_target = option or ""
        if option_element is not None:
            try:
                option_resolved = await self._resolve(
                    option_element,
                    allow_coordinate=False,
                )
            except ActionError:
                option_resolved = None
            if option_resolved is not None and option_resolved.locator is not None:
                visible_option = await self._first_visible_clickable(
                    option_resolved.locator
                )
                if visible_option is not None:
                    target_text = (
                        option_element.name or option_element.text or ""
                    )
                    available_before = (
                        await self._collect_scoped_option_texts(
                            trigger_handle=await self._trigger_handle(
                                trigger.locator
                            ),
                        )
                    )
                    selected_text = await self._click_choice(
                        visible_option,
                        fallback_text=option_element.name or "",
                    )
                    attempt_count += 1
                    is_match, display_after = (
                        await self._check_choice_display(
                            trigger_locator=trigger.locator,
                            display_before=display_before,
                            target=target_text or selected_text,
                            exact=False,
                            available_texts=available_before,
                        )
                    )
                    if is_match:
                        return selected_text
                    mismatch_clicked = selected_text or target_text
                    mismatch_display = display_after
                    mismatch_target = target_text or selected_text
                    if attempt_count >= max_choice_candidates:
                        raise ActionError(
                            error_type=ErrorType.UNKNOWN,
                            message=self._choice_mismatch_message(
                                clicked_text=mismatch_clicked,
                                display_after=mismatch_display,
                                target=mismatch_target,
                                attempts=attempt_count,
                            ),
                        )
                    attempted_texts.add(
                        self._normalize_choice_text(mismatch_clicked)
                    )
                    if target_text:
                        option = target_text
                        option_element = None
                        mismatch_target = target_text

        is_expanded = await self._is_trigger_expanded(trigger.locator)
        if not is_expanded:
            await self.click(element, wait_feedback=False)
            await self._wait_trigger_dropdown_open(
                trigger.locator,
                timeout_ms=min(max(timeout_ms, 0), 1000),
            )
        trigger_handle = await self._trigger_handle(trigger.locator)
        select2_search_input: Any | None = None
        has_search_filter = False
        if option is not None and option_element is None:
            search_input = await self._find_select2_search_input(
                timeout_ms=min(max(timeout_ms, 0), 400),
                trigger_locator=trigger.locator,
            )
            if search_input is not None:
                select2_search_input = search_input
                has_search_filter = await self._wait_options_refresh(
                    search_input=search_input,
                    option=option,
                    trigger_handle=trigger_handle,
                    timeout_ms=timeout_ms,
                )
        should_scroll_options = not has_search_filter

        deadline = time.monotonic() + max(timeout_ms, 0) / 1000.0
        while True:
            chosen: Any | None = None
            fallback_text = ""
            if option_element is not None:
                fallback_text = option_element.name or ""
                try:
                    option_resolved = await self._resolve(
                        option_element,
                        allow_coordinate=False,
                    )
                except ActionError:
                    option_resolved = None
                if (
                    option_resolved is not None
                    and option_resolved.locator is not None
                ):
                    chosen = await self._first_visible_clickable(
                        option_resolved.locator
                    )
                if chosen is None and time.monotonic() >= deadline:
                    available = await self._collect_available_option_texts(
                        trigger_handle=trigger_handle
                    )
                    raise ActionError(
                        error_type=ErrorType.TIMEOUT,
                        message=(
                            f"自定义下拉选项 {option_element.ref}"
                            f"（{option_element.name}）未在 "
                            f"{timeout_ms}ms 内出现；当前可选选项："
                            f"{self._format_option_list(available)}"
                        ),
                    )
            elif option is not None:
                fallback_text = option
                matches = await self._find_choices_by_text(
                    option,
                    exact=exact,
                    trigger_handle=trigger_handle,
                    limit=1,
                    exclude_texts=attempted_texts,
                )
                chosen = matches[0][0] if matches else None
                if (
                    chosen is None
                    and should_scroll_options
                    and time.monotonic() < deadline
                ):
                    await self._scroll_own_option_scopes(trigger_handle)
                if chosen is None and time.monotonic() >= deadline:
                    if select2_search_input is not None and attempt_count == 0:
                        await self._fill_search_query(
                            select2_search_input,
                            "",
                        )
                        await asyncio.sleep(
                            _CHOICE_POLL_INTERVAL_SECONDS
                        )
                    if attempt_count > 0 and mismatch_clicked:
                        raise ActionError(
                            error_type=ErrorType.UNKNOWN,
                            message=self._choice_mismatch_message(
                                clicked_text=mismatch_clicked,
                                display_after=mismatch_display,
                                target=mismatch_target or option,
                                attempts=attempt_count,
                            ),
                        )
                    available = await self._collect_available_option_texts(
                        trigger_handle=trigger_handle
                    )
                    raise ActionError(
                        error_type=ErrorType.TIMEOUT,
                        message=(
                            f"未找到下拉选项“{option}”"
                            f"（exact={str(exact).lower()}，"
                            f"超时 {timeout_ms}ms）；当前可选选项："
                            f"{self._format_option_list(available)}"
                        ),
                    )
            else:
                items = await self._collect_choice_group_by_index(
                    trigger_handle
                )
                if items:
                    if index is None or index < 0:
                        raise ActionError(
                            error_type=ErrorType.UNKNOWN,
                            message="choose 缺少有效 index",
                        )
                    if index >= len(items):
                        texts: list[str] = []
                        for item in items[:DEFAULT_CHOICE_OPTION_LIST_LIMIT]:
                            text = await self._option_candidate_text(item)
                            if text:
                                texts.append(text)
                        raise ActionError(
                            error_type=ErrorType.NOT_FOUND,
                            message=(
                                f"选项序号越界：index={index}，"
                                f"当前可见选项 {len(items)} 个；"
                                f"当前可选选项："
                                f"{self._format_option_list(texts)}"
                            ),
                        )
                    chosen = items[index]
                elif time.monotonic() >= deadline:
                    available = await self._collect_available_option_texts(
                        trigger_handle=trigger_handle
                    )
                    raise ActionError(
                        error_type=ErrorType.TIMEOUT,
                        message=(
                            f"未找到自定义下拉选项（index={index}，"
                            f"超时 {timeout_ms}ms）；当前可选选项："
                            f"{self._format_option_list(available)}"
                        ),
                    )
            if chosen is not None:
                clicked_text = fallback_text
                if option is None and option_element is None:
                    clicked_text = (
                        await self._option_candidate_text(chosen)
                        or fallback_text
                    )
                available_texts = (
                    await self._collect_scoped_option_texts(
                        trigger_handle=trigger_handle,
                    )
                )
                selected_text = await self._click_choice(
                    chosen,
                    fallback_text=fallback_text,
                )
                attempt_count += 1
                expected_target = (
                    option
                    if option is not None
                    else (
                        (option_element.name or option_element.text or "")
                        if option_element is not None
                        else (selected_text or clicked_text)
                    )
                )
                if not expected_target:
                    expected_target = selected_text or clicked_text
                expected_exact = exact if option is not None else False
                is_match, display_after = await self._check_choice_display(
                    trigger_locator=trigger.locator,
                    display_before=display_before,
                    target=expected_target,
                    exact=expected_exact,
                    available_texts=available_texts,
                )
                if is_match:
                    return selected_text
                mismatch_clicked = (
                    selected_text or clicked_text or fallback_text
                )
                mismatch_display = display_after
                mismatch_target = expected_target
                if index is not None or attempt_count >= max_choice_candidates:
                    raise ActionError(
                        error_type=ErrorType.UNKNOWN,
                        message=self._choice_mismatch_message(
                            clicked_text=mismatch_clicked,
                            display_after=mismatch_display,
                            target=mismatch_target,
                            attempts=attempt_count,
                        ),
                    )
                attempted_texts.add(
                    self._normalize_choice_text(mismatch_clicked)
                )
                await self._reopen_trigger_for_choice_retry(
                    element=element,
                    trigger_locator=trigger.locator,
                    timeout_ms=timeout_ms,
                )
                trigger_handle = await self._trigger_handle(
                    trigger.locator
                )
                continue
            await asyncio.sleep(_CHOICE_POLL_INTERVAL_SECONDS)

    @staticmethod
    async def _trigger_handle(trigger_locator: Locator) -> Any | None:
        """获取触发器元素句柄，失败时返回 None。"""
        try:
            return await trigger_locator.element_handle()
        except PlaywrightError:
            return None

    async def _choose_native_select(
        self,
        *,
        element: ElementDescriptor,
        option: str | None,
        option_element: ElementDescriptor | None,
        index: int | None,
        exact: bool,
    ) -> str:
        """choose 命中原生 ``<select>`` 时回退到原生选择，避免点击空等。"""
        resolved = await self._resolve(element, allow_coordinate=False)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=(
                    f"元素 {element.ref} 是原生 <select>，无法定位；"
                    "请改用 select 动作"
                ),
            )
        try:
            options = list(
                await resolved.locator.evaluate(
                    """(el) => Array.from(el.options || []).map(
                      (item, position) => ({
                        index: position,
                        value: String(item.value || ''),
                        label: String(item.label || item.textContent || '')
                          .replace(/\\s+/g, ' ').trim(),
                        text: String(item.textContent || '')
                          .replace(/\\s+/g, ' ').trim(),
                        disabled: Boolean(item.disabled),
                      })
                    )"""
                )
                or []
            )
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=(
                    f"元素 {element.ref} 是原生 <select>，"
                    f"读取选项失败：{error}；请改用 select 动作"
                ),
            ) from error
        selected_index: int | None = None
        selected_label = ""
        if index is not None:
            if not 0 <= index < len(options):
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=(
                        f"元素 {element.ref} 是原生 <select>，"
                        f"选项序号越界：index={index}，"
                        f"当前共 {len(options)} 个选项；"
                        "请改用 select(by=\"index\") 或检查 index"
                    ),
                )
            selected_index = index
            selected_label = str(
                options[index].get("label")
                or options[index].get("text")
                or options[index].get("value")
                or ""
            )
        else:
            query = option
            if query is None and option_element is not None:
                query = option_element.name or option_element.text
            if not query:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"元素 {element.ref} 是原生 <select>，"
                        "choose 缺少可匹配的选项文本；"
                        "请改用 select(by=value/label/index)"
                    ),
                )
            target = " ".join(str(query).split())
            matches: list[dict] = []
            for item in options:
                label = str(item.get("label") or "")
                text = str(item.get("text") or "")
                value = str(item.get("value") or "")
                if exact:
                    is_match = target in {label, text}
                else:
                    is_match = any(
                        target in candidate
                        for candidate in (label, text, value)
                        if candidate
                    )
                if is_match:
                    matches.append(item)
            if not matches:
                available = []
                for item in options:
                    label = str(
                        item.get("label")
                        or item.get("text")
                        or item.get("value")
                        or ""
                    )
                    if label and label not in available:
                        available.append(label)
                    if len(available) >= DEFAULT_CHOICE_OPTION_LIST_LIMIT:
                        break
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=(
                        f"元素 {element.ref} 是原生 <select>，"
                        f"未找到选项“{target}”；当前可选选项："
                        f"{self._format_option_list(available)}；"
                        "请改用 select(by=value/label/index) "
                        "并核对页面选项"
                    ),
                )
            matched = matches[0]
            selected_index = int(matched.get("index", 0))
            selected_label = str(
                matched.get("label")
                or matched.get("text")
                or matched.get("value")
                or ""
            )
        await self.select(element, by="index", index=selected_index)
        return selected_label

    @staticmethod
    def _parse_date_value(value: str) -> tuple[int, int, int]:
        """校验日期值并返回年月日。"""
        if not _DATE_VALUE_PATTERN.match(value):
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message="日期格式错误：需为 YYYY-MM-DD 或 YYYY-MM-DDTHH:mm",
            )
        date_format = "%Y-%m-%dT%H:%M" if "T" in value else "%Y-%m-%d"
        try:
            parsed = datetime.strptime(value, date_format)
        except ValueError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"日期值不合法：{value}",
            ) from error
        return parsed.year, parsed.month, parsed.day

    @staticmethod
    def _text_contains_date(
        text: str,
        *,
        year: int,
        month: int,
        day: int,
    ) -> bool:
        """判断文本中是否包含目标日期（兼容常见展示格式）。"""
        if not text:
            return False
        compact = " ".join(str(text).split())
        patterns = [
            f"{year:04d}-{month:02d}-{day:02d}",
            f"{year:04d}/{month:02d}/{day:02d}",
            f"{year:04d}.{month:02d}.{day:02d}",
            f"{year}年{month}月{day}日",
            f"{year}年{month:02d}月{day:02d}日",
            f"{year}年{month}月{day:02d}日",
            f"{year}年{month:02d}月{day}日",
            f"{month}月{day}日",
            f"{month:02d}月{day:02d}日",
        ]
        return any(pattern in compact for pattern in patterns)

    async def _find_date_cell_by_attribute(
        self,
        value: str,
        *,
        exclude_handle: Any = None,
    ) -> Locator | None:
        """按完整日期属性/标签查找可见日期单元格。"""
        selectors = [
            f'[data-date="{value}"]',
            f'[data-value="{value}"]',
            f'[aria-label="{value}"]',
            f'[title="{value}"]',
            f'[aria-label*="{value}"]',
            f'[title*="{value}"]',
        ]
        for selector in selectors:
            try:
                candidate = await self._first_visible_clickable(
                    self.page.locator(selector),
                    exclude_handle=exclude_handle,
                )
            except PlaywrightError:
                continue
            if candidate is not None:
                return candidate
        return None

    async def _find_date_cell_by_day(
        self,
        *,
        value: str,
        year: int,
        month: int,
        day: int,
        trigger_handle: Any,
    ) -> Any:
        """兜底按可见日期面板中的“日”文本查找日期单元格句柄。"""
        payload = {
            "value": value,
            "year": year,
            "month": month,
            "day": day,
            "trigger": trigger_handle,
        }
        try:
            return await self.page.evaluate_handle(
                _FIND_DATE_CELL_BY_DAY_JS,
                payload,
            )
        except PlaywrightError:
            payload["trigger"] = None
            try:
                return await self.page.evaluate_handle(
                    _FIND_DATE_CELL_BY_DAY_JS,
                    payload,
                )
            except PlaywrightError:
                return None

    async def _date_applied(
        self,
        *,
        locator: Locator,
        tag_name: str,
        value: str,
        year: int,
        month: int,
        day: int,
    ) -> tuple[bool, str]:
        """检查日期是否已写入输入框或显示在触发器上。"""
        actual = ""
        if tag_name in {"input", "textarea"}:
            try:
                actual = await locator.input_value(timeout=500)
            except PlaywrightError:
                actual = ""
            if actual:
                if actual == value or self._text_contains_date(
                    actual,
                    year=year,
                    month=month,
                    day=day,
                ):
                    return True, actual
        trigger_text = ""
        try:
            trigger_text = await locator.inner_text(timeout=500)
        except PlaywrightError:
            trigger_text = ""
        if self._text_contains_date(
            trigger_text,
            year=year,
            month=month,
            day=day,
        ):
            return True, trigger_text
        return False, actual or trigger_text

    async def date(
        self,
        element: ElementDescriptor,
        value: str,
        *,
        timeout_ms: int = DEFAULT_ACTION_TIMEOUT_MS,
    ) -> str:
        """设置原生、可编辑或自定义日期/日期时间组件。

        :param element: 日期输入框或日期选择器触发按钮。
        :param value: ``YYYY-MM-DD`` 或 ``YYYY-MM-DDTHH:mm``。
        :param timeout_ms: 等待日期面板/单元格出现的超时毫秒数。
        :return: 实际写入或选择的目标值。
        """
        year, month, day = self._parse_date_value(value)
        resolved = await self._resolve(element, allow_coordinate=False)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"日期元素 {element.ref} 无法定位",
            )
        locator = resolved.locator
        with self._action_guard(action_name="读取日期元素属性", element=element):
            tag_name = await locator.evaluate(
                "(el) => el.tagName.toLowerCase()"
            )
            input_type = (
                await locator.get_attribute("type") or ""
            ).lower()
            is_readonly = await locator.evaluate(
                "(el) => !!(el.readOnly || el.hasAttribute('readonly')"
                " || el.getAttribute('aria-readonly') === 'true')"
            )
            is_editable = await locator.evaluate(
                "(el) => el.isContentEditable === true"
            )
        try:
            is_enabled = await locator.is_enabled()
        except PlaywrightError:
            is_enabled = True

        if tag_name == "input" and input_type in {"date", "datetime-local"}:
            normalized = value
            if input_type == "date":
                if "T" in value:
                    raise ActionError(
                        error_type=ErrorType.UNKNOWN,
                        message=(
                            "原生 date 输入框只接受 YYYY-MM-DD，"
                            f"收到 {value}"
                        ),
                    )
            elif "T" not in value:
                normalized = f"{value}T00:00"
            with self._action_guard(action_name="设置日期", element=element):
                await locator.fill(normalized, timeout=self._action_timeout_ms)
                actual = await locator.input_value(timeout=1000)
            if actual != normalized:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"设置日期后输入值不一致：期望“{normalized}”，"
                        f"实际“{actual}”"
                    ),
                )
            return normalized

        is_text_input = (
            tag_name == "input"
            and input_type
            not in {
                "checkbox",
                "radio",
                "file",
                "hidden",
                "button",
                "submit",
                "reset",
                "image",
                "range",
                "color",
            }
        ) or tag_name == "textarea"
        if (is_text_input or is_editable) and not is_readonly and is_enabled:
            if is_editable:
                with self._action_guard(
                    action_name="设置日期",
                    element=element,
                ):
                    await locator.click(timeout=self._action_timeout_ms)
                    await locator.fill(value, timeout=self._action_timeout_ms)
                    actual_text = (
                        await locator.inner_text(timeout=1000)
                    ).strip()
                if actual_text != value:
                    raise ActionError(
                        error_type=ErrorType.UNKNOWN,
                        message=(
                            f"日期输入未生效：期望“{value}”，"
                            f"实际“{actual_text}”"
                        ),
                    )
                return value
            attributes = await locator.evaluate(
                """el => ({
                  placeholder: el.getAttribute('placeholder') || '',
                  pattern: el.getAttribute('pattern') || '',
                  maxlength: el.getAttribute('maxlength') || '',
                  'aria-label': el.getAttribute('aria-label') || '',
                  onchange: el.getAttribute('onchange') || '',
                  onblur: el.getAttribute('onblur') || '',
                  oninput: el.getAttribute('oninput') || '',
                  title: el.getAttribute('title') || '',
                })"""
            )
            format_specs = _extract_date_format_specs(
                attributes if isinstance(attributes, dict) else {}
            )
            if format_specs:
                expected_first = format_specs[0].format(
                    year=year,
                    month=month,
                    day=day,
                )
                last_actual = ""
                for format_spec in format_specs:
                    formatted = format_spec.format(
                        year=year,
                        month=month,
                        day=day,
                    )
                    with self._action_guard(
                        action_name="设置日期",
                        element=element,
                    ):
                        await locator.evaluate(
                            """(el, formatted) => {
                              const tag = (
                                el.tagName || ''
                              ).toLowerCase();
                              const prototype = tag === 'textarea'
                                ? HTMLTextAreaElement.prototype
                                : HTMLInputElement.prototype;
                              const descriptor = Object.getOwnPropertyDescriptor(
                                prototype, 'value'
                              );
                              try {
                                el.focus();
                              } catch (error) {
                                // ignore
                              }
                              if (descriptor && descriptor.set) {
                                descriptor.set.call(el, String(formatted));
                              } else {
                                el.value = String(formatted);
                              }
                              el.dispatchEvent(
                                new Event('input', {bubbles: true})
                              );
                              el.dispatchEvent(
                                new Event('change', {bubbles: true})
                              );
                            }""",
                            formatted,
                        )
                        try:
                            await locator.press(
                                "Tab",
                                timeout=min(self._action_timeout_ms, 1000),
                            )
                        except PlaywrightError:
                            try:
                                await locator.evaluate(
                                    """el => {
                                      try { el.blur(); } catch (error) {}
                                      el.dispatchEvent(
                                        new FocusEvent('blur', {
                                          bubbles: false,
                                        })
                                      );
                                    }"""
                                )
                            except PlaywrightError:
                                pass
                        await asyncio.sleep(0.08)
                        verify_deadline = (
                            time.monotonic()
                            + min(max(self._action_timeout_ms, 0), 300)
                            / 1000.0
                        )
                        while True:
                            last_actual = (
                                await locator.input_value(timeout=1000)
                            ).strip()
                            if last_actual == formatted:
                                return formatted
                            if time.monotonic() >= verify_deadline:
                                break
                            await asyncio.sleep(
                                _CHOICE_POLL_INTERVAL_SECONDS
                            )
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"日期输入未生效：期望“{expected_first}”，"
                        f"实际“{last_actual}”"
                    ),
                )
            with self._action_guard(action_name="设置日期", element=element):
                await locator.click(timeout=self._action_timeout_ms)
                await locator.fill(value, timeout=self._action_timeout_ms)
                actual = await locator.input_value(timeout=1000)
                if actual != value:
                    await locator.fill("", timeout=self._action_timeout_ms)
                    await locator.press_sequentially(
                        value,
                        delay=10,
                        timeout=self._action_timeout_ms,
                    )
                    await locator.press("Tab", timeout=self._action_timeout_ms)
                    await asyncio.sleep(_CHOICE_POLL_INTERVAL_SECONDS)
                    actual = await locator.input_value(timeout=1000)
            if actual != value:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"日期输入未生效：期望“{value}”，"
                        f"实际“{actual}”"
                    ),
                )
            return value

        before_body_text = ""
        try:
            before_body_text = await self.page.locator("body").inner_text(
                timeout=1000
            )
        except PlaywrightError:
            before_body_text = ""
        await self.click(element, wait_feedback=False)
        try:
            trigger_handle = await locator.element_handle()
        except PlaywrightError:
            trigger_handle = None

        deadline = time.monotonic() + max(timeout_ms, 0) / 1000.0
        selected_via = ""
        while True:
            cell = await self._find_date_cell_by_attribute(
                value,
                exclude_handle=trigger_handle,
            )
            if cell is not None:
                with self._action_guard(
                    action_name="点击日期单元格",
                    element=element,
                ):
                    await cell.click(timeout=self._action_timeout_ms)
                selected_via = "attribute"
                break
            cell_handle = await self._find_date_cell_by_day(
                value=value,
                year=year,
                month=month,
                day=day,
                trigger_handle=trigger_handle,
            )
            element_handle = None
            if cell_handle is not None:
                try:
                    element_handle = cell_handle.as_element()
                except Exception:  # noqa: BLE001
                    element_handle = None
            if element_handle is not None:
                with self._action_guard(
                    action_name="点击日期单元格",
                    element=element,
                ):
                    await element_handle.click(timeout=self._action_timeout_ms)
                selected_via = "day_text"
                break
            if cell_handle is not None:
                try:
                    await cell_handle.dispose()
                except PlaywrightError:
                    pass
            if time.monotonic() >= deadline:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=(
                        f"未找到日期单元格：{value}（已尝试按日期属性与"
                        "日期文本匹配；若目标日期不在当前月份，请先点击"
                        "翻月按钮后再执行 date 或 click）"
                    ),
                )
            await asyncio.sleep(_DATE_POLL_INTERVAL_SECONDS)

        await asyncio.sleep(_CHOICE_POLL_INTERVAL_SECONDS)
        verify_deadline = time.monotonic() + min(
            max(timeout_ms, 0),
            1000,
        ) / 1000.0
        applied = False
        actual_state = ""
        while True:
            applied, actual_state = await self._date_applied(
                locator=locator,
                tag_name=tag_name,
                value=value,
                year=year,
                month=month,
                day=day,
            )
            if applied:
                return value
            try:
                after_body_text = await self.page.locator("body").inner_text(
                    timeout=1000
                )
            except PlaywrightError:
                after_body_text = ""
            if self._text_contains_date(
                after_body_text,
                year=year,
                month=month,
                day=day,
            ) and not self._text_contains_date(
                before_body_text,
                year=year,
                month=month,
                day=day,
            ):
                return value
            if time.monotonic() >= verify_deadline:
                break
            await asyncio.sleep(_DATE_POLL_INTERVAL_SECONDS)
        raise ActionError(
            error_type=ErrorType.UNKNOWN,
            message=(
                f"日期选择后未检测到目标值 {value}（匹配方式={selected_via}，"
                f"当前值“{actual_state}”）；请检查组件是否需要翻月或"
                "使用 click 手动选择"
            ),
        )

    async def check(self, element: ElementDescriptor, *, checked: bool) -> None:
        """勾选或取消勾选。

        原生 ``input[type=checkbox|radio]`` 使用 ``set_checked``；
        自绘控件（span/div + 类名，例如 ``icon-select``）不支持
        ``set_checked``，改为先读取选中状态，需要切换时点击一次。
        """
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法使用坐标勾选",
            )
        locator = resolved.locator
        try:
            is_native = await self._is_native_checkable(locator)
            if is_native:
                await locator.set_checked(
                    checked,
                    timeout=self._action_timeout_ms,
                )
                return
            current = await self._read_checked_state(locator)
            if current is None or current != checked:
                await locator.click(
                    timeout=self._action_timeout_ms,
                )
            actual = await self._read_checked_state(locator)
            if actual == checked:
                return
            verify_deadline = time.monotonic() + 0.5
            while time.monotonic() < verify_deadline:
                await asyncio.sleep(_CHOICE_POLL_INTERVAL_SECONDS)
                actual = await self._read_checked_state(locator)
                if actual == checked:
                    return
            if actual is None:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"勾选元素 {element.ref}（{element.name}）后仍无法"
                        "判断勾选状态：未解析到原生 input、aria-checked 或"
                        "checked/selected/active 标记，请检查控件实现"
                    ),
                )
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=(
                    f"勾选元素 {element.ref}（{element.name}）后状态不符合"
                    f"预期：期望 checked={str(checked).lower()}，"
                    f"实际为 {str(actual).lower()}；请检查控件是否响应点击"
                ),
            )
        except ActionError:
            raise
        except PlaywrightTimeoutError as error:
            raise ActionError(
                error_type=ErrorType.TIMEOUT,
                message=f"勾选元素 {element.ref} 超时：{element.name}",
            ) from error
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"勾选元素 {element.ref} 失败：{error}",
            ) from error

    @staticmethod
    async def _is_native_checkable(locator: Any) -> bool:
        """判断定位器是否指向原生复选框/单选框。"""
        try:
            return bool(
                await locator.evaluate(
                    """el => el.tagName.toLowerCase() === 'input'
                      && ['checkbox', 'radio'].includes(
                        (el.type || '').toLowerCase())"""
                )
            )
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    async def _read_checked_state(locator: Any) -> bool | None:
        """读取控件实时选中状态；无法判断时返回 None。"""
        try:
            return await locator.evaluate(
                """el => {
                  const tag = (el.tagName || '').toLowerCase();
                  const inputType = (
                    el.getAttribute('type') || el.type || ''
                  ).toLowerCase();
                  const nativeInputState = (node) => {
                    if (!node) return null;
                    const nodeTag = (node.tagName || '').toLowerCase();
                    const nodeType = (
                      node.getAttribute('type') || node.type || ''
                    ).toLowerCase();
                    if (
                      nodeTag === 'input'
                      && (nodeType === 'checkbox' || nodeType === 'radio')
                    ) {
                      return Boolean(node.checked);
                    }
                    return null;
                  };
                  if (
                    tag === 'input'
                    && (inputType === 'checkbox' || inputType === 'radio')
                  ) {
                    return Boolean(el.checked);
                  }
                  const aria = el.getAttribute('aria-checked');
                  if (aria === 'true') return true;
                  if (aria === 'false') return false;
                  const role = (
                    el.getAttribute('role') || ''
                  ).toLowerCase();
                  if (
                    tag === 'label'
                    || ['checkbox', 'radio', 'switch'].includes(role)
                  ) {
                    let control = null;
                    try {
                      if (el.control) control = el.control;
                    } catch (error) {
                      control = null;
                    }
                    if (!control && tag === 'label') {
                      const forId = el.getAttribute('for');
                      if (forId) {
                        try {
                          control = document.getElementById(forId);
                        } catch (error) {
                          control = null;
                        }
                      }
                    }
                    if (!control) {
                      try {
                        control = el.querySelector(
                          'input[type="checkbox"], input[type="radio"]'
                        );
                      } catch (error) {
                        control = null;
                      }
                    }
                    if (!control) {
                      const label = el.closest
                        ? el.closest('label')
                        : null;
                      if (label) {
                        try {
                          if (label.control) control = label.control;
                        } catch (error) {
                          control = null;
                        }
                        if (!control) {
                          const forId = label.getAttribute('for');
                          if (forId) {
                            try {
                              control = document.getElementById(forId);
                            } catch (error) {
                              control = null;
                            }
                          }
                        }
                        if (!control) {
                          control = label.querySelector(
                            'input[type="checkbox"],'
                            + ' input[type="radio"]'
                          );
                        }
                      }
                    }
                    const nativeState = nativeInputState(control);
                    if (nativeState !== null) return nativeState;
                  }
                  const marker = String(
                    el.className || ''
                  ).toLowerCase();
                  const checkedPattern =
                    /(^|[\\s_-])(checked|selected|active|is-agree|is-checked|is-selected)([\\s_-]|$)/;
                  if (checkedPattern.test(marker)) return true;
                  const trueValues = [
                    'true', '1', 'yes', 'checked',
                    'selected', 'active', 'on',
                  ];
                  const falseValues = [
                    'false', '0', 'no', 'unchecked',
                    'unselected', 'inactive', 'off',
                  ];
                  let explicitFalse = false;
                  for (const attr of [
                    'data-checked', 'data-selected',
                    'data-active', 'data-state',
                  ]) {
                    if (!el.hasAttribute(attr)) continue;
                    const value = String(
                      el.getAttribute(attr) || ''
                    ).toLowerCase().trim();
                    if (trueValues.includes(value)) return true;
                    if (falseValues.includes(value)) explicitFalse = true;
                  }
                  if (explicitFalse) return false;
                  const controlPattern =
                    /(checkbox|check-box|icon-select|icon-radio|switch)/;
                  const isControl = ['checkbox', 'radio', 'switch']
                    .includes(role)
                    || controlPattern.test(marker);
                  return isControl ? false : null;
                }"""
            )
        except Exception:  # noqa: BLE001
            return None

    async def hover(self, element: ElementDescriptor) -> None:
        """悬停元素。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法使用坐标悬停",
            )
        try:
            await resolved.locator.hover(
                timeout=self._action_timeout_ms,
            )
        except PlaywrightTimeoutError as error:
            raise ActionError(
                error_type=ErrorType.TIMEOUT,
                message=f"悬停元素 {element.ref} 超时：{element.name}",
            ) from error
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"悬停元素 {element.ref} 失败：{error}",
            ) from error

    async def press_key(
        self,
        key: str,
        *,
        element: ElementDescriptor | None = None,
        wait_feedback: bool = True,
    ) -> None:
        """按下键盘按键。"""
        normalized_key = normalize_key_name(key)
        if element is None:
            before_url = self.current_url
            try:
                await self.page.keyboard.press(normalized_key)
            except PlaywrightError as error:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"按键 {key} 失败：{error}",
                ) from error
            if wait_feedback and normalized_key.lower() == "enter":
                await self.wait_for_feedback(
                    before_url=before_url,
                    timeout_ms=settings.ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS,
                )
            return
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法使用坐标聚焦按键",
            )
        before_url = self.current_url
        try:
            await resolved.locator.press(
                normalized_key,
                timeout=self._action_timeout_ms,
            )
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"元素 {element.ref} 按键 {key} 失败：{error}",
            ) from error
        if wait_feedback and normalized_key.lower() == "enter":
            await self.wait_for_feedback(
                before_url=before_url,
                timeout_ms=settings.ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS,
            )

    @staticmethod
    def _scroll_ineffective_message(reason: str = "") -> str:
        """生成滚动无效时的明确反馈文本。"""
        if reason == "no_scrollable":
            return (
                "滚动未生效：该元素及其祖先不可滚动；"
                "请点击当前快照中列出的目标（点击会自动滚入视口），"
                "或使用 read 查看内容"
            )
        if reason == "modal_no_scrollable":
            return (
                "滚动未生效：弹层内没有可滚动容器；"
                "请点击当前快照中列出的目标（点击会自动滚入视口），"
                "或使用 read 查看内容"
            )
        return (
            "滚动未生效：目标容器已到边界或不可滚动；"
            "请点击当前快照中列出的目标（点击会自动滚入视口），"
            "或使用 read 查看内容"
        )

    @classmethod
    def _build_scroll_result(
        cls,
        raw: Any,
        *,
        frame_index: int,
    ) -> ScrollResult:
        """把注入 JS 返回的滚动结果转换为结构化结果。"""
        if not isinstance(raw, dict) or not raw.get("ok"):
            reason = (
                str(raw.get("reason") or "")
                if isinstance(raw, dict)
                else ""
            )
            return ScrollResult(
                is_applied=False,
                message=cls._scroll_ineffective_message(reason),
                frame_index=frame_index,
            )
        after = (
            raw.get("after")
            if isinstance(raw.get("after"), dict)
            else {}
        )
        container = str(raw.get("container") or "")
        scroll_top = int(after.get("top", 0) or 0)
        scroll_left = int(after.get("left", 0) or 0)
        max_top = int(after.get("maxTop", 0) or 0)
        max_left = int(after.get("maxLeft", 0) or 0)
        is_applied = bool(raw.get("applied"))
        if not is_applied:
            return ScrollResult(
                is_applied=False,
                message=cls._scroll_ineffective_message(),
                container=container,
                frame_index=frame_index,
                scroll_top=scroll_top,
                scroll_left=scroll_left,
                max_scroll_top=max_top,
                max_scroll_left=max_left,
            )
        label = container or "页面"
        if frame_index:
            label = f"frame={frame_index} {label}"
        return ScrollResult(
            is_applied=True,
            message=(
                f"滚动已生效：容器 {label} 位置 "
                f"scrollTop={scroll_top}/{max_top}，"
                f"scrollLeft={scroll_left}/{max_left}"
            ),
            container=container,
            frame_index=frame_index,
            scroll_top=scroll_top,
            scroll_left=scroll_left,
            max_scroll_top=max_top,
            max_scroll_left=max_left,
        )

    async def _document_scroll_position(self) -> dict[str, int]:
        """读取主文档当前滚动位置。"""
        try:
            state = await self.page.evaluate(
                """() => {
                  const doc = document.scrollingElement
                    || document.documentElement;
                  return {
                    top: Math.round(
                      window.scrollY || (doc ? doc.scrollTop : 0) || 0
                    ),
                    left: Math.round(
                      window.scrollX || (doc ? doc.scrollLeft : 0) || 0
                    ),
                  };
                }"""
            )
            return {
                "top": int(state.get("top", 0) or 0),
                "left": int(state.get("left", 0) or 0),
            }
        except Exception:  # noqa: BLE001
            return {"top": 0, "left": 0}

    async def scroll(
        self,
        direction: str = "down",
        *,
        element: ElementDescriptor | None = None,
        to: str | None = None,
        delta_x: int = 0,
        delta_y: int = 0,
    ) -> ScrollResult:
        """滚动页面或容器，并返回是否实际产生滚动及反馈。

        :param to: ``top`` / ``bottom`` / ``element``；``element`` 表示滚动到元素可见。
        :return: 滚动结果，包含是否生效与明确反馈文本。
        """
        scroll_x = delta_x or (
            _SCROLL_STEP if direction == "right"
            else -_SCROLL_STEP if direction == "left"
            else 0
        )
        scroll_y = delta_y or (
            _SCROLL_STEP if direction == "down"
            else -_SCROLL_STEP if direction == "up"
            else 0
        )
        if element is not None:
            resolved = await self._resolve(element)
            if resolved.locator is None:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"元素 {element.ref} 无法定位",
                )
            if (
                to == "element"
                or (to is None and delta_x == 0 and delta_y == 0)
            ):
                with self._action_guard(
                    action_name="滚动到元素",
                    element=element,
                ):
                    await resolved.locator.scroll_into_view_if_needed()
                return ScrollResult(
                    is_applied=True,
                    message="滚动已生效：已将元素滚动到可见区域",
                    frame_index=element.frame_index,
                )
            if to in ("top", "bottom"):
                params = {
                    "mode": "edge",
                    "edge": to,
                    "dx": 0,
                    "dy": 0,
                }
            else:
                params = {
                    "mode": "delta",
                    "edge": "",
                    "dx": scroll_x,
                    "dy": scroll_y,
                }
            with self._action_guard(
                action_name="滚动容器",
                element=element,
            ):
                raw = await resolved.locator.evaluate(
                    _REF_SCROLL_SCRIPT,
                    params,
                )
            return self._build_scroll_result(
                raw,
                frame_index=element.frame_index,
            )

        is_edge = to in ("top", "bottom")
        base_params: dict[str, Any] = {
            "mode": "edge" if is_edge else "delta",
            "edge": to if is_edge else "",
            "dx": 0 if is_edge else scroll_x,
            "dy": 0 if is_edge else scroll_y,
            "allowDocumentFallback": False,
        }
        frames = list(self.page.frames)
        with self._action_guard(action_name="滚动页面"):
            # 1. 顶层弹层优先：在弹层内找可滚动容器，不滚背景页。
            for frame_index, frame in enumerate(frames):
                try:
                    raw = await frame.evaluate(
                        _MODAL_SCROLL_SCRIPT,
                        base_params,
                    )
                except Exception as error:  # noqa: BLE001
                    logger.debug(
                        "检测弹层滚动失败，跳过 frame：frame_index={}, "
                        "error={}",
                        frame_index,
                        error,
                    )
                    continue
                if not isinstance(raw, dict) or not raw.get("hasModal"):
                    continue
                if raw.get("ok"):
                    return self._build_scroll_result(
                        raw,
                        frame_index=frame_index,
                    )
                # 仅几何兜底命中的候选且内部无可滚动容器时，
                # 继续走视口/页面滚动回退链路；标准语义弹层仍不滚背景页。
                if raw.get("isSemantic") is False:
                    continue
                return ScrollResult(
                    is_applied=False,
                    message=self._scroll_ineffective_message(
                        "modal_no_scrollable"
                    ),
                    frame_index=frame_index,
                )

            # 2. 视口内主要可滚动容器（按与视口交集面积排序）。
            for frame_index, frame in enumerate(frames):
                try:
                    raw = await frame.evaluate(
                        _VIEWPORT_SCROLL_SCRIPT,
                        base_params,
                    )
                except Exception as error:  # noqa: BLE001
                    logger.debug(
                        "视口滚动失败，跳过 frame：frame_index={}, error={}",
                        frame_index,
                        error,
                    )
                    continue
                if isinstance(raw, dict) and raw.get("ok"):
                    return self._build_scroll_result(
                        raw,
                        frame_index=frame_index,
                    )

            # 3. to=top/bottom 最后回退到 document。
            if is_edge:
                main_frame = self.page.main_frame
                fallback_params = {
                    **base_params,
                    "allowDocumentFallback": True,
                }
                try:
                    raw = await main_frame.evaluate(
                        _VIEWPORT_SCROLL_SCRIPT,
                        fallback_params,
                    )
                except Exception as error:  # noqa: BLE001
                    logger.debug("document 边缘滚动失败：{}", error)
                    raw = None
                if isinstance(raw, dict) and raw.get("ok"):
                    return self._build_scroll_result(
                        raw,
                        frame_index=0,
                    )
                return ScrollResult(
                    is_applied=False,
                    message=self._scroll_ineffective_message(),
                    frame_index=0,
                )

            # 4. 仍没有可滚动容器才退回 mouse.wheel，鼠标移到视口中心。
            before = await self._scroll_signature(self.page)
            viewport = self._current_viewport()
            await self.page.mouse.move(
                viewport["width"] / 2,
                viewport["height"] / 2,
            )
            await self.page.mouse.wheel(scroll_x, scroll_y)
            await asyncio.sleep(0.05)
            after = await self._scroll_signature(self.page)
            if after != before:
                state = await self._document_scroll_position()
                return ScrollResult(
                    is_applied=True,
                    message=(
                        "滚动已生效：页面滚动位置已变化，"
                        f"scrollTop={state['top']}，"
                        f"scrollLeft={state['left']}"
                    ),
                    container="page",
                    scroll_top=state["top"],
                    scroll_left=state["left"],
                )
            return ScrollResult(
                is_applied=False,
                message=self._scroll_ineffective_message(),
            )

    def _current_viewport(self, page: Page | None = None) -> dict[str, int]:
        """读取当前页面视口并同步到驱动记录。"""
        target_page = page or self._page
        viewport = None
        if target_page is not None:
            try:
                viewport = target_page.viewport_size
            except Exception:  # noqa: BLE001
                viewport = None
        if (
            isinstance(viewport, dict)
            and viewport.get("width")
            and viewport.get("height")
        ):
            self._viewport_width = int(viewport["width"])
            self._viewport_height = int(viewport["height"])
        return {
            "width": self._viewport_width,
            "height": self._viewport_height,
        }

    def _ensure_point_in_viewport(
        self,
        x: float,
        y: float,
        *,
        label: str = "坐标",
    ) -> None:
        """校验坐标是否落在当前视口内。"""
        viewport = self._current_viewport()
        if not (
            0 <= x < viewport["width"]
            and 0 <= y < viewport["height"]
        ):
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=(
                    f"{label}越界：({x}, {y})，当前视口 "
                    f"{viewport['width']}x{viewport['height']}"
                ),
            )

    async def set_viewport(
        self,
        width: int,
        height: int,
    ) -> None:
        """调整当前页面视口并同步驱动记录。"""
        with self._action_guard(action_name="设置视口"):
            await self.page.set_viewport_size(
                {"width": width, "height": height}
            )
        self._viewport_width = width
        self._viewport_height = height

    async def drag_xy(
        self,
        from_x: float,
        from_y: float,
        to_x: float,
        to_y: float,
        *,
        steps: int = DEFAULT_DRAG_STEPS,
        duration_ms: int = DEFAULT_DRAG_DURATION_MS,
    ) -> None:
        """按视口坐标执行鼠标拖拽，可控制步数与时长。"""
        self._ensure_point_in_viewport(
            from_x,
            from_y,
            label="拖拽起点坐标",
        )
        self._ensure_point_in_viewport(
            to_x,
            to_y,
            label="拖拽终点坐标",
        )
        step_count = max(1, int(steps))
        step_delay = (
            max(0, int(duration_ms)) / 1000 / step_count
        )
        with self._action_guard(action_name="坐标拖拽"):
            await self.page.mouse.move(from_x, from_y)
            await self.page.mouse.down()
            try:
                for index in range(1, step_count + 1):
                    ratio = index / step_count
                    await self.page.mouse.move(
                        from_x + (to_x - from_x) * ratio,
                        from_y + (to_y - from_y) * ratio,
                    )
                    if step_delay > 0:
                        await asyncio.sleep(step_delay)
            finally:
                await self.page.mouse.up()

    async def key_down(self, key: str) -> None:
        """按住键盘按键，配合 key_up 使用。"""
        with self._action_guard(action_name=f"按下按键 {key}"):
            await self.page.keyboard.down(normalize_key_name(key))

    async def key_up(self, key: str) -> None:
        """抬起键盘按键。"""
        with self._action_guard(action_name=f"抬起按键 {key}"):
            await self.page.keyboard.up(normalize_key_name(key))

    def _clipboard_origin(self) -> str:
        """返回当前页面 http/https 源，非真实网页时抛出 ActionError。"""
        url = self._page.url if self._page is not None else ""
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ActionError(
                error_type=ErrorType.NAVIGATION_ERROR,
                message=(
                    f"当前页面不是可用的 http/https 源（{url or '无页面'}），"
                    "无法使用剪贴板；请先导航到真实网页"
                ),
            )
        return f"{parsed.scheme}://{parsed.netloc}"

    async def _grant_clipboard_permission(
        self,
        origin: str,
        operation: str,
    ) -> None:
        """按需为当前 origin 授予剪贴板权限，不影响其他权限。"""
        permission = (
            "clipboard-read" if operation == "read" else "clipboard-write"
        )
        granted = self._clipboard_permissions.setdefault(origin, set())
        if permission in granted:
            return
        try:
            await self.context.grant_permissions(
                [permission],
                origin=origin,
            )
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"授予剪贴板权限失败（{origin}）：{error}",
            ) from error
        granted.add(permission)

    async def clipboard(
        self,
        operation: str,
        text: str | None = None,
    ) -> str:
        """通过页面内部 navigator.clipboard 读写剪贴板。

        不依赖 ``ALLOW_EVAL_JS``；需要 http/https 页面，Chromium 下按操作
        授予 ``clipboard-read`` / ``clipboard-write`` 权限。
        """
        if self._page is None:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message="页面尚未打开，无法操作剪贴板",
            )
        if operation not in {"read", "write"}:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"未知剪贴板操作：{operation}",
            )
        if operation == "write" and text is None:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message="clipboard write 需要 text",
            )
        origin = self._clipboard_origin()
        if self._engine == "chromium":
            await self._grant_clipboard_permission(origin, operation)
        try:
            await self._page.bring_to_front()
        except PlaywrightError:
            logger.debug("剪贴板操作前聚焦页面失败，继续尝试")
        try:
            if operation == "read":
                result = await self._page.evaluate(
                    """() => {
                      if (!navigator.clipboard
                          || typeof navigator.clipboard.readText !== 'function') {
                        throw new Error(
                          'CLIPBOARD_UNSUPPORTED: 当前浏览器或页面不支持 '
                          + 'navigator.clipboard.readText'
                        );
                      }
                      return navigator.clipboard.readText().then((value) => {
                        return value === undefined || value === null
                          ? '' : String(value);
                      });
                    }"""
                )
                return "" if result is None else str(result)
            result = await self._page.evaluate(
                """(text) => {
                  if (!navigator.clipboard
                      || typeof navigator.clipboard.writeText !== 'function') {
                    throw new Error(
                      'CLIPBOARD_UNSUPPORTED: 当前浏览器或页面不支持 '
                      + 'navigator.clipboard.writeText'
                    );
                  }
                  return navigator.clipboard.writeText(text).then(() => 'ok');
                }""",
                text if text is not None else "",
            )
            return str(result or "ok")
        except PlaywrightError as error:
            message = str(error)
            lowered = message.lower()
            if (
                "clipboard_unsupported" in lowered
                or "not supported" in lowered
            ):
                detail = "当前浏览器或页面不支持剪贴板 API"
            elif (
                "notallowederror" in lowered
                or "permission" in lowered
                or "denied" in lowered
            ):
                detail = "剪贴板权限被拒绝"
            elif "not focused" in lowered:
                detail = "页面未获得焦点，无法访问剪贴板"
            else:
                detail = f"剪贴板操作失败：{message}"
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"{detail}（operation={operation}）",
            ) from error

    async def storage(
        self,
        scope: str,
        operation: str,
        key: str | None = None,
        value: str | None = None,
    ) -> str:
        """通过页面内部 evaluate 操作 localStorage/sessionStorage。"""
        storage_object = (
            "window.localStorage"
            if scope == "local"
            else "window.sessionStorage"
        )
        try:
            if operation == "get":
                result = await self.page.evaluate(
                    f"(key) => {storage_object}.getItem(key)",
                    key or "",
                )
            elif operation == "set":
                result = await self.page.evaluate(
                    f"(args) => {{ {storage_object}.setItem("
                    "args.key, args.value); return 'ok'; }",
                    {"key": key or "", "value": value if value is not None else ""},
                )
            elif operation == "remove":
                result = await self.page.evaluate(
                    f"(key) => {{ {storage_object}.removeItem(key);"
                    " return 'ok'; }",
                    key or "",
                )
            elif operation == "clear":
                result = await self.page.evaluate(
                    f"() => {{ {storage_object}.clear(); return 'ok'; }}"
                )
            else:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"未知存储操作：{operation}",
                )
        except ActionError:
            raise
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=(
                    f"存储操作失败（{scope}.{operation}）：{error}"
                ),
            ) from error
        if result is None:
            return ""
        return str(result)

    @staticmethod
    def _cookie_summary(cookie: dict) -> dict:
        """生成脱敏后的 cookie 摘要（不回显 value 明文）。"""
        value = str(cookie.get("value") or "")
        return {
            "name": str(cookie.get("name") or ""),
            "domain": str(cookie.get("domain") or ""),
            "path": str(cookie.get("path") or ""),
            "value": "***" if value else "",
            "httpOnly": bool(cookie.get("httpOnly", False)),
            "secure": bool(cookie.get("secure", False)),
            "sameSite": str(cookie.get("sameSite") or ""),
            "expires": cookie.get("expires"),
        }

    async def cookie(
        self,
        operation: str,
        name: str | None = None,
        value: str | None = None,
        url: str | None = None,
        domain: str | None = None,
        path: str | None = None,
    ) -> str:
        """读取或管理上下文 cookie；日志与摘要不输出明文 value。"""
        try:
            if operation == "list":
                cookies = (
                    await self.context.cookies(urls=[url])
                    if url
                    else await self.context.cookies()
                )
                summary = [
                    self._cookie_summary(cookie)
                    for cookie in cookies
                ]
                return json.dumps(summary, ensure_ascii=False)
            if operation == "set":
                cookie: dict[str, Any] = {
                    "name": name or "",
                    "value": value if value is not None else "",
                }
                if url:
                    cookie["url"] = url
                elif domain:
                    cookie["domain"] = domain
                    cookie["path"] = path or "/"
                else:
                    cookie["url"] = self.page.url
                await self.context.add_cookies([cookie])  # type: ignore[arg-type]
                return f"已设置 cookie：{name}"
            if operation == "delete":
                if url:
                    cookies = await self.context.cookies(urls=[url])
                    matched = [
                        cookie
                        for cookie in cookies
                        if cookie.get("name") == name
                    ]
                    if not matched:
                        return f"未找到 cookie：{name}"
                    for cookie in matched:
                        await self.context.clear_cookies(
                            name=name,
                            domain=cookie.get("domain"),
                            path=cookie.get("path"),
                        )
                    return f"已删除 cookie：{name}（{len(matched)} 个）"
                await self.context.clear_cookies(
                    name=name,
                    domain=domain,
                    path=path,
                )
                return f"已删除 cookie：{name}"
            if operation == "clear":
                await self.context.clear_cookies()
                return "已清空全部 cookie"
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"未知 cookie 操作：{operation}",
            )
        except ActionError:
            raise
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"cookie 操作失败（{operation}）：{error}",
            ) from error

    async def click_xy(
        self,
        x: float,
        y: float,
        *,
        wait_feedback: bool = False,
    ) -> None:
        """按绝对坐标点击。"""
        self._ensure_point_in_viewport(x, y)
        before_url = self.current_url
        before_signature = (
            await self._quick_dom_signature()
            if wait_feedback
            else None
        )
        await self.page.mouse.click(x, y)
        if wait_feedback:
            await self.wait_for_feedback(
                before_url=before_url,
                timeout_ms=settings.ARTEMIS_WEB_CLICK_FEEDBACK_TIMEOUT_MS,
                early_exit_on_dom_change=True,
                before_signature=before_signature,
            )

    async def capture_vision_image(self) -> str:
        """截取当前页面 JPEG 并返回 base64。"""
        with self._action_guard(action_name="视觉截图"):
            image_bytes = await self.page.screenshot(
                type="jpeg",
                quality=80,
            )
        return base64.b64encode(image_bytes).decode("utf-8")

    async def start_trace(self) -> None:
        """按配置开始 Playwright 原生 trace 录制。

        - ``full``：DOM 快照 + 截图 + 源码，回放信息最全但开销大
        - ``actions``（默认）：只记录动作时间线，开销可忽略
        - ``off``：不录制
        """
        if self._context is None:
            raise RuntimeError("浏览器尚未启动，无法开始 trace")
        mode = settings.ARTEMIS_WEB_TRACE_MODE
        if mode == "off":
            self._is_tracing = False
            return
        if self._trace_dir is not None:
            self._trace_dir.mkdir(parents=True, exist_ok=True)
        is_full = mode == "full"
        await self.context.tracing.start(
            screenshots=is_full,
            snapshots=is_full,
            sources=is_full,
        )
        self._is_tracing = True

    async def stop_trace(self) -> None:
        """停止 trace 并保存 trace.zip。"""
        if not self._is_tracing:
            return
        trace_path = None
        if self._trace_dir is not None:
            trace_path = self._trace_dir / "trace.zip"
        await self.context.tracing.stop(path=str(trace_path) if trace_path else None)
        self._is_tracing = False
