import pytest


@pytest.fixture(scope="session")
def qapp():
    """The one Qt application of this test run. It draws into memory, so no display is needed."""
    widgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("QT_QPA_PLATFORM", "offscreen")
        yield widgets.QApplication.instance() or widgets.QApplication([])
