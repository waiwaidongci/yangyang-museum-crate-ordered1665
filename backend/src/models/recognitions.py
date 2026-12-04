"""Recognition records that merge two crate numbers into one physical crate."""

SUMMARY = "id, dataset_id, first_id, second_id, note, created_at"


def lock_dataset(conn, dataset_id):
    """Serialize recognition writes and order issuance for one observation batch."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (str(dataset_id),))


def insert(conn, dataset_id, first, second, note, actor_id):
    created = conn.execute(
        f"INSERT INTO crate_recognitions(dataset_id,first_id,second_id,note,created_by) "
        f"VALUES (%s,%s,%s,%s,%s) ON CONFLICT(dataset_id,first_id,second_id) DO NOTHING RETURNING {SUMMARY}",
        (dataset_id, first, second, note, actor_id),
    ).fetchone()
    if created:
        return created, True
    return conn.execute(
        f"SELECT {SUMMARY} FROM crate_recognitions WHERE dataset_id=%s AND first_id=%s AND second_id=%s",
        (dataset_id, first, second),
    ).fetchone(), False


def pairs_for(conn, dataset_id):
    rows = conn.execute(
        "SELECT first_id, second_id FROM crate_recognitions WHERE dataset_id=%s ORDER BY id",
        (dataset_id,),
    ).fetchall()
    return [(row["first_id"], row["second_id"]) for row in rows]


def count_for(conn, dataset_id):
    return conn.execute(
        "SELECT count(*) AS total FROM crate_recognitions WHERE dataset_id=%s", (dataset_id,),
    ).fetchone()["total"]


def list_for(conn, dataset_id, limit, offset):
    return conn.execute(
        f"SELECT {SUMMARY} FROM crate_recognitions WHERE dataset_id=%s ORDER BY id LIMIT %s OFFSET %s",
        (dataset_id, limit, offset),
    ).fetchall()
