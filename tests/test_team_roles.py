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

    for name, label in ROLE_LABELS.items():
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
    response = client.post(
        create_team_url,
        {"name": "Welcome team", "limit_events": [event.pk], role: "on"},
    )

    assert response.status_code == 302
    team = event.organiser.teams.get(name="Welcome team")
    page = team_page(client.get(team.orga_urls.base))
    assert page.select_one(f'input[name="{role}"][checked]')


def test_session_data_role_can_be_selected_and_cleared(client, event):
    team = event.organiser.teams.create(
        name="Reviewers", all_events=True, is_reviewer=True
    )
    url = team.orga_urls.base
    data = {"name": team.name, "all_events": "on", "is_reviewer": "on"}

    assert client.post(url, data | {"can_read_session_data": "on"}).status_code == 302
    assert team_page(client.get(url)).select_one(
        'input[name="can_read_session_data"][checked]'
    )

    assert client.post(url, data).status_code == 302
    page = team_page(client.get(url))
    assert page.select_one('input[name="can_read_session_data"]:not([checked])')
    assert page.select_one('input[name="is_reviewer"][checked]')


@pytest.mark.parametrize("role_to_clear", ROLE_LABELS)
def test_clearing_one_role_keeps_the_others_selected(client, event, role_to_clear):
    team = event.organiser.teams.create(
        name="Editors", all_events=True, can_change_submissions=True
    )
    url = team.orga_urls.base
    data = {"name": team.name, "all_events": "on", "can_change_submissions": "on"}
    roles = set(ROLE_LABELS)

    for selection in (roles, roles - {role_to_clear}):
        assert (
            client.post(url, data | dict.fromkeys(selection, "on")).status_code == 302
        )
        page = team_page(client.get(url))
        checked = {
            box["name"] for box in page.select('input[type="checkbox"][name][checked]')
        }
        assert checked & roles == selection
        assert "can_change_submissions" in checked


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
    page = BeautifulSoup(response.content, "html.parser")
    assert str(event.name) in page.select_one("#main-title").get_text()
    assert page.select_one("#timeline-steps")
    assert page.select_one(".dashboard-list .dashboard-block")


def test_can_read_session_data_allows_access_to_event_dashboard(
    client, event, other_event, role_team
):
    TeamRoles.objects.create(team=role_team, can_read_session_data=True)
    assert client.get(other_event.orga_urls.base).status_code == 404

    event.plugins = ""
    event.save(update_fields=["plugins"])
    assert client.get(event.orga_urls.base).status_code == 404

    role_team.all_events = True
    role_team.save(update_fields=["all_events"])
    assert client.get(other_event.orga_urls.base).status_code == 200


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
    assert client.get(other_event.orga_urls.submissions).status_code == 404

    event.plugins = ""
    event.save(update_fields=["plugins"])
    assert client.get(event.orga_urls.submissions).status_code == 404

    role_team.all_events = True
    role_team.save(update_fields=["all_events"])
    assert client.get(other_event.orga_urls.submissions).status_code == 200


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


def test_can_read_speaker_profiles_grants_orga_list_speakerprofile(
    client, event, role_team
):
    roles = TeamRoles.objects.create(team=role_team, can_read_speaker_profiles=True)
    member = role_team.members.get()
    permission = "person.orga_list_speakerprofile"
    name = "Example speaker"
    with scopes_disabled():
        speaker = SpeakerProfile.objects.create(
            event=event,
            user=User.objects.create_user(email="speaker@example.org"),
            name=name,
        )
        submission = event.submissions.create(
            title="Example proposal", submission_type=event.cfp.default_type
        )
        submission.speakers.add(speaker)

    assert member.has_perm(permission, event)
    assert member.has_perm(permission, speaker)
    assert member.has_perm(permission, submission)

    roles.can_read_session_data = True
    roles.save(update_fields=["can_read_session_data"])

    listing = client.get(event.orga_urls.speakers)
    detail = client.get(speaker.orga_urls.base)
    assert (listing.status_code, detail.status_code) == (200, 200)
    assert name.encode() in listing.content
    assert name.encode() in detail.content


def test_can_read_speaker_profiles_allows_access_to_submission_speakers(
    client, event, role_team
):
    roles = TeamRoles.objects.create(team=role_team, can_read_session_data=True)
    with scopes_disabled():
        speaker = SpeakerProfile.objects.create(
            event=event,
            user=User.objects.create_user(email="speaker@example.org"),
            name="Example speaker",
        )
        submission = event.submissions.create(
            title="Example proposal", submission_type=event.cfp.default_type
        )
        submission.speakers.add(speaker)

    assert client.get(submission.orga_urls.speakers).status_code == 404

    roles.can_read_speaker_profiles = True
    roles.save(update_fields=["can_read_speaker_profiles"])
    response = client.get(submission.orga_urls.speakers)
    assert response.status_code == 200
    assert b"Example speaker" in response.content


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
