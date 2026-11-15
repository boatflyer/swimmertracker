from datetime import UTC, datetime, timedelta

from flask import request
from flask.sessions import SecureCookieSessionInterface
from itsdangerous import BadSignature, SignatureExpired


class BrowserSessionInterface(SecureCookieSessionInterface):
    def open_session(self, app, request):
        serializer = self.get_signing_serializer(app)
        value = request.cookies.get(self.get_cookie_name(app))
        if serializer is None:
            return None
        if not value:
            return self.session_class()
        try:
            try:
                data = serializer.loads(value, max_age=int(app.permanent_session_lifetime.total_seconds()))
            except SignatureExpired:
                data = serializer.loads(value)
                # Parent authorization expires through the live link, not cookie age.
                if data.get("auth_role") != "parent":
                    return self.session_class()
            return self.session_class(data)
        except BadSignature:
            return self.session_class()

    def get_expiration_time(self, app, session):
        if session.permanent and session.get("auth_role") == "parent":
            expires_at = session.get("parent_link_expires_at")
            if expires_at:
                return datetime.fromisoformat(expires_at)
            return datetime.now(UTC) + timedelta(days=400)
        return super().get_expiration_time(app, session)

    def should_set_cookie(self, app, session):
        return request.endpoint not in {"static", "demo"} and super().should_set_cookie(app, session)
