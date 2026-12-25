"""Per-device preferences, kept in a cookie."""

DEFAULTS = {
    "display_style": "Modern",
    "video_fit": "Contain",
    "button_position": "Bottom Right",
    "accent": "0",
    "keep_awake": "on",
    "show_controls": "on",
    "show_queue": "on",
}
CHOICES = {
    "display_style": ("Modern", "Classic", "Minimal"),
    "video_fit": ("Contain", "Cover", "Fill"),
    "button_position": ("Top Left", "Top Right", "Bottom Left", "Bottom Right"),
    "accent": tuple("0123456"),
}
SWITCHES = ("keep_awake", "show_controls", "show_queue")


def clean(data) -> dict:
    result = dict(DEFAULTS)
    if not isinstance(data, dict):
        return result
    for name, allowed in CHOICES.items():
        if data.get(name) in allowed:
            result[name] = data[name]
    for name in SWITCHES:
        if data.get(name) in ("on", "off"):
            result[name] = data[name]
    return result


def from_form(form) -> dict:
    """Unticked checkboxes are absent from a form, so they mean off."""
    data = dict(form)
    for name in SWITCHES:
        data[name] = "on" if name in form else "off"
    return clean(data)
