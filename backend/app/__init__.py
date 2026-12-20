import os
from pathlib import Path

from dotenv import load_dotenv

if os.getenv("DAIRYAI_CI_ISOLATED") != "1":
    load_dotenv(dotenv_path=Path(__file__).resolve().parents[1] / ".env", override=False)