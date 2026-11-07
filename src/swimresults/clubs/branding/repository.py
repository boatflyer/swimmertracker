

def fetch_branding(connection):
    row = connection.execute("SELECT * FROM branding_settings WHERE settings_id = 'brand'").fetchone()
    return dict(row) if row else None


def save_branding(connection, *, display_name, short_name, theme_key, logo_data, revision):
    connection.execute(
        "UPDATE clubs SET display_name = ? WHERE club_id = (SELECT club_id FROM temp.current_club)",
        (display_name,),
    )
    if fetch_branding(connection):
        connection.execute(
            "UPDATE branding_settings SET short_name = ?, theme_key = ?, logo_data = ?, revision = ? WHERE settings_id = 'brand'",
            (short_name, theme_key, logo_data, revision),
        )
    else:
        connection.execute(
            "INSERT INTO branding_settings (settings_id, short_name, theme_key, logo_data, revision) VALUES ('brand', ?, ?, ?, ?)",
            (short_name, theme_key, logo_data, revision),
        )
