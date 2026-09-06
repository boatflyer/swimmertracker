"""Feature tests drain the real worker between upload/review/application steps."""
from pathlib import Path
from flask.testing import FlaskClient
from app.factory import create_app as application_factory
from imports.worker import process_next


class WorkerClient(FlaskClient):
    def open(self, *args, **kwargs):
        path = str(args[0]) if args else str(kwargs.get('path',''))
        follows = kwargs.get('follow_redirects',False)
        is_import = '/upload/' in path or '/api/imports' in path
        if not is_import or getattr(self,'draining',False):
            return super().open(*args,**kwargs)
        kwargs['follow_redirects'] = False
        response = super().open(*args,**kwargs)
        self.draining = True
        try:
            while process_next(self.application.config['TEST_WORKER_DB']):
                pass
            if response.status_code in (302,303) and '/upload/jobs' in response.location:
                response = super().open(response.location, follow_redirects=follows)
            elif follows and response.status_code in (302,303):
                response = super().open(response.location,follow_redirects=True)
            return response
        finally:
            self.draining = False


def create_app(db_path, *args, **kwargs):
    app = application_factory(db_path,*args,**kwargs)
    app.test_client_class = WorkerClient
    app.config['TEST_WORKER_DB'] = Path(db_path)
    return app
