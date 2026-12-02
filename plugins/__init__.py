from .base import OfficePlugin, PluginError, PluginRegistry


def build_registry() -> PluginRegistry:
    """Register every plugin here. To add a format: write plugins/<x>_plugin.py and add one line."""
    from .excel_plugin import ExcelPlugin
    from .pptx_plugin import PowerPointPlugin
    from .word_plugin import WordPlugin

    reg = PluginRegistry()
    reg.register(WordPlugin())
    reg.register(ExcelPlugin())
    reg.register(PowerPointPlugin())
    return reg


__all__ = ["OfficePlugin", "PluginError", "PluginRegistry", "build_registry"]
