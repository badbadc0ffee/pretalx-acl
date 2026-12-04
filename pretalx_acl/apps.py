from pathlib import Path

from django.apps import AppConfig
from django.conf import settings
from django.utils.translation import gettext_lazy

from . import __version__


class PluginApp(AppConfig):
    name = "pretalx_acl"
    verbose_name = "pretalx access control"

    class PretalxPluginMeta:
        name = "pretalx access control"
        author = "Florian Mösch"
        description = gettext_lazy("Custom access control for pretalx events.")
        version = __version__
        category = "FEATURE"

    def ready(self):
        from .permissions import extend_permissions

        # Install the proposal filter before Pretalx views import the query.
        extend_permissions()

        from pretalx.orga.views.organiser import TeamView
        from pretalx.orga.views.speaker import SpeakerToggleArrived

        from .forms import TeamForm

        settings.TEMPLATES[0]["DIRS"].append(Path(self.path) / "templates")
        TeamView.form_class = TeamForm
        SpeakerToggleArrived.permission_required = "person.mark_arrived_speakerprofile"
