#!/usr/bin/env python
import os
import sys
from pathlib import Path

# engine/ vive en la raíz del repo, un nivel arriba de backend/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "replantea.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError("No se pudo importar Django.") from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
