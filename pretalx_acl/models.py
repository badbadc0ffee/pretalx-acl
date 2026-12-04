from django.db import models

ROLE_FIELDS = (
    "can_read_session_data",
    "can_read_speaker_profiles",
    "can_mark_speakers_arrived",
    "limit_to_accepted",
)


class TeamRoles(models.Model):
    team = models.OneToOneField(
        "event.Team", on_delete=models.CASCADE, primary_key=True, related_name="+"
    )
    can_read_session_data = models.BooleanField(default=False)
    can_read_speaker_profiles = models.BooleanField(default=False)
    can_mark_speakers_arrived = models.BooleanField(default=False)
    limit_to_accepted = models.BooleanField(default=False)
