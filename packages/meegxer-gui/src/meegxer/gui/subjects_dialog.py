"""*Choose subjects…*: the subjects of a BIDS input's dataset that Run offline
runs (as ``meegxer run --subjects``). A run option: the pipeline still names
every subject, so it is not saved in it."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class SubjectsDialog(QDialog):
    def __init__(
        self,
        subjects: Sequence[str],
        chosen: Sequence[str] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Choose subjects")
        lay = QVBoxLayout(self)
        note = QLabel("Run offline runs the subjects ticked, each into the "
                      "dataset's derivatives (all or none: every "
                      "subject).")  # fmt: skip
        note.setWordWrap(True)
        lay.addWidget(note)
        self.list = QListWidget()
        for subject in subjects:
            item = QListWidgetItem(subject)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            ticked = subject in chosen
            item.setCheckState(
                Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked
            )
            self.list.addItem(item)
        lay.addWidget(self.list)
        row = QHBoxLayout()
        for text, state in (("All", Qt.CheckState.Checked),
                            ("None", Qt.CheckState.Unchecked)):  # fmt: skip
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, s=state: self._tick_all(s))
            row.addWidget(button)
        row.addStretch(1)
        lay.addLayout(row)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.resize(320, 420)

    def _tick_all(self, state: Qt.CheckState) -> None:
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def chosen(self) -> list[str]:
        """The subjects ticked, in the dataset's order."""
        return [
            self.list.item(i).text() for i in range(self.list.count())
            if self.list.item(i).checkState() == Qt.CheckState.Checked
        ]  # fmt: skip
