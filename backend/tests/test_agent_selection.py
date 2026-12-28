
from unittest.mock import MagicMock

from app.models.agent import Agent
from app.services.agent_selection import select_best_agent


def test_select_best_agent_returns_top_ranked_agent(monkeypatch):
    db = MagicMock()

    first_agent = MagicMock(spec=Agent)
    first_agent.id = 1
    first_agent.name = "HighRankedAgent"

    second_agent = MagicMock(spec=Agent)
    second_agent.id = 2
    second_agent.name = "SecondRankedAgent"

    ranked_agents = [first_agent, second_agent]

    # Mock discovery so this test focuses on selection behavior.
    from app.services import agent_selection

    monkeypatch.setattr(
        agent_selection,
        "discover_and_rank_agents",
        MagicMock(return_value=ranked_agents),
    )

    selected_agent = select_best_agent(
        db=db,
        required_capabilities=["data_analysis"],
        required_permissions=["read_data"],
    )

    assert selected_agent is first_agent



def test_select_best_agent_returns_none_when_no_candidates(monkeypatch):
    db = MagicMock()

    from app.services import agent_selection

    monkeypatch.setattr(
        agent_selection,
        "discover_and_rank_agents",
        MagicMock(return_value=[]),
    )

    selected_agent = select_best_agent(
        db=db,
        required_capabilities=["nonexistent_capability"],
    )

    assert selected_agent is None




def test_select_best_agent_forwards_requirements(monkeypatch):
    db = MagicMock()

    from app.services import agent_selection

    discovery_mock = MagicMock(return_value=[])

    monkeypatch.setattr(
        agent_selection,
        "discover_and_rank_agents",
        discovery_mock,
    )

    select_best_agent(
        db=db,
        required_capabilities=["data_analysis", "web_search"],
        required_permissions=["read_data"],
        owner_id=1,
    )

    discovery_mock.assert_called_once_with(
        db=db,
        required_capabilities=["data_analysis", "web_search"],
        required_permissions=["read_data"],
        owner_id=1,
    )
