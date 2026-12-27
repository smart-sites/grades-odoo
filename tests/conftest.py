"""Loads grades_reviews/lib on its own (as the package ``grades_lib``), so the tests run without Odoo:
importing ``grades_reviews`` itself would import ``odoo``."""

import importlib.util
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "grades_reviews" / "lib"

spec = importlib.util.spec_from_file_location("grades_lib", LIB / "__init__.py", submodule_search_locations=[str(LIB)])
package = importlib.util.module_from_spec(spec)
sys.modules["grades_lib"] = package
spec.loader.exec_module(package)
sys.path.insert(0, str(Path(__file__).resolve().parent))
