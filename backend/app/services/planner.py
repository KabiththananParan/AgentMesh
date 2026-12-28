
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
        api_key = os.getenv("GROQ_API_KEY")

        if not api_key:
            raise ValueError("GROQ_API_KEY is not configured.")

        self.client = Groq(api_key=api_key)
        self.model = "openai/gpt-oss-120b"

    def generate_plan(self, objective: str) -> ExecutionPlan:
        """Generate and validate an execution plan using Groq."""

        response = self.client.chat.completions.create(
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
                        "depends_on. The depends_on value must be a list of "
                        "step_number values that must finish first. Use an "
                        "empty list for independent steps. If a built-in "
                        "runtime operation directly applies, also set "
                        "runtime_operation to analyze_csv or generate_report "
                        "and runtime_parameters to its JSON parameters. "
                        "Use analyze_csv only when the objective explicitly "
                        "requires CSV analysis; execution then requires "
                        "input_context.csv_data. Require data_analysis and "
                        "process_data. When CSV analysis requests totals by "
                        "product or another category, set group_by_column to "
                        "the requested CSV column explicitly; sales grouped "
                        "by product must use 'product'. Use generate_report "
                        "for a final "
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


class PlannerService:
    """Orchestrates execution-plan generation."""

    def __init__(self, provider: PlannerProvider):
        self.provider = provider

    def create_plan(self, objective: str) -> ExecutionPlan:
        objective = objective.strip()

        if not objective:
            raise ValueError("Objective cannot be empty.")

        return self.provider.generate_plan(objective)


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
