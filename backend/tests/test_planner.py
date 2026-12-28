
import pytest
from unittest.mock import Mock, patch
from pydantic import ValidationError

from app.schemas.planner import ExecutionPlan
from app.services.planner import (
    GroqPlannerProvider,
    PlannerService,
    PlannerOrchestrator,
)


def test_groq_generates_execution_plan():
    planner = GroqPlannerProvider()

    plan = planner.generate_plan(
        "Analyze a CSV sales dataset and generate a monthly revenue report."
    )

    assert isinstance(plan, ExecutionPlan)
    assert plan.objective
    assert len(plan.steps) > 0
    assert plan.expected_outcome

    for step in plan.steps:
        assert step.step_number >= 1
        assert step.description


def test_planner_service_creates_plan():
    mock_provider = Mock()

    expected_plan = ExecutionPlan(
        objective="Analyze sales data",
        steps=[
            {
                "step_number": 1,
                "description": "Load sales dataset",
                "required_capabilities": ["data_analysis"],
                "required_permissions": ["process_data"],
                "runtime_operation": "analyze_csv",
            }
        ],
        expected_outcome="Monthly sales report",
    )

    mock_provider.generate_plan.return_value = expected_plan

    planner = PlannerService(provider=mock_provider)

    result = planner.create_plan("  Analyze sales data  ")

    assert result == expected_plan

    mock_provider.generate_plan.assert_called_once_with(
        "Analyze sales data"
    )


def test_planner_service_rejects_empty_objective():
    mock_provider = Mock()

    planner = PlannerService(provider=mock_provider)

    with pytest.raises(ValueError, match="Objective cannot be empty."):
        planner.create_plan("   ")

    mock_provider.generate_plan.assert_not_called()


def test_executable_plan_rejects_null_runtime_operation():
    with pytest.raises(ValidationError, match="runtime_operation"):
        ExecutionPlan(
            objective="Analyze sales",
            steps=[
                {
                    "step_number": 1,
                    "description": "Analyze CSV sales",
                    "runtime_operation": None,
                }
            ],
            expected_outcome="Sales analysis",
        )


def test_executable_plan_rejects_unsupported_runtime_operation():
    with pytest.raises(ValidationError, match="runtime_operation"):
        ExecutionPlan(
            objective="Analyze sales",
            steps=[
                {
                    "step_number": 1,
                    "description": "Identify highest-selling product",
                    "runtime_operation": "identify_highest_selling_product",
                }
            ],
            expected_outcome="Sales analysis",
        )


def test_csv_highest_selling_product_plan_is_two_supported_steps():
    provider = Mock()
    planner = PlannerService(provider=provider)

    plan = planner.create_plan(
        "Analyze this CSV sales data by product, identify the "
        "highest-selling product, and generate a report."
    )

    assert len(plan.steps) == 2
    analysis, report = plan.steps
    assert analysis.runtime_operation == "analyze_csv"
    assert analysis.runtime_parameters == {
        "amount_column": "amount",
        "group_by_column": "product",
        "identify_highest_selling_product": True,
    }
    assert analysis.required_capabilities == ["data_analysis"]
    assert analysis.required_permissions == ["process_data"]
    assert analysis.depends_on == []
    assert report.runtime_operation == "generate_report"
    assert report.runtime_parameters == {}
    assert report.required_capabilities == ["report_generation"]
    assert report.required_permissions == ["generate_reports"]
    assert report.depends_on == [1]
    provider.generate_plan.assert_not_called()


def test_highest_selling_product_plan_does_not_require_groq_credentials(
    monkeypatch,
):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    planner = PlannerService(provider=GroqPlannerProvider())

    plan = planner.create_plan(
        "Analyze this CSV, identify the highest-selling product, "
        "and generate a report."
    )

    assert [step.runtime_operation for step in plan.steps] == [
        "analyze_csv",
        "generate_report",
    ]


@patch("app.services.planner_allocation.allocate_plan")
def test_planner_orchestrator_generates_and_allocates(
    mock_allocate,
):
    db = Mock()
    mock_planner_service = Mock()

    expected_plan = ExecutionPlan(
        objective="Analyze sales data",
        steps=[
            {
                "step_number": 1,
                "description": "Analyze sales",
                "required_capabilities": ["data_analysis"],
                "required_permissions": ["process_data"],
                "runtime_operation": "analyze_csv",
            }
        ],
        expected_outcome="Sales report",
    )

    expected_allocation = Mock()

    mock_planner_service.create_plan.return_value = expected_plan
    mock_allocate.return_value = expected_allocation

    orchestrator = PlannerOrchestrator(
        planner_service=mock_planner_service
    )

    result = orchestrator.generate_and_allocate(
        db=db,
        objective="Analyze sales data",
        owner_id=1,
    )

    assert result == expected_allocation

    mock_planner_service.create_plan.assert_called_once_with(
        "Analyze sales data"
    )

    mock_allocate.assert_called_once_with(
        db=db,
        plan=expected_plan,
        owner_id=1,
    )
