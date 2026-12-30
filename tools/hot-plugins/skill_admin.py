"""Operator-only management of text-only skills."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skill_store
from registry_admin import main


if __name__ == "__main__":
    sys.exit(main(skill_store))
