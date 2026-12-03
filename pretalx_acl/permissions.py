from pretalx.event.models import Event
from pretalx.person.models import SpeakerProfile
from pretalx.submission.models import Submission
from rules import predicate, set_perm
from rules.permissions import permissions

from .apps import PluginApp
from .models import ROLE_FIELDS, TeamRoles


def _extend_team_permission(permission, role_name, object_types):
    @predicate
    def has_team_role(user, obj):
        event = getattr(obj, "event", None)
        if (
            event
            and isinstance(obj, object_types)
            and getattr(user, "is_authenticated", False)
            and PluginApp.name in event.plugin_list
        ):
            teams = event.teams.filter(members=user)
            return TeamRoles.objects.filter(
                team__in=teams, **{role_name: True}
            ).exists()
        return False

    set_perm(permission, permissions[permission] | has_team_role)


def extend_permissions():
    for role_name in ROLE_FIELDS:
        _extend_team_permission("event.orga_access_event", role_name, Event)
    _extend_team_permission(
        "submission.orga_list_submission",
        "can_read_session_data",
        (Event, Submission),
    )
    _extend_team_permission(
        "submission.view_submissioncomment",
        "can_read_session_data",
        Submission,
    )
    _extend_team_permission(
        "person.orga_list_speakerprofile",
        "can_read_speaker_profiles",
        (Event, SpeakerProfile, Submission),
    )
    _extend_team_permission(
        "person.mark_arrived_speakerprofile",
        "can_mark_speakers_arrived",
        (Event, SpeakerProfile),
    )
