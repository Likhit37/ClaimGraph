import os


def test_tests_never_see_gemini_settings():
    """tests/conftest.py removes them, so no test can reach the real service."""
    assert not [name for name in os.environ if name.startswith("GEMINI_")]
