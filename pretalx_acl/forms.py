from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from pretalx.common.validators import validate_event_scope_coverage
from pretalx.event.interfaces.forms import TeamForm as PretalxTeamForm
from pretalx.event.validators.team import TEAM_PERMISSION_FIELDS

from .models import ROLE_FIELDS, TeamRoles


class TeamForm(PretalxTeamForm):
    can_read_session_data = forms.BooleanField(
        label=_("Can read session data"), required=False
    )
    can_read_speaker_profiles = forms.BooleanField(
        label=_("Can read speaker profiles"), required=False
    )
    can_mark_speakers_arrived = forms.BooleanField(
        label=_("Can mark speakers arrived"), required=False
    )
    limit_to_accepted = forms.BooleanField(
        label=_("Limit access to accepted proposals and speakers"), required=False
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk is not None:
            self.initial.update(
                TeamRoles.objects.filter(team=self.instance)
                .values(*ROLE_FIELDS)
                .first()
                or {}
            )

    def permission_fields(self):
        return [self[name] for name in TEAM_PERMISSION_FIELDS]

    def extra_permission_fields(self):
        return [self[name] for name in ROLE_FIELDS]

    def clean(self):
        if not any(
            self.cleaned_data.get(name)
            for name in ROLE_FIELDS
            if name != "limit_to_accepted"
        ):
            return super().clean()

        # The plugin's roles satisfy the team form's required selection.
        data = super(PretalxTeamForm, self).clean()
        try:
            validate_event_scope_coverage(
                all_events=data.get("all_events"), limit_events=data.get("limit_events")
            )
        except ValidationError as exc:
            self.add_error("limit_events", exc.message_dict["limit_events"])
        return data

    def _save_m2m(self):
        super()._save_m2m()
        roles = {name: self.cleaned_data[name] for name in ROLE_FIELDS}
        if any(roles.values()):
            TeamRoles.objects.update_or_create(team=self.instance, defaults=roles)
        else:
            TeamRoles.objects.filter(team=self.instance).delete()
