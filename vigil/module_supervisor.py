"""Core lifecycle supervisor for approved modules.

The trusted caller supplies the input resolver and isolated engine adapter.
No public production adapter is registered yet. Adapters must return only
after the worker has been reaped (including on failure or cancellation).
"""
from itertools import islice
from dataclasses import dataclass
import time

from . import device_manager, module_store, module_plans, storage, module_run_inputs
from .module_inputs import ResolvedInput
from .core import Manifest
from .module_contract import InputScope, RegistryScope, Provenance

MAX_INPUTS = 256
MAX_RESULT_BYTES = 16 * 1024**2
MAX_RUN_SECONDS = 300
MAX_PLAN_SECONDS = 900
MAX_PLAN_RESULT_BYTES = 64 * 1024**2


@dataclass
class ExecutionBudget:
    deadline: float
    remaining: int

    def check(self):
        if time.monotonic() >= self.deadline:
            raise TimeoutError("workflow exceeded elapsed-time budget")

    def consume(self, size):
        self.check()
        if size > self.remaining:
            raise ValueError("workflow exceeded cumulative result budget")
        self.remaining -= size


def execute(state, case_id, operator, manifest, scope, parameters, provenance,
            *, catalogue, resolve, dispatch, plan_step=None, plan_budget=None, input_context=None, inventory_partial=False):
    """Run a bounded series of resolved inputs under a shared device lease.

    The resolver is a trusted Core context manager factory, not a worker
    callback. Only committed findings from successfully rechecked inputs
    survive a later failure. Never write findings inside the read context.
    """
    manifest = Manifest.model_validate(manifest)
    scope = InputScope.model_validate(scope)
    provenance = Provenance.model_validate(provenance)
    engine = catalogue.require_approved(manifest)
    if "evidence.read" not in manifest.capabilities:
        raise ValueError("input execution requires evidence.read capability")
    if len(set(scope.references)) != len(scope.references) or len(scope.references) > MAX_INPUTS:
        raise ValueError("invalid input scope")
    module_store.validate_run(manifest, scope, parameters, provenance)
    with device_manager.device_lease(shared=True):
        run = module_store.start_run(state, case_id, operator, manifest, scope,
                                     parameters, provenance, plan_step=plan_step, input_context=input_context)
        return _execute_started(state, case_id, operator, run, manifest, parameters, engine,
                                ((reference, None) for reference in scope.references),
                                lambda reference, context: resolve(reference), dispatch,
                                inventory_partial=inventory_partial, plan_budget=plan_budget)


def _execute_started(state, case_id, operator, run, manifest, parameters, engine,
                     entries, resolve, dispatch, *, inventory_partial=False,
                     plan_budget=None, require_verified=False, verify_end=None, deadline=None):
    status, diagnostic = ("partial", "inventory incomplete") if inventory_partial else ("completed", None)
    deadline = min(deadline, time.monotonic() + MAX_RUN_SECONDS) if deadline is not None else time.monotonic() + MAX_RUN_SECONDS
    remaining = MAX_RESULT_BYTES
    try:
        for reference, context in entries:
            if plan_budget is not None:
                plan_budget.check()
            if time.monotonic() >= deadline:
                raise TimeoutError("module run exceeded elapsed-time budget")
            verified_input = None
            with resolve(reference, context) as item:
                if item.reference != reference:
                    raise ValueError("resolved input differs from authorized reference")
                if require_verified and not isinstance(item, ResolvedInput):
                    raise ValueError("normalized execution requires a verified input")
                if require_verified and not isinstance(item, ResolvedInput):
                raise ValueError("normalized execution requires a verified input")
            if isinstance(item, ResolvedInput):
                    verified_input = {"reference": reference, "identity": item.identity, "size": item.size}
                findings = list(islice(dispatch(engine, item, parameters), module_store.BATCH_LIMIT + 1))
                if not 1 <= len(findings) <= module_store.BATCH_LIMIT:
                    raise ValueError("invalid worker result batch")
                from .module_contract import Finding
                findings = [Finding.model_validate(value) for value in findings]
                if any(value.target != reference for value in findings):
                    raise ValueError("worker result differs from resolved input")
                for value in findings:
                    value.validate_for(manifest.contract)
            # Revalidation on context exit must succeed before publishing.
            if time.monotonic() >= deadline:
                raise TimeoutError("module run exceeded elapsed-time budget")
            size = sum(len(value.model_dump_json().encode()) for value in findings)
            remaining -= size
            if remaining < 0:
                raise ValueError("module run exceeded cumulative result budget")
            if plan_budget is not None:
                plan_budget.consume(size)
            module_store.append_results(state, case_id, run, findings,
                                        verified_input=verified_input, operator=operator)
            if any(value.kind in ("error", "unavailable", "partial")
                   or value.coverage.total is None or value.coverage.examined != value.coverage.total
                   for value in findings):
                status = "partial"
        if verify_end is not None:
            verify_end()
    except KeyboardInterrupt:
        status, diagnostic = "cancelled", "interrupted by operator"
    except Exception as error:
        status, diagnostic = "failed", str(error)[:2000]
    module_store.finish_run(state, case_id, run, operator, status, diagnostic=diagnostic)
    return {"id": run, "state": status, "diagnostic": diagnostic}


def recover_standalone(state, case_id, run_id, operator, *, worker_stopped=False):
    """Explicit recovery of an abandoned standalone run, not liveness detection."""
    if worker_stopped is not True:
        raise ValueError("confirm that the run worker has stopped before recovery")
    with device_manager.device_lease(), storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        if connection.execute(
            "SELECT 1 FROM module_plan_steps WHERE case_id=? AND run_id=?", (case_id, run_id)
        ).fetchone():
            raise ValueError("recover the parent plan instead")
        changed = connection.execute(
            """UPDATE module_runs SET state='interrupted',ended_at=?
               WHERE case_id=? AND id=? AND state='running'""",
            (storage.utc_now(), case_id, run_id),
        )
        if changed.rowcount != 1:
            raise ValueError("no unfinished standalone module run")
        storage.audit(connection, operator, case_id, "module.run.recover", {
            "run_id": run_id, "state": "interrupted", "reason": "worker stopped before finalization",
        })
    return {"id": run_id, "state": "interrupted"}


def execute_plan(state, case_id, operator, definition, scope, *, catalogue,
                 manifests, provenances, resolve, dispatch):
    """Preflight every frozen step and retain the lease until plan finalization.

    Manifests, provenance and adapters are supplied by the trusted Core, not
    the worker or archive. Failure to finalize storage propagates; recovery
    must explicitly inspect an unfinished plan rather than invent a status.
    """
    definition = module_plans.PlanDefinition.model_validate(definition)
    module_plans.freeze(definition)
    scope = InputScope.model_validate(scope)
    if len(set(scope.references)) != len(scope.references):
        raise ValueError("invalid input scope")
    prepared = []
    for step in definition.steps:
        key = (step.module_id, step.module_version)
        if key not in manifests or key not in provenances:
            raise ValueError("workflow module or provenance unavailable")
        manifest = Manifest.model_validate(manifests[key])
        provenance = Provenance.model_validate(provenances[key])
        if (manifest.id, manifest.version) != key:
            raise ValueError("workflow manifest differs from frozen step")
        catalogue.require_approved(manifest)
        if "evidence.read" not in manifest.capabilities:
            raise ValueError("input execution requires evidence.read capability")
        module_store.validate_run(manifest, scope, step.parameters, provenance)
        prepared.append((manifest, dict(step.parameters), provenance))
    with device_manager.device_lease(shared=True):
        plan = module_plans.start_plan(state, case_id, operator, definition, scope)
        budget = ExecutionBudget(time.monotonic() + MAX_PLAN_SECONDS, MAX_PLAN_RESULT_BYTES)
        status, diagnostic, runs = "completed", None, []
        for position, (manifest, parameters, provenance) in enumerate(prepared, 1):
            try:
                budget.check()
            except TimeoutError as error:
                status, diagnostic = "failed", str(error)
                break
            result = execute(state, case_id, operator, manifest, scope, parameters, provenance,
                             catalogue=catalogue, resolve=resolve, dispatch=dispatch,
                             plan_step=(plan, position), plan_budget=budget)
            runs.append(result)
            if result["state"] not in ("completed", "partial"):
                status, diagnostic = result["state"], result["diagnostic"]
                break
            if result["state"] == "partial":
                status = "partial"
        module_plans.finish_plan(state, case_id, plan, operator, status, diagnostic=diagnostic)
        return {"id": plan, "state": status, "diagnostic": diagnostic, "runs": runs}


def execute_registry(state, case_id, operator, manifest, kind, parameters, provenance,
                     *, catalogue, entries, resolve, dispatch, inventory_partial=False,
                     deadline=None):
    """Standalone normalized execution. Trusted Core adapters only.

    Freeze entries before dispatch; no database transaction spans a worker.
    The resolver receives the frozen descriptive context and must independently
    verify its local binding. A historical registry is never used to launch.
    """
    manifest = Manifest.model_validate(manifest)
    engine = catalogue.require_approved(manifest)
    if "evidence.read" not in manifest.capabilities:
        raise ValueError("input execution requires evidence.read capability")
    deadline = min(deadline, time.monotonic()+MAX_RUN_SECONDS) if deadline is not None else time.monotonic()+MAX_RUN_SECONDS
    with device_manager.device_lease(shared=True):
        run = module_store.start_registry_run(state, case_id, operator, manifest, kind,
                                             parameters, provenance, entries)

        def verify_registry():
            with storage.database(state) as connection:
                row = connection.execute(
                    "SELECT scope FROM module_runs WHERE case_id=? AND id=? AND state='running'",
                    (case_id, run)).fetchone()
                if row is None:
                    raise ValueError("normalized run is not writable")
                scope = RegistryScope.model_validate_json(row[0])
                actual = module_run_inputs.descriptor(connection, case_id, run)
                if actual != {"count": scope.count, "sha256": scope.sha256}:
                    raise ValueError("normalized registry differs from frozen scope")
                return scope.count

        def frozen_entries():
            count = verify_registry()
            after = 0
            while after < count:
                if time.monotonic() >= deadline:
                    raise TimeoutError("module run exceeded elapsed-time budget")
                with storage.database(state) as connection:
                    page = module_run_inputs.page(connection, case_id, run, after=after)
                if not page:
                    raise ValueError("normalized registry ended early")
                for entry in page:
                    if entry["position"] != after + 1 or after >= count:
                        raise ValueError("normalized registry order changed")
                    after += 1
                    yield entry["reference"], entry["context"]

        return _execute_started(state, case_id, operator, run, manifest, parameters, engine,
                                frozen_entries(), resolve, dispatch, inventory_partial=inventory_partial,
                                require_verified=True, verify_end=verify_registry, deadline=deadline)
