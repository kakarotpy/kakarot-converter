import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get('KAKAROT_DATA_DIR', BASE_DIR / 'var'))
UPLOAD_DIR = DATA_DIR / 'uploads'
RESULT_DIR = DATA_DIR / 'results'
DB_PATH = Path(os.environ.get('KAKAROT_DB_PATH', DATA_DIR / 'jobs.sqlite3'))
MAX_UPLOAD_BYTES = int(os.environ.get('KAKAROT_MAX_UPLOAD_BYTES', 250 * 1024 * 1024))
MAX_BATCH_FILES = int(os.environ.get('KAKAROT_MAX_BATCH_FILES', 20))
RETENTION_SECONDS = int(os.environ.get('KAKAROT_RETENTION_SECONDS', 3600))
JOB_TIMEOUT_SECONDS = int(os.environ.get('KAKAROT_JOB_TIMEOUT_SECONDS', 900))
SECRET_KEY = os.environ.get('KAKAROT_SECRET_KEY', 'development-only-change-me')
TRUSTED_PROXY_HOPS = int(os.environ.get('KAKAROT_TRUSTED_PROXY_HOPS', '0'))
if not 0 <= TRUSTED_PROXY_HOPS <= 5:
    raise ValueError('KAKAROT_TRUSTED_PROXY_HOPS must be between 0 and 5')
for folder in (DATA_DIR, UPLOAD_DIR, RESULT_DIR):
    folder.mkdir(parents=True, exist_ok=True)
