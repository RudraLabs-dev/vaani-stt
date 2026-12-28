import pytest


@pytest.fixture(scope="session")
def qapp():
    """The one Qt application of this test run. It draws into memory, so no display is needed."""
    try:
        from PySide6 import QtWidgets
    except ImportError as error:  # it is not installed, or lacks a system library
        pytest.skip(str(error))
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("QT_QPA_PLATFORM", "offscreen")
        yield QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
