import pytest
from pipeline import check_forbidden


def test_no_forbidden_term_in_repo():
    """Verifies that the forbidden term does not appear anywhere in the codebase."""
    with pytest.raises(SystemExit) as exc_info:
        check_forbidden.main()
    assert exc_info.value.code == 0, "Forbidden term detected in repository"
