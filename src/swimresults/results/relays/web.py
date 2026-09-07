from __future__ import annotations


from flask import Flask, render_template


def register_relays_routes(app: Flask) -> None:
    @app.get("/relays")
    def relays() -> str:
        return render_template("relays.html")
