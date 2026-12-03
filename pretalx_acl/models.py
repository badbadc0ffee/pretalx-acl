from django.db import models


class TeamRoles(models.Model):
    team = models.OneToOneField(
        "event.Team", on_delete=models.CASCADE, primary_key=True, related_name="+"
    )
    can_read_session_data = models.BooleanField(default=False)
    can_read_speaker_profiles = models.BooleanField(default=False)
    can_mark_speakers_arrived = models.BooleanField(default=False)
