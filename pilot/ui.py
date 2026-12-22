import time
from dataclasses import dataclass

import uiautomation as auto
import uiautomation.uiautomation as client

DESCENDANTS = 4
P = auto.PropertyId
SPOKEN = {"Button", "ListItem", "TabItem", "Hyperlink", "MenuItem", "TreeItem", "DataItem"}
KEEP_UNNAMED = {auto.ControlType.EditControl, auto.ControlType.ComboBoxControl}


@dataclass
class Element:
    kind: str
    name: str
    x: int
    y: int


@dataclass
class Window:
    title: str
    items: list[Element]

    def text(self) -> str:
        rows = [f'[{i}] {e.kind} "{e.name}"' for i, e in enumerate(self.items)]
        return "\n".join([f"Window: {self.title}", *rows])


class Reader:
    def __init__(self):
        uia = client._AutomationClient.instance().IUIAutomation
        self.request = uia.CreateCacheRequest()
        for pid in (P.NameProperty, P.ControlTypeProperty, P.BoundingRectangleProperty):
            self.request.AddProperty(pid)
        self.visible = uia.CreatePropertyCondition(P.IsOffscreenProperty, False)

    def read(self, limit: int) -> Window:
        top = auto.GetForegroundControl().GetTopLevelControl()
        found = top.Element.FindAllBuildCache(DESCENDANTS, self.visible, self.request)
        items = []
        for i in range(found.Length):
            e = found.GetElement(i)
            r = e.CachedBoundingRectangle
            kind = e.CachedControlType
            if r.right <= r.left or r.bottom <= r.top or (not e.CachedName and kind not in KEEP_UNNAMED):
                continue
            name = auto.ControlTypeNames.get(kind, "Control").removesuffix("Control")
            items.append(Element(name, e.CachedName[:80], (r.left + r.right) // 2, (r.top + r.bottom) // 2))
            if len(items) >= limit:
                break
        return Window(top.Name, items)


reader = None


def snapshot(limit: int = 300, tries: int = 3) -> Window:
    global reader
    for attempt in range(tries):
        try:
            reader = reader or Reader()
            return reader.read(limit)
        except Exception as e:
            print(f"reading the window failed ({e}), retrying")
            reader = None
            time.sleep(0.05 + 0.15 * attempt)
    return Window("(could not read this window; call look for a screenshot)", [])


def label(point: tuple[int, int] | None = None) -> str:
    try:
        found = auto.ControlFromPoint(*point) if point else auto.GetFocusedControl()
        return found.Name if found else ""
    except Exception as e:
        print(f"no label: {e!r}")
        return ""


def names(limit: int = 40) -> list[str]:
    with auto.UIAutomationInitializerInThread():
        found = [e.name.strip() for e in Reader().read(300).items if e.kind in SPOKEN]
    return [n for n in dict.fromkeys(found) if n.isascii() and 2 < len(n) <= 30 and n.count(" ") < 4][:limit]
