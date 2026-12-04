"""Persisted cutting orders issued from approved run releases."""

from uuid import uuid4

from psycopg.types.json import Jsonb

from src.errors import Problem


SUMMARY = ("id, run_id, dataset_id, state, capacity, plan, grouping_version, halt_reason, "
           "created_at, confirmed_at, halted_at, settled_at, resumed_at, resumed_under")


def insert(conn, run_id, dataset_id, capacity, plan, grouping_version, actor_id, key):
    created = conn.execute(
        f"""INSERT INTO cutting_orders(id,run_id,dataset_id,capacity,plan,grouping_version,created_by,request_key)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(created_by,request_key) DO NOTHING
        RETURNING {SUMMARY}""",
        (uuid4(), run_id, dataset_id, capacity, Jsonb(plan), grouping_version, actor_id, key),
    ).fetchone()
    if created is not None:
        return created, True
    return by_key(conn, actor_id, key), False


def by_key(conn, actor_id, key):
    return conn.execute(
        f"SELECT {SUMMARY} FROM cutting_orders WHERE created_by=%s AND request_key=%s",
        (actor_id, key),
    ).fetchone()


def require(conn, order_id, *, lock=False):
    statement = f"SELECT {SUMMARY} FROM cutting_orders WHERE id=%s"
    if lock:
        statement += " FOR UPDATE"
    record = conn.execute(statement, (order_id,)).fetchone()
    if record is None:
        raise Problem(404, "order_missing", "Cutting order was not found.")
    return record


def confirm_cut(conn, order_id):
    return conn.execute(
        f"""UPDATE cutting_orders SET state='cut', confirmed_at=now()
        WHERE id=%s AND state='issued' RETURNING {SUMMARY}""",
        (order_id,),
    ).fetchone()


def halt_issued(conn, run_id, reason):
    return conn.execute(
        f"""UPDATE cutting_orders SET state='halted', halted_at=now(), halt_reason=%s
        WHERE state='issued' AND COALESCE(resumed_under, run_id)=%s RETURNING {SUMMARY}""",
        (reason, run_id),
    ).fetchall()


def settle_cut(conn, run_id):
    return conn.execute(
        f"""UPDATE cutting_orders SET state='settled', settled_at=now()
        WHERE state='cut' AND COALESCE(resumed_under, run_id)=%s RETURNING {SUMMARY}""",
        (run_id,),
    ).fetchall()


def resume(conn, order_id, run_id):
    return conn.execute(
        f"""UPDATE cutting_orders SET state='issued', resumed_at=now(), resumed_under=%s
        WHERE id=%s AND state='halted' RETURNING {SUMMARY}""",
        (run_id, order_id),
    ).fetchone()


def list_orders(conn, state, limit, offset):
    entries = f"SELECT {SUMMARY} FROM cutting_orders"
    condition = " WHERE state=%s" if state is not None else ""
    args = () if state is None else (state.value,)
    return conn.execute(
        entries + condition + " ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s",
        (*args, limit, offset),
    ).fetchall()


def approved_revalidation(conn, dataset_id, halted_at, grouping_version):
    return conn.execute(
        """SELECT r.id, r.finished_at FROM runs r
        JOIN reviews rv ON rv.run_id=r.id AND rv.verdict='approve'
        WHERE r.dataset_id=%s AND r.state='succeeded' AND r.finished_at > %s
          AND (r.report->'diagnostics'->>'grouping_version')::int = %s
        ORDER BY r.finished_at DESC, r.id DESC LIMIT 1""",
        (dataset_id, halted_at, grouping_version),
    ).fetchone()
