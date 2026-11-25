"""Start the web application:  python run_app.py   ->  http://127.0.0.1:5000
For production use a WSGI server instead (see README_DEPLOY.md): gunicorn 'app:create_app()'."""
import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("LPS_HOST", "127.0.0.1"), port=int(os.environ.get("LPS_PORT", "5000")),
            debug=os.environ.get("LPS_DEBUG", "0") == "1")
