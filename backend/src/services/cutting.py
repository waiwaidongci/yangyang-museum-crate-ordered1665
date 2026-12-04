"""Cutting orders: issuance, cut confirmation, halts from late crate recognition, read-back."""

from src.database import pool
from src.domain import grouping, handoff
from src.enums import OrderState, RunState, Verdict
from src.errors import Problem
from src.models import audit, cutting, datasets, recognitions, runs


def present(order):
    return {
        "id": order["id"], "run_id": order["run_id"], "dataset_id": order["dataset_id"],
        "state": order["state"], "capacity": order["capacity"],
        "grouping_version": order["grouping_version"],
        "item_count": len(order["plan"]["items"]),
        "halt_reason": order["halt_reason"],
        "created_at": order["created_at"], "confirmed_at": order["confirmed_at"],
        "halted_at": order["halted_at"], "settled_at": order["settled_at"],
        "resumed_at": order["resumed_at"],
    }


def register_recognition(dataset_id, data, actor_id):
    first, second = sorted((data.first_id, data.second_id))
    if first == second:
        raise Problem(422, "recognition_self_pair", "A recognition record needs two different crate numbers.")
    with pool.connection() as conn:
        dataset = datasets.retrieve(conn, dataset_id)
        if dataset is None:
            raise Problem(404, "dataset_missing", "Observation batch was not found.")
        known = {row["id"] for row in dataset["rows"]}
        if first not in known or second not in known:
            raise Problem(422, "recognition_unknown_crate", "Both crate numbers must exist in the observation batch.")
        recognitions.lock_dataset(conn, dataset_id)
        record, created = recognitions.insert(conn, dataset_id, first, second, data.note, actor_id)
        if not created:
            return {"recognition": record, "created": False,
                    "cross_group_run_ids": [], "halted_order_ids": [], "settled_order_ids": []}
        audit.record(conn, actor_id, "crate.recognized", dataset_id, {"first_id": first, "second_id": second})
        component = grouping.component_of(recognitions.pairs_for(conn, dataset_id), first)
        cross_runs, halted, settled = [], [], []
        for run in runs.succeeded_for_dataset(conn, dataset_id):
            split = (run["report"] or {}).get("split")
            if not split:
                continue
            fit_ids = set(split["fit_ids"])
            if not (component & fit_ids and component & set(split["holdout_ids"])):
                continue
            cross_runs.append(run["id"])
            reason = f"Crate recognition {record['id']} merged a physical crate across the acceptance split."
            for order in cutting.halt_issued(conn, run["id"], reason):
                halted.append(order["id"])
                audit.record(conn, actor_id, "cutting_order.halted", order["id"],
                             {"run_id": str(run["id"]), "recognition_id": record["id"]})
            for order in cutting.settle_cut(conn, run["id"]):
                settled.append(order["id"])
                audit.record(conn, actor_id, "cutting_order.settled", order["id"],
                             {"run_id": str(run["id"]), "recognition_id": record["id"],
                              "sets_by_liner_thickness": order["plan"]["sets_by_liner_thickness"]})
        return {"recognition": record, "created": True, "cross_group_run_ids": cross_runs,
                "halted_order_ids": halted, "settled_order_ids": settled}


def list_recognitions(dataset_id, limit, offset):
    with pool.connection() as conn:
        if datasets.retrieve(conn, dataset_id) is None:
            raise Problem(404, "dataset_missing", "Observation batch was not found.")
        return recognitions.list_for(conn, dataset_id, limit, offset)


def issue(run_id, data, actor_id, key):
    with pool.connection() as conn:
        run = runs.require_run(conn, run_id, lock=True)
        review = runs.fetch_review(conn, run_id)
        if run["state"] != RunState.SUCCEEDED:
            raise Problem(409, "run_not_complete", "A cutting order requires a successful run.")
        if review is None or review["verdict"] != Verdict.APPROVE:
            raise Problem(409, "release_not_approved", "A cutting order requires reviewer approval.")
        if key is not None:
            existing = cutting.by_key(conn, actor_id, key)
            if existing is not None:
                if existing["run_id"] != run_id or existing["capacity"] != data.capacity:
                    raise Problem(409, "request_key_conflict", "Use a different idempotency key for this cutting order.")
                return present(existing)
        recognitions.lock_dataset(conn, run["dataset_id"])
        pairs = recognitions.pairs_for(conn, run["dataset_id"])
        split = (run["report"] or {}).get("split")
        if split is None:
            raise Problem(409, "acceptance_split_missing",
                          "This run predates physical-crate splits. Submit a new run before issuing cutting orders.")
        if grouping.cross_group(split, pairs):
            raise Problem(409, "acceptance_invalidated",
                          "Late crate recognition merged a physical crate across this run's acceptance split. "
                          "Revalidate on the latest crate grouping.")
        plan = handoff.plan(run["report"]["artifact"]["records"], data.capacity)
        order, created = cutting.insert(conn, run_id, run["dataset_id"], data.capacity, plan, len(pairs), actor_id, key)
        if not created:
            if order["run_id"] != run_id or order["capacity"] != data.capacity:
                raise Problem(409, "request_key_conflict", "Use a different idempotency key for this cutting order.")
            return present(order)
        audit.record(conn, actor_id, "cutting_order.issued", order["id"],
                     {"run_id": str(run_id), "capacity": data.capacity, "items": len(plan["items"])})
        return present(order)


def confirm_cut(order_id, actor_id):
    with pool.connection() as conn:
        order = cutting.require(conn, order_id, lock=True)
        if order["state"] == OrderState.CUT:
            return present(order)
        if order["state"] != OrderState.ISSUED:
            raise Problem(409, "order_not_cuttable",
                          f"Cutting order is {order['state']} and cannot be confirmed for cutting.")
        updated = cutting.confirm_cut(conn, order_id)
        audit.record(conn, actor_id, "cutting_order.cut", order_id,
                     {"sets_by_liner_thickness": order["plan"]["sets_by_liner_thickness"]})
        return present(updated)


def resume(order_id, actor_id):
    with pool.connection() as conn:
        order = cutting.require(conn, order_id, lock=True)
        if order["state"] != OrderState.HALTED:
            raise Problem(409, "order_not_halted", "Only a halted cutting order can be resumed.")
        version = recognitions.count_for(conn, order["dataset_id"])
        run = cutting.approved_revalidation(conn, order["dataset_id"], order["halted_at"], version)
        if run is None:
            raise Problem(409, "revalidation_required",
                          "Resume requires a run re-validated on the latest crate grouping and approved after the halt.")
        updated = cutting.resume(conn, order_id, run["id"])
        audit.record(conn, actor_id, "cutting_order.resumed", order_id,
                     {"revalidation_run_id": str(run["id"])})
        return present(updated)


def readback(order_id):
    with pool.connection() as conn:
        order = cutting.require(conn, order_id)
        run = runs.require_run(conn, order["run_id"])
        review = runs.fetch_review(conn, order["run_id"])
        version = recognitions.count_for(conn, order["dataset_id"])
    report = run["report"] or {}
    rule = report.get("handoff") or {}
    diagnostics = report.get("diagnostics") or {}
    split = report.get("split") or {}
    basis = {
        "run_id": order["run_id"],
        "dataset_id": order["dataset_id"],
        "dataset_sha256": report.get("dataset_sha256"),
        "metric": rule.get("metric"),
        "operator": rule.get("operator"),
        "threshold": rule.get("threshold"),
        "observed": rule.get("observed"),
        "eligible": rule.get("eligible"),
        "review": review,
        "grouping_version_at_run": diagnostics.get("grouping_version"),
        "grouping_version_current": version,
        "grouping_current": diagnostics.get("grouping_version") == version,
        "acceptance_split_counts": {"fit": len(split.get("fit_ids", ())), "holdout": len(split.get("holdout_ids", ()))},
        "resumed_under_run_id": order["resumed_under"],
    }
    return {**present(order), "can_cut": order["state"] == OrderState.ISSUED,
            "acceptance_basis": basis, "plan": order["plan"]}


def list_orders(state, limit, offset):
    with pool.connection() as conn:
        return [present(order) for order in cutting.list_orders(conn, state, limit, offset)]
