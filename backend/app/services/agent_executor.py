import csv
import html
import io
from decimal import Decimal, InvalidOperation
from time import perf_counter
from typing import Protocol
from urllib.parse import urljoin

import httpx
from pydantic import ValidationError

from app.core.config import settings
from app.core.agent_vocabulary import AGENT_CAPABILITIES, AGENT_PERMISSIONS
from app.schemas.execution import (
    AgentExecutionRequest,
    AgentExecutionResult,
    AgentRuntimeResponse,
)


class AgentExecutionError(Exception):
    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        outcome_unknown: bool = False,
    ):
        self.retryable = retryable
        self.outcome_unknown = outcome_unknown
        super().__init__(message)


class AgentExecutor(Protocol):
    def is_operation_retry_safe(self, operation: str | None) -> bool:
        """Return whether repeating an operation cannot duplicate side effects."""
        ...

    def execute(
        self,
        request: AgentExecutionRequest,
    ) -> AgentExecutionResult:
        """Dispatch a step to a configured agent runtime."""
        ...


class LocalAgentExecutor:
    """Run a small, explicit set of bounded data/report operations."""

    max_csv_bytes = 2_000_000
    max_csv_rows = 50_000
    max_groups = 2_000
    max_columns = 100
    max_group_name_length = 128

    def is_operation_retry_safe(self, operation: str | None) -> bool:
        return operation in {"analyze_csv", "generate_report"}

    def execute(
        self,
        request: AgentExecutionRequest,
    ) -> AgentExecutionResult:
        started = perf_counter()
        operation = request.runtime_operation
        if operation == "analyze_csv":
            output = self._analyze_csv(request)
        elif operation == "generate_report":
            output = self._generate_report(request)
        else:
            raise AgentExecutionError(
                "The local runtime does not support this operation."
            )

        return AgentExecutionResult(
            output=output,
            duration_ms=round((perf_counter() - started) * 1000),
        )

    def _analyze_csv(
        self,
        request: AgentExecutionRequest,
    ) -> dict:
        self._require_operation_authority(
            request,
            capability="data_analysis",
            permission="process_data",
        )
        csv_data = request.input_context.get("csv_data")
        if not isinstance(csv_data, str) or not csv_data.strip():
            raise AgentExecutionError(
                "CSV analysis requires inline csv_data in the input context."
            )
        if len(csv_data.encode("utf-8")) > self.max_csv_bytes:
            raise AgentExecutionError(
                "CSV input exceeds the local runtime size limit."
            )

        amount_column = request.runtime_parameters.get(
            "amount_column",
            "amount",
        )
        group_by_column = request.runtime_parameters.get("group_by_column")
        identify_highest_selling_product = request.runtime_parameters.get(
            "identify_highest_selling_product",
            False,
        )
        if (
            set(request.runtime_parameters)
            - {
                "amount_column",
                "group_by_column",
                "identify_highest_selling_product",
            }
        ):
            raise AgentExecutionError(
                "The local CSV operation received unsupported parameters."
            )
        if (
            not isinstance(amount_column, str)
            or (
                group_by_column is not None
                and not isinstance(group_by_column, str)
            )
        ):
            raise AgentExecutionError(
                "Local CSV column parameters must be strings."
            )
        if not isinstance(identify_highest_selling_product, bool):
            raise AgentExecutionError(
                "identify_highest_selling_product must be a boolean."
            )
        if (
            len(amount_column) > 128
            or (
                group_by_column is not None
                and len(group_by_column) > 128
            )
        ):
            raise AgentExecutionError(
                "CSV column names exceed the local runtime limit."
            )
        try:
            reader = csv.DictReader(io.StringIO(csv_data))
            if not reader.fieldnames or amount_column not in reader.fieldnames:
                raise AgentExecutionError(
                    f"CSV is missing the configured amount column "
                    f"'{amount_column}'."
                )
            if len(reader.fieldnames) > self.max_columns:
                raise AgentExecutionError(
                    "CSV input exceeds the local runtime column limit."
                )
            if group_by_column is None:
                group_by = next(
                    (
                        column
                        for column in ("month", "product")
                        if column in reader.fieldnames
                    ),
                    None,
                )
            elif group_by_column not in reader.fieldnames:
                raise AgentExecutionError(
                    f"CSV is missing the configured group-by column "
                    f"'{group_by_column}'."
                )
            else:
                group_by = group_by_column
            if identify_highest_selling_product and group_by != "product":
                raise AgentExecutionError(
                    "Highest-selling-product identification requires "
                    "group_by_column='product'."
                )

            count = 0
            total = Decimal(0)
            grouped_totals: dict[str, Decimal] = {}
            for row_number, row in enumerate(reader, start=2):
                if row_number - 1 > self.max_csv_rows:
                    raise AgentExecutionError(
                        "CSV input exceeds the local runtime row limit."
                    )
                raw_amount = row.get(amount_column)
                if raw_amount is None or len(raw_amount) > 64:
                    raise AgentExecutionError(
                        f"CSV row {row_number} has an invalid "
                        f"'{amount_column}' value."
                    )
                try:
                    amount = Decimal(raw_amount or "")
                except InvalidOperation as error:
                    raise AgentExecutionError(
                        f"CSV row {row_number} has an invalid "
                        f"'{amount_column}' value."
                    ) from error
                if not amount.is_finite():
                    raise AgentExecutionError(
                        f"CSV row {row_number} has a non-finite amount."
                    )
                if amount and (
                    amount.adjusted() > 15 or amount.adjusted() < -12
                ):
                    raise AgentExecutionError(
                        f"CSV row {row_number} amount is outside the "
                        "supported numeric range."
                    )

                count += 1
                total += amount
                if group_by:
                    group_value = (row.get(group_by) or "").strip()
                    if not group_value:
                        group_value = "(empty)"
                    if len(group_value) > self.max_group_name_length:
                        raise AgentExecutionError(
                            "CSV group labels exceed the local runtime limit."
                        )
                    if (
                        group_value not in grouped_totals
                        and len(grouped_totals) >= self.max_groups
                    ):
                        raise AgentExecutionError(
                            "CSV input exceeds the local runtime group limit."
                        )
                    grouped_totals[group_value] = (
                        grouped_totals.get(group_value, Decimal(0))
                        + amount
                    )

        except csv.Error as error:
            raise AgentExecutionError(
                "CSV input could not be parsed."
            ) from error

        if count == 0:
            raise AgentExecutionError(
                "CSV analysis requires at least one data row."
            )

        highest_selling_product = None
        if identify_highest_selling_product and grouped_totals:
            product, product_total = min(
                grouped_totals.items(),
                key=lambda item: (-item[1], item[0]),
            )
            highest_selling_product = {
                "product": product,
                "total": self._format_decimal(product_total),
            }

        return {
            "operation": "analyze_csv",
            "row_count": count,
            "columns": list(reader.fieldnames),
            "amount_column": amount_column,
            "group_by_column": group_by,
            "total": self._format_decimal(total),
            "average": self._format_decimal(total / count),
            "group_totals": {
                key: self._format_decimal(value)
                for key, value in sorted(grouped_totals.items())
            },
            "highest_selling_product": highest_selling_product,
        }

    def _generate_report(
        self,
        request: AgentExecutionRequest,
    ) -> dict:
        self._require_operation_authority(
            request,
            capability="report_generation",
            permission="generate_reports",
        )
        if request.runtime_parameters:
            raise AgentExecutionError(
                "The local report operation does not accept parameters."
            )
        dependency_outputs = request.input_context.get(
            "dependency_outputs"
        )
        if not isinstance(dependency_outputs, dict) or not dependency_outputs:
            raise AgentExecutionError(
                "Report generation requires completed dependency outputs."
            )

        analyses = [
            output
            for output in dependency_outputs.values()
            if isinstance(output, dict)
            and output.get("operation") == "analyze_csv"
        ]
        if not analyses:
            raise AgentExecutionError(
                "No completed CSV analysis output was provided."
            )

        analysis = analyses[0]
        group_totals = analysis.get("group_totals", {})
        if not isinstance(group_totals, dict):
            raise AgentExecutionError(
                "The CSV analysis output has invalid group totals."
            )
        sorted_groups = sorted(
            group_totals.items(),
            key=lambda item: Decimal(str(item[1])),
            reverse=True,
        )
        group_column = str(analysis.get("group_by_column") or "group")
        highest_selling_product = analysis.get("highest_selling_product")
        if highest_selling_product is not None:
            if (
                not isinstance(highest_selling_product, dict)
                or not isinstance(
                    highest_selling_product.get("product"),
                    str,
                )
                or not isinstance(
                    highest_selling_product.get("total"),
                    str,
                )
            ):
                raise AgentExecutionError(
                    "The CSV analysis output has invalid highest-product data."
                )
            highest_group = {
                "column": "product",
                "value": highest_selling_product["product"],
                "total": highest_selling_product["total"],
            }
        else:
            highest_group = (
                {
                    "column": group_column,
                    "value": sorted_groups[0][0],
                    "total": sorted_groups[0][1],
                }
                if sorted_groups
                else None
            )
        group_lines = (
            "\n".join(
                f"- {html.escape(name, quote=False)}: {amount}"
                for name, amount in sorted_groups
            )
            if sorted_groups
            else "- No group totals were calculated."
        )
        highest_group_line = ""
        if highest_group is not None:
            highest_label = (
                "Highest-selling product"
                if group_column.casefold() == "product"
                else f"Highest-value {group_column}"
            )
            highest_group_line = (
                f"\n\n- {highest_label}: "
                f"{html.escape(str(highest_group['value']), quote=False)} "
                f"({highest_group['total']})"
            )
        report = (
            f"# {html.escape(request.description.strip(), quote=False)}\n\n"
            "## Sales analysis\n\n"
            f"- Rows analyzed: {analysis['row_count']}\n"
            f"- Total "
            f"{html.escape(str(analysis['amount_column']), quote=False)}: "
            f"{analysis['total']}\n"
            f"- Average "
            f"{html.escape(str(analysis['amount_column']), quote=False)}: "
            f"{analysis['average']}\n\n"
            f"## Totals by "
            f"{html.escape(group_column, quote=False)}\n\n"
            f"{group_lines}\n"
            f"{highest_group_line}\n"
        )
        if len(report) > 100_000:
            raise AgentExecutionError(
                "Generated report exceeds the local runtime output limit."
            )
        return {
            "operation": "generate_report",
            "report": report,
            "source_operations": ["analyze_csv"],
            "analysis": analysis,
            "highest_value_group": highest_group,
        }

    @staticmethod
    def _require_operation_authority(
        request: AgentExecutionRequest,
        *,
        capability: str,
        permission: str,
    ) -> None:
        if capability not in AGENT_CAPABILITIES:
            raise AgentExecutionError(
                "The local runtime operation has an invalid capability."
            )
        if permission not in AGENT_PERMISSIONS:
            raise AgentExecutionError(
                "The local runtime operation has an invalid permission."
            )
        if capability not in request.required_capabilities:
            raise AgentExecutionError(
                f"The plan must require the '{capability}' capability "
                "for this operation."
            )
        if permission not in request.required_permissions:
            raise AgentExecutionError(
                f"The plan must require the '{permission}' permission "
                "for this operation."
            )
        if permission not in request.granted_permissions:
            raise AgentExecutionError(
                f"The assigned agent does not have the '{permission}' "
                "permission."
            )

    @staticmethod
    def _format_decimal(value: Decimal) -> str:
        return format(value.normalize(), "f")


class HttpAgentExecutor:
    """Dispatch execution requests to an operator-configured runtime."""

    def __init__(
        self,
        runtime_url: str | None = None,
        api_key: str | None = None,
        timeout_seconds: float | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        self.runtime_url = runtime_url or settings.agent_runtime_url
        self.api_key = api_key
        if self.api_key is None and settings.agent_runtime_api_key:
            self.api_key = (
                settings.agent_runtime_api_key.get_secret_value()
            )
        self.timeout_seconds = (
            timeout_seconds or settings.agent_runtime_timeout_seconds
        )
        self.transport = transport

    def is_operation_retry_safe(self, operation: str | None) -> bool:
        return bool(
            operation
            and operation in settings.agent_runtime_idempotent_operations
        )

    def execute(
        self,
        request: AgentExecutionRequest,
    ) -> AgentExecutionResult:
        if not self.runtime_url:
            raise AgentExecutionError(
                "No agent execution runtime is configured."
            )

        endpoint = urljoin(
            f"{self.runtime_url.rstrip('/')}/",
            "execute",
        )
        headers = {
            "Idempotency-Key": request.idempotency_key,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        started = perf_counter()
        try:
            with httpx.Client(
                timeout=self.timeout_seconds,
                follow_redirects=False,
                trust_env=False,
                transport=self.transport,
            ) as client:
                response = client.post(
                    endpoint,
                    json=request.model_dump(mode="json"),
                    headers=headers,
                )
        except httpx.TimeoutException as error:
            raise AgentExecutionError(
                "The agent runtime timed out.",
                retryable=True,
                outcome_unknown=True,
            ) from error
        except httpx.RequestError as error:
            raise AgentExecutionError(
                "The agent runtime could not be reached.",
                retryable=True,
                outcome_unknown=True,
            ) from error

        if response.status_code >= 500:
            raise AgentExecutionError(
                "The agent runtime returned a server error.",
                retryable=True,
                outcome_unknown=True,
            )
        if response.is_error:
            raise AgentExecutionError(
                f"The agent runtime rejected the request "
                f"(HTTP {response.status_code})."
            )

        try:
            runtime_result = AgentRuntimeResponse.model_validate(
                response.json()
            )
        except (ValueError, ValidationError) as error:
            raise AgentExecutionError(
                "The agent runtime returned an invalid response."
            ) from error

        if not runtime_result.success:
            error_code = runtime_result.error_code
            suffix = (
                f" ({error_code})"
                if error_code and error_code.isascii()
                and error_code.replace("_", "").replace("-", "").isalnum()
                else ""
            )
            raise AgentExecutionError(
                f"The agent runtime reported failure{suffix}."
            )

        return AgentExecutionResult(
            output=runtime_result.output,
            duration_ms=round((perf_counter() - started) * 1000),
        )


def build_agent_executor() -> AgentExecutor:
    if settings.agent_runtime_provider == "local":
        return LocalAgentExecutor()
    return HttpAgentExecutor()
