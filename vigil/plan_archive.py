"""Archive representation of frozen module plans and their completed links."""

import json
import re
from datetime import datetime

from .module_contract import InputScope
from .module_plans import PlanDefinition, check_final, check_step, freeze


def export_plans(connection, case_id, *, limit):
    plans = []
    remaining = limit
    for row in connection.execute(
        """SELECT id, definition, scope, started_at, ended_at, state
           FROM module_plans WHERE case_id = ? ORDER BY id""", (case_id,),
    ):
        if row["state"] == "running":
            raise ValueError("case has an unfinished module plan")
        plan = dict(row)
        plan["runs"] = [step["run_id"] for step in connection.execute(
            """SELECT run_id FROM module_plan_steps
               WHERE case_id = ? AND plan_id = ? ORDER BY position""", (case_id, row["id"]),
        )]
        remaining -= len(json.dumps(plan, ensure_ascii=True)) + 1
        if remaining < 0:
            raise ValueError("module plans exceed archive manifest size limit")
        plans.append(plan)
    return plans


def restore_plans(plans, module_graph, connection=None, case_id=None):
    if not isinstance(plans, list) or not plans:
        raise ValueError("invalid module plan archive graph")
    modules = {run["id"]: run for run in module_graph}
    identifiers, linked = set(), set()
    for plan in plans:
        try:
            identifier = plan["id"]
            definition = PlanDefinition.model_validate_json(plan["definition"])
            scope = InputScope.model_validate_json(plan["scope"])
            encoded = freeze(definition)
            started, ended = (datetime.fromisoformat(plan[key]) for key in ("started_at", "ended_at"))
            if (not re.fullmatch(r"[a-f0-9]{32}", identifier) or identifier in identifiers
                    or started.tzinfo is None or ended.tzinfo is None or ended < started
                    or not isinstance(plan["runs"], list) or len(plan["runs"]) > len(definition.steps)):
                raise ValueError("invalid archived module plan")
            identifiers.add(identifier)
            states = []
            for position, identifier_run in enumerate(plan["runs"], 1):
                if identifier_run in linked or (states and states[-1] not in ("completed", "partial")):
                    raise ValueError("invalid archived module plan link")
                linked.add(identifier_run)
                run = modules[identifier_run]
                check_step(definition, scope, position, run)
                states.append(run["state"])
            check_final(definition, plan["state"], states)
            if connection is not None:
                connection.execute("INSERT INTO module_plans VALUES (?, ?, ?, ?, ?, ?, ?)", (
                    case_id, identifier, encoded, scope.model_dump_json(), plan["started_at"],
                    plan["ended_at"], plan["state"],
                ))
                connection.executemany("INSERT INTO module_plan_steps VALUES (?, ?, ?, ?)", (
                    (case_id, identifier, position, run_id)
                    for position, run_id in enumerate(plan["runs"], 1)
                ))
        except (KeyError, TypeError, RecursionError, OverflowError) as error:
            raise ValueError("invalid archived module plan graph") from error
