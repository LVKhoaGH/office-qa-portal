"""Plugin interface. Every Office format (docx / xlsx / pptx) implements OfficePlugin."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class OptionDef:
    id: str
    label: str
    type: str = "checkbox"              # checkbox | select
    default: Any = True
    choices: list[tuple[str, str]] = field(default_factory=list)   # (value, label)


@dataclass
class StepDef:
    id: str
    label: str
    description: str = ""
    default: bool = True
    options: list[OptionDef] = field(default_factory=list)
    requires_tools: list[str] = field(default_factory=list)       # e.g. ["soffice"]


class PluginError(Exception):
    """User-facing error (message is shown in the UI)."""


class OfficePlugin(ABC):
    id: str = ""
    name: str = ""
    icon: str = ""
    extensions: tuple[str, ...] = ()
    status: str = "ready"               # ready | ready_to_plug
    input_modes: tuple[str, ...] = ("upload",)
    description: str = ""

    @abstractmethod
    def steps(self) -> list[StepDef]: ...

    @abstractmethod
    def run(self, job) -> None:
        """Execute the pipeline. Report progress through `job` (see core.jobs.Job)."""

    def check_input(self, path: Path) -> None:
        """Raise PluginError if `path` is not acceptable."""

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "icon": self.icon,
            "extensions": list(self.extensions), "status": self.status,
            "input_modes": list(self.input_modes), "description": self.description,
            "steps": [asdict(s) for s in self.steps()],
        }


class PluginRegistry:
    def __init__(self) -> None:
        self._plugins: dict[str, OfficePlugin] = {}

    def register(self, plugin: OfficePlugin) -> None:
        self._plugins[plugin.id] = plugin

    def get(self, plugin_id: str) -> OfficePlugin:
        try:
            return self._plugins[plugin_id]
        except KeyError:
            raise PluginError(f"Plugin không tồn tại: {plugin_id}") from None

    def all(self) -> list[OfficePlugin]:
        return list(self._plugins.values())
