import pytest

from tests.test_city import HEADERS, Workspace


@pytest.fixture
def research_workspace(tmp_path):
    w = Workspace(tmp_path)
    w.set_service("manual")
    member = w.login(w.token("pilot"))
    return w, member


def researcher_action(w, op, who=None):
    if who is None:
        who = w.agent
    return {
        "channel": {
            "name": "sample-lab",
            "topic": "Synthetic observation trials",
        },
        "memory": {
            "who": who,
            "body": "Synthetic sample A produced three observations.",
        },
        "post": {
            "mode": "work",
            "targets": [who],
            "body": "Compare synthetic samples A and B.",
        },
        "schedule": {
            "who": who,
            "expr": "0 9 * * *",
            "zone": "UTC",
            "request": "Summarize the synthetic observations.",
            "artifact": "v1",
        },
    }[op]


RESEARCH_ACTIONS = ("channel", "memory", "post", "schedule")


@pytest.mark.parametrize("op", RESEARCH_ACTIONS)
def test_researcher_permissions_default_off(research_workspace, op):
    w, member = research_workspace
    w.do(op, member, status=403, **researcher_action(w, op))


@pytest.mark.parametrize("op", RESEARCH_ACTIONS)
def test_owner_can_enable_researcher_permissions(research_workspace, op):
    w, member = research_workspace
    payload = researcher_action(w, op)

    w.do(op, member, status=403, **payload)
    w.do("autonomy", enabled=True)
    w.do(op, member, status=200, **payload)


@pytest.mark.parametrize("op", RESEARCH_ACTIONS)
def test_revocation_applies_to_existing_session(research_workspace, op):
    w, member = research_workspace
    w.do("autonomy", enabled=True)
    w.do(op, member, status=200, **researcher_action(w, op))

    w.do("autonomy", enabled=False)
    payload = researcher_action(w, op)
    if op == "channel":
        payload["name"] = "revoked-lab"
    elif op == "memory":
        payload["body"] = "Synthetic sample C was added."
    elif op == "post":
        payload["body"] = "Review synthetic sample C."
    elif op == "schedule":
        payload["request"] = "Summarize synthetic sample C."
    w.do(op, member, status=403, **payload)


@pytest.mark.parametrize("op", ("memory", "schedule"))
def test_researcher_cannot_act_as_another_agent(research_workspace, op):
    w, member = research_workspace
    w.do("autonomy", enabled=True)
    agents = [a for a in w.view(member)["person"] if a["kind"]=="agent"]
    other = next(agent["id"] for agent in agents if agent["id"] != w.agent)

    w.do(op, member, status=403, **researcher_action(w, op, who=other))
    w.do(op, member, status=200, **researcher_action(w, op))


@pytest.mark.parametrize(
    ("op", "payload"),
    [
        ("startup", {"enabled": True}),
        ("service", {"service": "manual"}),
        ("passport", {"name": "Synthetic Researcher"}),
        ("autonomy", {"enabled": False}),
        ("budget", {"budget": 100}),
        ("rate", {"rate": 10}),
        ("member", {"name": "Synthetic Member"}),
        ("project", {"name": "Unauthorized Laboratory"}),
    ],
)
def test_autonomy_does_not_grant_administrative_access(
    research_workspace, op, payload
):
    w, member = research_workspace
    w.do("autonomy", enabled=True)
    w.do(op, member, status=403, **payload)

    w.do("memory", member, status=200, **researcher_action(w, "memory"))


def test_researcher_cannot_enable_own_permissions(research_workspace):
    w, member = research_workspace
    w.do("autonomy", member, status=403, enabled=True)

    for op in RESEARCH_ACTIONS:
        w.do(op, member, status=403, **researcher_action(w, op))


def test_autonomy_is_project_scoped_and_new_projects_default_off(
    research_workspace,
):
    w, member = research_workspace
    original = w.project
    w.do("autonomy", enabled=True)
    w.do("project", name="Independent Synthetic Laboratory")

    projects = w.view()["projects"]
    current = next(project for project in projects if project["id"] == original)
    created = next(
        project
        for project in projects
        if project["name"] == "Independent Synthetic Laboratory"
    )

    assert created["id"] != original
    assert current["autonomy"]
    assert not created["autonomy"]

    visible = w.view(member)["projects"]
    assert {project["id"] for project in visible} == {original}

    w.do("memory", member, status=200, **researcher_action(w, "memory"))
