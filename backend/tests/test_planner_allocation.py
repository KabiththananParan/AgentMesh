
from unittest.mock import Mock, patch

from app.schemas.planner import ExecutionPlan
from app.services.planner_allocation import allocate_plan


@patch("app.services.planner_allocation.select_best_agent")
def test_allocate_plan_selects_agents_for_all_steps(mock_select):
    db = Mock()

    agent_one = Mock()
    agent_one.id = 1
    agent_one.name = "Data Analyst"

    agent_two = Mock()
    agent_two.id = 2
    agent_two.name = "Report Generator"

    mock_select.side_effect = [agent_one, agent_two]

    plan = ExecutionPlan(
        objective="Analyze sales and generate a report",
        steps=[
            {
                "step_number": 1,
                "description": "Analyze sales data",
                "required_capabilities": ["data_analysis"],
                "required_permissions": ["process_data"],
                "runtime_operation": "analyze_csv",
                "depends_on": [],
            },
            {
                "step_number": 2,
                "description": "Generate business report",
                "required_capabilities": ["report_generation"],
                "required_permissions": ["generate_reports"],
                "runtime_operation": "generate_report",
                "depends_on": [1],
            },
        ],
        expected_outcome="Completed business report",
    )

    result = allocate_plan(
        db=db,
        plan=plan,
        owner_id=1,
    )

    assert result.total_steps == 2
    assert result.allocated_steps == 2
    assert result.unallocated_steps == 0

    assert result.allocations[0].agent_name == "Data Analyst"
    assert result.allocations[1].agent_name == "Report Generator"

    assert mock_select.call_count == 2
    
    

@patch("app.services.planner_allocation.select_best_agent")
def test_allocate_plan_handles_no_suitable_agent(mock_select):
    db = Mock()
    mock_select.return_value = None

    plan = ExecutionPlan(
        objective="Analyze customer feedback",
        steps=[
            {
                "step_number": 1,
                "description": "Analyze customer feedback",
                "required_capabilities": ["data_analysis"],
                "required_permissions": ["process_data"],
                "runtime_operation": "analyze_csv",
            }
        ],
        expected_outcome="Customer sentiment report",
    )

    result = allocate_plan(
        db=db,
        plan=plan,
        owner_id=1,
    )

    assert result.total_steps == 1
    assert result.allocated_steps == 0
    assert result.unallocated_steps == 1

    allocation = result.allocations[0]

    assert allocation.agent_id is None
    assert allocation.agent_name is None
    assert allocation.allocation_status == "unallocated"



@patch("app.services.planner_allocation.select_best_agent")
def test_allocate_plan_handles_mixed_allocation(mock_select):
    db = Mock()

    agent = Mock()
    agent.id = 5
    agent.name = "Data Analyst"

    mock_select.side_effect = [agent, None]

    plan = ExecutionPlan(
        objective="Analyze and report sales data",
        steps=[
            {
                "step_number": 1,
                "description": "Analyze sales data",
                "required_capabilities": ["data_analysis"],
                "required_permissions": ["process_data"],
                "runtime_operation": "analyze_csv",
                "depends_on": [],
            },
            {
                "step_number": 2,
                "description": "Generate sales report",
                "required_capabilities": ["report_generation"],
                "required_permissions": ["generate_reports"],
                "runtime_operation": "generate_report",
                "depends_on": [1],
            },
        ],
        expected_outcome="Sales analysis with visualizations",
    )

    result = allocate_plan(
        db=db,
        plan=plan,
        owner_id=1,
    )

    assert result.total_steps == 2
    assert result.allocated_steps == 1
    assert result.unallocated_steps == 1

    assert result.allocations[0].agent_name == "Data Analyst"
    assert result.allocations[0].allocation_status == "allocated"

    assert result.allocations[1].agent_id is None
    assert result.allocations[1].allocation_status == "unallocated"
