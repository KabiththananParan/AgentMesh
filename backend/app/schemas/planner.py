
import json
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.agent_vocabulary import (
    AGENT_CAPABILITIES,
    AGENT_PERMISSIONS,
)


class PlannerRequest(BaseModel):
    objective: str = Field(
        min_length=1,
        max_length=5000,
        description="The objective the user wants AgentMesh to accomplish.",
    )
    input_context: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_input_context_size(self):
        try:
            serialized = json.dumps(
                self.input_context,
                allow_nan=False,
                separators=(",", ":"),
            )
        except (TypeError, ValueError) as error:
            raise ValueError(
                "Input context must contain JSON-compatible values."
            ) from error
        if len(serialized.encode("utf-8")) > 2_500_000:
            raise ValueError("Input context exceeds the 2.5 MB limit.")
        return self


class PlanStep(BaseModel):
    step_number: int = Field(ge=1)
    description: str = Field(min_length=1)
    required_capabilities: list[str] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=list)
    runtime_operation: Literal[
        "analyze_csv",
        "generate_report",
    ] | None = None
    runtime_parameters: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[int] | None = Field(
        default=None,
        description=(
            "Step numbers that must complete first. When omitted, the "
            "previous numbered step is used for backward compatibility."
        ),
    )

    @field_validator("required_capabilities")
    @classmethod
    def validate_capabilities(cls, values):
        invalid = set(values) - AGENT_CAPABILITIES

        if invalid:
            raise ValueError(
                f"Unsupported capabilities: {sorted(invalid)}"
            )

        return values

    @field_validator("required_permissions")
    @classmethod
    def validate_permissions(cls, values):
        invalid = set(values) - AGENT_PERMISSIONS

        if invalid:
            raise ValueError(
                f"Unsupported permissions: {sorted(invalid)}"
            )

        return values

    @field_validator("depends_on")
    @classmethod
    def validate_dependencies(cls, values):
        if values is not None and len(values) != len(set(values)):
            raise ValueError("Step dependencies must be unique.")
        return values


class ExecutionPlan(BaseModel):
    objective: str = Field(min_length=1)
    steps: list[PlanStep] = Field(min_length=1)
    expected_outcome: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_step_dependencies(self):
        validate_plan_dependencies(self.steps)
        return self


def effective_step_dependencies(
    steps: list[PlanStep],
) -> dict[int, list[int]]:
    ordered_steps = sorted(steps, key=lambda step: step.step_number)
    dependencies: dict[int, list[int]] = {}

    for index, step in enumerate(ordered_steps):
        if step.depends_on is not None:
            dependencies[step.step_number] = step.depends_on
        elif index == 0:
            dependencies[step.step_number] = []
        else:
            dependencies[step.step_number] = [
                ordered_steps[index - 1].step_number
            ]

    return dependencies


def validate_plan_dependencies(steps: list[PlanStep]) -> None:
    step_numbers = [step.step_number for step in steps]
    if len(step_numbers) != len(set(step_numbers)):
        raise ValueError("Plan step numbers must be unique.")

    dependencies = effective_step_dependencies(steps)
    known_steps = set(step_numbers)

    for step_number, required_steps in dependencies.items():
        if step_number in required_steps:
            raise ValueError(
                f"Step {step_number} cannot depend on itself."
            )
        unknown_steps = set(required_steps) - known_steps
        if unknown_steps:
            raise ValueError(
                f"Step {step_number} depends on unknown steps: "
                f"{sorted(unknown_steps)}"
            )

    visiting: set[int] = set()
    visited: set[int] = set()

    def visit(step_number: int) -> None:
        if step_number in visiting:
            raise ValueError("Plan step dependencies contain a cycle.")
        if step_number in visited:
            return

        visiting.add(step_number)
        for dependency in dependencies[step_number]:
            visit(dependency)
        visiting.remove(step_number)
        visited.add(step_number)

    for step_number in dependencies:
        visit(step_number)
