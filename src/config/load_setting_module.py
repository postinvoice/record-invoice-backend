import os
from pathlib import Path
from dotenv import load_dotenv

# ENVIRONMENT = os.getenv("ENV", "DEVELOPMENT").lower()


# if ENVIRONMENT == "production":
#     DJANGO_SETTINGS_MODULE = "sshp.settings_prod"
# elif ENVIRONMENT == "staging":
#     DJANGO_SETTINGS_MODULE = "sshp.settings_staging"
# else:
#     DJANGO_SETTINGS_MODULE = "sshp.settings_local"

ROOT_DIR = Path(__file__).resolve().parent
print("ROOT DIR", ROOT_DIR)
load_dotenv(os.path.join(ROOT_DIR, ".env"), override=False)
# Also allow project root .env (next to manage.py / /app/.env).
load_dotenv(os.path.join(ROOT_DIR.parent, ".env"), override=False)


DJANGO_SETTINGS_MODULE = os.environ.get("DJANGO_SETTINGS_MODULE", "config.settings_prod")
