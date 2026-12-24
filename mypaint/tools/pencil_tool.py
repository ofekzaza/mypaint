from .base_tool import StrokeTool


class PencilTool(StrokeTool):
    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, size=1)

    def name(self) -> str:
        return "Pencil"
