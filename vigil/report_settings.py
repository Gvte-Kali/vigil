"""Shared report preferences and per-document rendering language."""
import os
from contextlib import contextmanager
from contextvars import ContextVar
from enum import Enum

from .entity import data_directory, edit_system_config, load_entity


class ReportLanguage(str, Enum):
    auto = "auto"
    fr = "fr"
    en = "en"


class DocumentLanguage(str, Enum):
    fr = "fr"
    en = "en"


_active = ContextVar("report_language", default=None)


def read_system_config(data=None):
    """Rendering and settings inspection can fall back if configuration is unreadable."""
    try:
        return load_entity(data if data is not None else data_directory())
    except (OSError, ValueError):
        return {}


def preference(config):
    value = config.get("report_language")
    return value if value in ("fr", "en") else "auto"


def get_report_language(data=None):
    return preference(read_system_config(data))


def set_report_language(value, data=None):
    value = ReportLanguage(value).value
    with edit_system_config(data if data is not None else data_directory()) as config:
        config["report_language"] = value
    return value


def resolve_language(config, *, explicit=None, interface=None):
    if explicit is not None:
        return DocumentLanguage(explicit).value
    configured = preference(config)
    if configured != "auto":
        return configured
    language = interface if interface is not None else os.environ.get("VIGIL_LANG", "")
    return "en" if language.lower() == "en" else "fr"


def effective_language():
    """Language for the current rendering context, with the historical FR fallback."""
    return _active.get() or resolve_language({})


@contextmanager
def report_language_scope(config, *, explicit=None):
    # The operation override is passed to the child environment only.
    language = (resolve_language(config, explicit=explicit) if explicit is not None else
                _active.get() or resolve_language(config, explicit=os.environ.get("VIGIL_REPORT_LANGUAGE")))
    token = _active.set(language)
    try:
        yield language
    finally:
        _active.reset(token)


LANGUAGE_LABELS = (
    ("fr", "Français (FR)", "Français (FR)"),
    ("en", "English (EN)", "English (EN)"),
    ("auto", "Automatique — langue de l’interface", "Automatic — interface language"),
)
