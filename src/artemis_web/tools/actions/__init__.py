"""页面动作集合。"""

from artemis_web.tools.actions.check import CheckTool
from artemis_web.tools.actions.click import ClickTool
from artemis_web.tools.actions.fill import FillTool
from artemis_web.tools.actions.hover import HoverTool
from artemis_web.tools.actions.navigate import NavigateTool
from artemis_web.tools.actions.press_key import PressKeyTool
from artemis_web.tools.actions.scroll import ScrollTool
from artemis_web.tools.actions.select_action import SelectTool

__all__ = [
    "CheckTool",
    "ClickTool",
    "FillTool",
    "HoverTool",
    "NavigateTool",
    "PressKeyTool",
    "ScrollTool",
    "SelectTool",
]
