import datetime as dt

import pytest
from bs4 import BeautifulSoup
from django.urls import reverse
from django_scopes import scopes_disabled
from pretalx.event.domain.event import create_event
from pretalx.event.models import Organiser
from pretalx.person.models import User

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
    with scopes_disabled():
        return create_event(
            organiser=organiser,
            name="Example Conference",
            slug="conference",
            locales=["en"],
            date_from=dt.date(2027, 3, 1),
            date_to=dt.date(2027, 3, 2),
            email="organiser@example.org",
            plugins="pretalx_acl",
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
