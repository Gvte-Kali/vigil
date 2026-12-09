"""Core lifecycle supervisor for approved modules.

The trusted caller supplies the input resolver and isolated engine adapter.
No public production adapter is registered yet. Adapters must return only
after the worker has been reaped (including on failure or cancellation).
"""
from itertools import islice
import time

from . import device_manager, module_store, module_plans, storage
from .core import Manifest
from .module_contract import InputScope, Provenance

MAX_INPUTS = 256
MAX_RESULT_BYTES = 16 * 1024**2
MAX_RUN_SECONDS = 300


def execute(state, case_id, operator, manifest, scope, parameters, provenance,
            *, catalogue, resolve, dispatch, plan_step=None):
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
                                     parameters, provenance, plan_step=plan_step)
        status, diagnostic = "completed", None
        deadline = time.monotonic() + MAX_RUN_SECONDS
        remaining = MAX_RESULT_BYTES
        try:
            for reference in scope.references:
                if time.monotonic() >= deadline:
                    raise TimeoutError("module run exceeded elapsed-time budget")
                with resolve(reference) as item:
                    if item.reference != reference:
                        raise ValueError("resolved input differs from authorized reference")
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
                remaining -= sum(len(value.model_dump_json().encode()) for value in findings)
                if remaining < 0:
                    raise ValueError("module run exceeded cumulative result budget")
                module_store.append_results(state, case_id, run, findings)
                if any(value.kind in ("error", "unavailable", "partial")
                       or value.coverage.total is None or value.coverage.examined != value.coverage.total
                       for value in findings):
                    status = "partial"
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
