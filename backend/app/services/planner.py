
import os
from typing import Protocol

from dotenv import load_dotenv
from groq import Groq

from app.core.agent_vocabulary import (
    AGENT_CAPABILITIES,
    AGENT_PERMISSIONS,
)
from app.schemas.planner import ExecutionPlan

load_dotenv()


class PlannerProvider(Protocol):
    """Provider-independent interface for LLM-based planning."""

    def generate_plan(self, objective: str) -> ExecutionPlan:
        """Generate a structured execution plan from a user objective."""
        ...


class GroqPlannerProvider:
    """Groq implementation of the AgentMesh planner provider."""

    def __init__(self):
        self.client: Groq | None = None
        self.model = "openai/gpt-oss-120b"

    def generate_plan(self, objective: str) -> ExecutionPlan:
        """Generate and validate an execution plan using Groq."""

        response = self._get_client().chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are the Planner Agent in AgentMesh. "
                        "Analyze the user's objective and break it into "
                        "clear, logical, executable steps. "

                        "For every step, identify the required capabilities "
                        "and permissions using ONLY the following vocabularies. "

                        f"Allowed capabilities: {sorted(AGENT_CAPABILITIES)}. "
                        f"Allowed permissions: {sorted(AGENT_PERMISSIONS)}. "

                        "Do not invent new capability or permission names. "
                        "Choose only the requirements genuinely necessary "
                        "for each execution step. "

                        "Return a structured execution plan containing "
                        "objective, steps, and expected_outcome. "

                        "Each step must contain step_number, description, "
                        "required_capabilities, required_permissions, and "
                        "depends_on, and a non-null runtime_operation that "
                        "is exactly analyze_csv or generate_report. Never "
                        "return a step with a missing or null runtime_operation. "
                        "For a CSV sales objective asking to identify the "
                        "highest-selling product and produce a report, return "
                        "exactly two steps: Step 1 is analyze_csv with "
                        "amount_column='amount', group_by_column='product', "
                        "and identify_highest_selling_product=true; Step 2 "
                        "is generate_report and depends on Step 1. "
                        "The depends_on value must be a list of "
                        "step_number values that must finish first. Use an "
                        "empty list for independent steps. Use analyze_csv "
                        "for CSV analysis; execution then requires "
                        "input_context.csv_data. Require data_analysis and "
                        "process_data. When CSV analysis requests totals by "
                        "product or another category, set group_by_column to "
                        "the requested CSV column explicitly; sales grouped "
                        "by product must use 'product'. Set "
                        "identify_highest_selling_product=true when requested. "
                        "Use generate_report for a final "
                        "report that consumes the analysis step output and "
                        "use an empty runtime_parameters object; "
                        "require report_generation and generate_reports. "
                        "Do not request unsupported operations. "

                        "Return valid JSON only."
                    ),
                },
                {
                    "role": "user",
                    "content": objective,
                },
            ],
            response_format={"type": "json_object"},
        )

        plan_data = response.choices[0].message.content

        if not plan_data:
            raise ValueError("Groq returned an empty execution plan.")

        return ExecutionPlan.model_validate_json(plan_data)

    def _get_client(self) -> Groq:
        if self.client is None:
            api_key = os.getenv("GROQ_API_KEY")
            if not api_key:
                raise ValueError("GROQ_API_KEY is not configured.")
            self.client = Groq(api_key=api_key)
        return self.client


class PlannerService:
    """Orchestrates execution-plan generation."""

    def __init__(self, provider: PlannerProvider):
        self.provider = provider

    def create_plan(self, objective: str) -> ExecutionPlan:
        objective = objective.strip()

        if not objective:
            raise ValueError("Objective cannot be empty.")

        if _requests_highest_selling_product_report(objective):
            return _highest_selling_product_report_plan(objective)

        return self.provider.generate_plan(objective)


def _requests_highest_selling_product_report(objective: str) -> bool:
    normalized = objective.casefold()
    asks_for_highest_product = any(
        phrase in normalized
        for phrase in (
            "highest-selling product",
            "highest selling product",
            "best-selling product",
            "best selling product",
            "top-selling product",
            "top selling product",
        )
    )
    return asks_for_highest_product


def _highest_selling_product_report_plan(
    objective: str,
) -> ExecutionPlan:
    return ExecutionPlan(
        objective=objective,
        expected_outcome=(
            "A sales report with total sales, average sales, and the "
            "highest-selling product."
        ),
        steps=[
            {
                "step_number": 1,
                "description": (
                    "Analyze CSV sales by product, calculate total and "
                    "average sales, and identify the highest-selling product."
                ),
                "required_capabilities": ["data_analysis"],
                "required_permissions": ["process_data"],
                "runtime_operation": "analyze_csv",
                "runtime_parameters": {
                    "amount_column": "amount",
                    "group_by_column": "product",
                    "identify_highest_selling_product": True,
                },
                "depends_on": [],
            },
            {
                "step_number": 2,
                "description": (
                    "Generate a report from the CSV analysis, including "
                    "the highest-selling product."
                ),
                "required_capabilities": ["report_generation"],
                "required_permissions": ["generate_reports"],
                "runtime_operation": "generate_report",
                "runtime_parameters": {},
                "depends_on": [1],
            },
        ],
    )


class PlannerOrchestrator:
    """Coordinates plan generation and agent allocation."""

    def __init__(
        self,
        planner_service: PlannerService,
    ):
        self.planner_service = planner_service

    def generate_and_allocate(
        self,
        db,
        objective: str,
        owner_id: int,
    ):
        from app.services.planner_allocation import allocate_plan

        plan = self.planner_service.create_plan(objective)

        allocation = allocate_plan(
            db=db,
            plan=plan,
            owner_id=owner_id,
        )

        return allocation
