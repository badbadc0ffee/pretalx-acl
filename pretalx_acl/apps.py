from django.apps import AppConfig
from django.utils.translation import gettext_lazy

from . import __version__


class PluginApp(AppConfig):
    name = "pretalx_acl"
    verbose_name = "pretalx ACL"

    class PretalxPluginMeta:
        name = "pretalx ACL"
        author = "Florian Mösch"
        description = gettext_lazy("Custom access control for pretalx events.")
        version = __version__
        category = "FEATURE"
