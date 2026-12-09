"""Case-owned execution plans with frozen workflow revisions."""

import json
from typing import Annotated
from uuid import uuid4

from pydantic import Field

from . import storage
from .core import Manifest
from .module_contract import ContractModel, InputScope, Key, Scalar, validate_fields
from .module_store import TERMINAL


class PlanStep(ContractModel):
    module_id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]*\.[a-z][a-z0-9_-]*$", max_length=128)]
    module_version: Annotated[str, Field(pattern=r"^\d+\.\d+\.\d+$", max_length=40)]
    parameters: dict[Key, Scalar] = Field(max_length=64)


class PlanDefinition(ContractModel):
    workflow_id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    revision: Annotated[int, Field(ge=1, le=2**63 - 1)]
    steps: list[PlanStep] = Field(min_length=1, max_length=32)


def freeze(definition):
    encoded = PlanDefinition.model_validate(definition).model_dump_json()
    if len(encoded.encode()) > 65_536:
        raise ValueError("plan definition exceeds 64 KiB")
    return encoded


def start_plan(state, case_id, operator, definition, scope):
    encoded = freeze(definition)
    scope = InputScope.model_validate(scope)
    identifier = uuid4().hex
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        connection.execute("INSERT INTO module_plans VALUES (?, ?, ?, ?, ?, NULL, 'running')",
                           (case_id, identifier, encoded, scope.model_dump_json(), storage.utc_now()))
        storage.audit(connection, operator, case_id, "module.plan.start", {"plan_id": identifier})
    return identifier


def check_step(definition, scope, position, run):
    if type(position) is not int or not 1 <= position <= len(definition.steps):
        raise ValueError("step is outside the frozen plan")
    expected = definition.steps[position - 1]
    contract = Manifest.model_validate_json(run["manifest"]).contract
    validate_fields(contract.parameters, expected.parameters)
    if (expected.module_id != run["module_id"] or expected.module_version != run["module_version"]
            or expected.parameters != json.loads(run["parameters"])
            or scope != InputScope.model_validate_json(run["scope"])):
        raise ValueError("module run differs from the frozen step")


def link_step(connection, case_id, plan_id, position, run_id):
    plan = connection.execute(
        "SELECT * FROM module_plans WHERE case_id = ? AND id = ? AND state = 'running'", (case_id, plan_id),
    ).fetchone()
    run = connection.execute("SELECT * FROM module_runs WHERE case_id = ? AND id = ?",
                             (case_id, run_id)).fetchone()
    if plan is None or run is None:
        raise ValueError("plan or module run is unavailable")
    previous = connection.execute(
        """SELECT s.position, r.state FROM module_plan_steps s JOIN module_runs r
           ON r.case_id = s.case_id AND r.id = s.run_id
           WHERE s.case_id = ? AND s.plan_id = ? ORDER BY s.position DESC LIMIT 1""", (case_id, plan_id),
    ).fetchone()
    if position != (previous["position"] + 1 if previous else 1) or (
        previous and previous["state"] not in ("completed", "partial")
    ):
        raise ValueError("module plan step is out of order")
    check_step(PlanDefinition.model_validate_json(plan["definition"]),
               InputScope.model_validate_json(plan["scope"]), position, run)
    connection.execute("INSERT INTO module_plan_steps VALUES (?, ?, ?, ?)",
                       (case_id, plan_id, position, run_id))


def check_final(definition, status, states):
    if status not in TERMINAL or "running" in states:
        raise ValueError("plan cannot be finalized in this state")
    if status == "completed" and states != ["completed"] * len(definition.steps):
        raise ValueError("completed plan requires every step to have completed")


def finish_plan(state, case_id, plan_id, operator, status, *, diagnostic=None):
    if diagnostic is not None and (not isinstance(diagnostic, str) or len(diagnostic) > 2000):
        raise ValueError("invalid plan diagnostic")
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        row = connection.execute(
            "SELECT definition FROM module_plans WHERE case_id = ? AND id = ? AND state = 'running'",
            (case_id, plan_id),
        ).fetchone()
        if row is None:
            raise ValueError("plan is not writable")
        states = [item[0] for item in connection.execute(
            """SELECT r.state FROM module_plan_steps s JOIN module_runs r
               ON r.case_id = s.case_id AND r.id = s.run_id
               WHERE s.case_id = ? AND s.plan_id = ? ORDER BY s.position""", (case_id, plan_id),
        )]
        check_final(PlanDefinition.model_validate_json(row["definition"]), status, states)
        connection.execute("UPDATE module_plans SET state = ?, ended_at = ? WHERE case_id = ? AND id = ?",
                           (status, storage.utc_now(), case_id, plan_id))
        detail = {"plan_id": plan_id, "state": status}
        if diagnostic is not None:
            detail["diagnostic"] = diagnostic
        storage.audit(connection, operator, case_id, "module.plan.finish", detail)


def recover_plan(state, case_id, plan_id, operator, *, worker_stopped=False):
    """Explicit recovery, not a liveness detector or a restart.

    Only use after the supervisor or operator has established that the worker
    has stopped. Future production executors must hold the same device lease
    throughout execution, including finalization.
    """
    from . import device_manager

    if worker_stopped is not True:
        raise ValueError("confirm that the plan worker has stopped before recovery")
    with device_manager.device_lease(), storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        plan = connection.execute(
            "SELECT state FROM module_plans WHERE case_id = ? AND id = ?", (case_id, plan_id)
        ).fetchone()
        if plan is None or plan["state"] != "running":
            raise ValueError("no unfinished module plan with that identifier")
        running = [row[0] for row in connection.execute(
            """SELECT r.id FROM module_plan_steps s JOIN module_runs r
               ON r.case_id = s.case_id AND r.id = s.run_id
               WHERE s.case_id = ? AND s.plan_id = ? AND r.state = 'running'
               ORDER BY s.position""", (case_id, plan_id),
        )]
        ended = storage.utc_now()
        for run_id in running:
            connection.execute(
                """UPDATE module_runs SET state = 'interrupted', ended_at = ?
                   WHERE case_id = ? AND id = ? AND state = 'running'""",
                (ended, case_id, run_id),
            )
            storage.audit(connection, operator, case_id, "module.run.recover", {
                "run_id": run_id, "plan_id": plan_id, "state": "interrupted",
                "reason": "worker stopped before finalization",
            })
        connection.execute(
            """UPDATE module_plans SET state = 'interrupted', ended_at = ?
               WHERE case_id = ? AND id = ? AND state = 'running'""",
            (ended, case_id, plan_id),
        )
        storage.audit(connection, operator, case_id, "module.plan.recover", {
            "plan_id": plan_id, "state": "interrupted", "interrupted_runs": running,
            "reason": "worker stopped before finalization",
        })
    return {"id": plan_id, "state": "interrupted", "interrupted_runs": running}
