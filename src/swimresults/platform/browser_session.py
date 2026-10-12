from flask import request
from flask.sessions import SecureCookieSessionInterface


class BrowserSessionInterface(SecureCookieSessionInterface):
    def should_set_cookie(self, app, session):
        return request.endpoint != "static" and super().should_set_cookie(app, session)
