import datetime as dt

import pytest
from bs4 import BeautifulSoup
from django.urls import reverse
from django.utils.timezone import now
from django_scopes import scopes_disabled
from pretalx.event.domain.event import create_event
from pretalx.event.models import Organiser
from pretalx.person.models import SpeakerProfile, User
from pretalx.submission.models import SubmissionStates

from pretalx_acl.models import TeamRoles

pytestmark = pytest.mark.django_db

ROLE_LABELS = {
    "can_read_session_data": "Can read session data",
    "can_read_speaker_profiles": "Can read speaker profiles",
    "can_mark_speakers_arrived": "Can mark speakers arrived",
}


@pytest.fixture
def event(client):
    organiser = Organiser.objects.create(name="Example Events", slug="example")
    manager = User.objects.create_user(email="manager@example.org")
    team = organiser.teams.create(
        name="Managers",
        all_events=True,
        can_change_teams=True,
        can_change_event_settings=True,
    )
    team.members.add(manager)
    client.force_login(manager)
    today = now().date()
    with scopes_disabled():
        return create_event(
            organiser=organiser,
            name="Example Conference",
            slug="conference",
            locales=["en"],
            date_from=today,
            date_to=today + dt.timedelta(days=1),
            email="organiser@example.org",
            plugins="pretalx_acl",
        )


@pytest.fixture
def other_event(event):
    with scopes_disabled():
        return create_event(
            organiser=event.organiser,
            name="Other Conference",
            slug="other",
            locales=event.locales,
            date_from=event.date_from,
            date_to=event.date_to,
            email=event.email,
            plugins=event.plugins,
        )


@pytest.fixture
def create_team_url(event):
    return reverse(
        "orga:organiser.teams.create", kwargs={"organiser": event.organiser.slug}
    )


def team_page(response):
    assert response.status_code == 200
    return BeautifulSoup(response.content, "html.parser")


def test_team_dialog_shows_extra_roles(client, create_team_url):
    page = team_page(client.get(create_team_url))
    labels = ROLE_LABELS | {
        "limit_to_accepted": "Limit access to accepted proposals and speakers"
    }
    for name, label in labels.items():
        checkboxes = page.select(f'input[type="checkbox"][name="{name}"]')
        assert len(checkboxes) == 1
        checkbox = checkboxes[0]
        assert (
            page.select_one(f'label[for="{checkbox["id"]}"]').get_text(strip=True)
            == label
        )
        assert not checkbox.has_attr("checked")


@pytest.mark.parametrize("role", ROLE_LABELS)
def test_role_can_be_saved_alone(client, create_team_url, event, role):
    data = {"name": "Welcome team", "limit_events": [event.pk], role: "on"}
    assert client.post(create_team_url, data).status_code == 302
    team = event.organiser.teams.get(name=data["name"])
    assert getattr(TeamRoles.objects.get(team=team), role)


def checked_team_fields(response):
    return {
        checkbox["name"]
        for checkbox in team_page(response).select(
            'input[type="checkbox"][name][checked]'
        )
    }


def test_team_can_edit_acl_fields(client, event, create_team_url):
    fields = set(ROLE_LABELS) | {"limit_to_accepted"}
    native_roles = {"can_change_submissions", "is_reviewer"}
    relevant_fields = fields | native_roles
    data = {"name": "Editors", "all_events": "on"} | dict.fromkeys(native_roles, "on")
    assert (
        client.post(create_team_url, data | dict.fromkeys(fields, "on")).status_code
        == 302
    )

    url = event.organiser.teams.get(name=data["name"]).orga_urls.base
    assert checked_team_fields(client.get(url)) & relevant_fields == relevant_fields

    selections = [fields - {field} for field in fields]
    selections.append(set())
    for selected in selections:
        assert client.post(url, data | dict.fromkeys(selected, "on")).status_code == 302
        assert (
            checked_team_fields(client.get(url)) & relevant_fields
            == selected | native_roles
        )


@pytest.mark.parametrize(
    "selection", [{"all_events": "on"}, {"can_read_session_data": "on"}]
)
def test_team_still_requires_a_role_and_event_scope(
    client, create_team_url, event, selection
):
    response = client.post(create_team_url, {"name": "Incomplete team", **selection})

    assert response.status_code == 200
    assert not event.organiser.teams.filter(name="Incomplete team").exists()


@pytest.fixture
def role_team(client, event):
    team = event.organiser.teams.create(name="Welcome team")
    team.limit_events.add(event)
    member = User.objects.create_user(email="member@example.org")
    team.members.add(member)
    client.force_login(member)
    return team


@pytest.mark.parametrize("role", ROLE_LABELS)
def test_role_grants_orga_access_event(client, event, role_team, role):
    TeamRoles.objects.create(team=role_team, **{role: True})
    member = role_team.members.get()
    permission = "event.orga_access_event"
    assert member.has_perm(permission, event)
    assert not member.has_perm(permission, SpeakerProfile(event=event))

    response = client.get(event.orga_urls.base)
    assert response.status_code == 200
    assert str(event.name).encode() in response.content


def test_can_read_session_data_grants_orga_list_submission(client, event, role_team):
    TeamRoles.objects.create(team=role_team, can_read_session_data=True)
    member = role_team.members.get()
    permission = "submission.orga_list_submission"
    assert member.has_perm(permission, event)

    title = "Example proposal"
    with scopes_disabled():
        submission = event.submissions.create(
            title=title, submission_type=event.cfp.default_type
        )

    assert member.has_perm(permission, submission)
    assert not member.has_perm(permission, SpeakerProfile(event=event))

    listing = client.get(event.orga_urls.submissions)
    detail = client.get(submission.orga_urls.base)
    assert (listing.status_code, detail.status_code) == (200, 200)
    assert title.encode() in listing.content
    assert title.encode() in detail.content


def test_can_read_session_data_allows_access_to_submission_data(
    client, event, other_event, role_team
):
    roles = TeamRoles.objects.create(
        team=role_team,
        can_read_speaker_profiles=True,
        can_mark_speakers_arrived=True,
    )
    assert client.get(event.orga_urls.submissions).status_code == 404

    roles.can_read_session_data = True
    roles.save(update_fields=["can_read_session_data"])

    def access_statuses(target):
        return (
            client.get(target.orga_urls.base).status_code,
            client.get(target.orga_urls.submissions).status_code,
        )

    assert access_statuses(other_event) == (404, 404)
    event.plugins = ""
    event.save(update_fields=["plugins"])
    assert access_statuses(event) == (404, 404)

    role_team.all_events = True
    role_team.save(update_fields=["all_events"])
    assert access_statuses(other_event) == (200, 200)


@pytest.mark.parametrize(
    ("state", "native_grant", "can_view"),
    (
        (SubmissionStates.ACCEPTED, False, True),
        (SubmissionStates.CONFIRMED, True, True),
        (SubmissionStates.SUBMITTED, False, False),
        (SubmissionStates.REJECTED, True, False),
    ),
)
def test_limit_to_accepted_filters_proposals_and_speakers(
    client, event, other_event, role_team, state, native_grant, can_view
):
    limited_team = event.organiser.teams.create(
        name="Limited team", can_change_event_settings=True
    )
    limited_team.limit_events.add(other_event)
    limited_team.members.add(role_team.members.get())
    TeamRoles.objects.create(team=limited_team, limit_to_accepted=True)

    if native_grant:
        role_team.can_change_submissions = True
        role_team.save(update_fields=["can_change_submissions"])
    else:
        TeamRoles.objects.create(
            team=role_team, can_read_session_data=True, can_read_speaker_profiles=True
        )

    with scopes_disabled():
        submission = event.submissions.create(
            title="Example proposal",
            submission_type=event.cfp.default_type,
            state=state,
        )
        speaker = submission.speakers.create(
            event=event,
            user=User.objects.create_user(email="speaker@example.org"),
            name="Example speaker",
        )
        if state in SubmissionStates.accepted_states:
            pending = event.submissions.create(
                title="Pending proposal", submission_type=event.cfp.default_type
            )
            pending.speakers.add(speaker)

    proposals = client.get(event.orga_urls.submissions)
    speakers = client.get(event.orga_urls.speakers)
    assert (proposals.status_code, speakers.status_code) == (200, 200)
    status = 200 if can_view else 404
    assert (
        b"Example proposal" in proposals.content,
        b"Example speaker" in speakers.content,
        client.get(submission.orga_urls.base).status_code,
        client.get(speaker.orga_urls.base).status_code,
    ) == (can_view, can_view, status, status)


def test_can_read_session_data_allows_reading_submission_comments(
    client, event, role_team
):
    TeamRoles.objects.create(team=role_team, can_read_session_data=True)
    with scopes_disabled():
        submission = event.submissions.create(
            title="Example proposal", submission_type=event.cfp.default_type
        )
        submission.comments.create(
            user=User.objects.create_user(email="commenter@example.org"),
            text="Example comment",
        )
        member = role_team.members.get()
        assert member.has_perm("submission.view_submissioncomment", submission)

    response = client.get(submission.orga_urls.comments)
    assert response.status_code == 200
    assert b"Example comment" in response.content


@pytest.fixture
def submission_and_speaker(event):
    with scopes_disabled():
        submission = event.submissions.create(
            title="Example proposal", submission_type=event.cfp.default_type
        )
        speaker = submission.speakers.create(
            event=event,
            user=User.objects.create_user(email="speaker@example.org"),
            name="Example speaker",
        )
    return submission, speaker


def test_can_read_speaker_profiles_grants_orga_list_speakerprofile(
    client, event, role_team, submission_and_speaker
):
    roles = TeamRoles.objects.create(team=role_team, can_read_speaker_profiles=True)
    member = role_team.members.get()
    permission = "person.orga_list_speakerprofile"
    submission, speaker = submission_and_speaker

    assert member.has_perm(permission, event)
    assert member.has_perm(permission, speaker)
    assert member.has_perm(permission, submission)

    roles.can_read_session_data = True
    roles.save(update_fields=["can_read_session_data"])

    listing = client.get(event.orga_urls.speakers)
    detail = client.get(speaker.orga_urls.base)
    assert (listing.status_code, detail.status_code) == (200, 200)
    assert speaker.name.encode() in listing.content
    assert speaker.name.encode() in detail.content


def test_can_read_speaker_profiles_allows_access_to_submission_speakers(
    client, role_team, submission_and_speaker
):
    roles = TeamRoles.objects.create(team=role_team, can_read_session_data=True)
    submission, speaker = submission_and_speaker

    assert client.get(submission.orga_urls.speakers).status_code == 404

    roles.can_read_speaker_profiles = True
    roles.save(update_fields=["can_read_speaker_profiles"])
    response = client.get(submission.orga_urls.speakers)
    assert response.status_code == 200
    assert speaker.name.encode() in response.content


def test_can_mark_speakers_arrived_grants_mark_arrived_speakerprofile(event, role_team):
    TeamRoles.objects.create(team=role_team, can_mark_speakers_arrived=True)
    member = role_team.members.get()
    permission = "person.mark_arrived_speakerprofile"
    speaker = SpeakerProfile(event=event)

    assert member.has_perm(permission, event)
    assert member.has_perm(permission, speaker)


def test_can_mark_speakers_arrived_allows_marking_arrival(client, event, role_team):
    TeamRoles.objects.create(
        team=role_team,
        can_read_session_data=True,
        can_read_speaker_profiles=True,
        can_mark_speakers_arrived=True,
    )
    with scopes_disabled():
        speaker = SpeakerProfile.objects.create(
            event=event,
            user=User.objects.create_user(email="speaker@example.org"),
            name="Example speaker",
        )
        submission = event.submissions.create(
            title="Example proposal",
            submission_type=event.cfp.default_type,
            state=SubmissionStates.ACCEPTED,
        )
        submission.speakers.add(speaker)

    response = client.post(speaker.orga_urls.toggle_arrived)
    assert response.status_code == 302
    with scopes_disabled():
        speaker.refresh_from_db()
    assert speaker.has_arrived
