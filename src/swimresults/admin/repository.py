def club_data_counts(connection, namespace):
    club = connection.execute(
        "SELECT club_id,slug FROM main.clubs WHERE namespace_slug=?", (namespace,)
    ).fetchone()
    if club is None:
        return dict.fromkeys(
            ("swimmers", "results", "import_identities", "share_links", "coaches"), 0
        )
    club_id, slug = club
    return {
        "swimmers": connection.execute(
            "SELECT count(*) FROM main.club_athletes WHERE club_id=?", (club_id,)
        ).fetchone()[0],
        "results": connection.execute(
            """SELECT count(*) FROM (SELECT result_id FROM main.result_sources WHERE club_id=?
            UNION SELECT result_id FROM main.result_grants WHERE club_id=?)""",
            (club_id, club_id),
        ).fetchone()[0],
        "import_identities": connection.execute(
            "SELECT count(*) FROM main.club_import_identities WHERE club_id=?",
            (club_id,),
        ).fetchone()[0],
        "share_links": connection.execute(
            "SELECT count(*) FROM main.family_links WHERE club_id=?", (club_id,)
        ).fetchone()[0],
        "coaches": connection.execute(
            "SELECT count(*) FROM main.coach_accounts WHERE club_slug=?", (slug,)
        ).fetchone()[0],
    }
