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
load_dotenv(os.path.join(ROOT_DIR, ".env"), override=True)

DJANGO_SETTINGS_MODULE = os.environ["DJANGO_SETTINGS_MODULE"]
