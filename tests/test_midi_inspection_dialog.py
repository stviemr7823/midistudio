import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

import mido

from PySide6.QtCore import (
    QEventLoop,
    QTimer,
)

from PySide6.QtWidgets import QApplication

from midi_studio.ui.analysis_context import (
    AnalysisContextDialog,
    PreparedAnalysis,
    ReviewError,
    load_midi_inspection,
)


MODULE = "midi_studio.ui.analysis_context"


def create_midi(path, program):

    midi = mido.MidiFile(
        type=0,
        ticks_per_beat=480,
    )

    track = midi.add_track()

    track.extend([
        mido.Message(
            "program_change",
            program=program,
        ),
        mido.Message(
            "control_change",
            control=7,
            value=100,
        ),
        mido.Message(
            "note_on",
            note=60,
            velocity=80,
        ),
        mido.Message(
            "note_off",
            note=60,
            time=480,
        ),
    ])

    midi.save(str(path))


def prepared_fixture():

    source = {"midi_sha256": "a" * 64}

    return PreparedAnalysis(
        (
            "Detailed musical evidence",
            False,
            "Musical summary",
            "{}",
            "",
        ),
        {
            "source": source,
            "musical_preparation": {
                "briefing": {
                    "format": "musical-briefing-v2",
                    "source": source,
                },
                "summary": "Musical summary",
                "evidence": {
                    "motivic": {},
                    "harmonic": {},
                    "observations": {},
                },
            },
        },
    )


class InspectionDialogTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.app = (
            QApplication.instance()
            or QApplication([])
        )

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()

        self.addCleanup(self.temp.cleanup)

        root = Path(self.temp.name)

        self.original = root / "original.mid"
        self.working = root / "working.mid"
        self.database = root / "evidence.sqlite3"

        create_midi(self.original, 40)
        create_midi(self.working, 73)

        provider = patch(
            f"{MODULE}.generate_review",
            side_effect=ReviewError(
                "Offline test."
            ),
        )

        self.provider = provider.start()

        self.addCleanup(provider.stop)

        self.dialog = None

        self.addCleanup(self.close_dialog)

    def wait_until(self, predicate):

        loop = QEventLoop()

        poll = QTimer()

        def check():

            if predicate():
                loop.quit()

        poll.timeout.connect(check)

        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)

        poll.start(10)
        timeout.start(10000)

        if not predicate():
            loop.exec()

        poll.stop()
        timeout.stop()

        self.app.processEvents()

        self.assertTrue(
            predicate(),
            "Worker did not complete",
        )

    def open_dialog(self, mode="summary"):

        self.dialog = AnalysisContextDialog(
            self.working,
            database=self.database,
            prepared=prepared_fixture(),
            mode=mode,
        )

        self.wait_until(
            lambda: not self.dialog._busy
        )

        return self.dialog

    def select_inspection(self):

        self.dialog.tabs.setCurrentWidget(
            self.dialog.inspection_view
        )

        self.wait_until(
            lambda: not self.dialog._inspection_busy
        )

    def close_dialog(self):

        dialog = self.dialog

        if dialog is None:
            return

        if dialog.worker.isRunning():
            dialog.worker.wait()

        worker = dialog._inspection_worker

        if worker is not None and worker.isRunning():
            worker.wait()

        self.app.processEvents()

        dialog.close()
        dialog.deleteLater()

        self.app.processEvents()

        self.dialog = None

    def test_existing_tabs_preserved(self):

        dialog = self.open_dialog()

        self.assertEqual(
            [
                dialog.tabs.tabText(i)
                for i in range(dialog.tabs.count())
            ],
            [
                "Musical Review",
                "Summary",
                "Detailed Report",
                "MIDI Inspection",
            ],
        )

        self.assertEqual(
            dialog.summary_view.toPlainText(),
            "Musical summary",
        )

        self.assertEqual(
            dialog.detail_view.toPlainText(),
            "Detailed musical evidence",
        )

    def test_direct_inspection_mode(self):

        dialog = self.open_dialog(mode="inspection")

        self.wait_until(
            lambda: not dialog._inspection_busy
        )

        self.assertIs(
            dialog.tabs.currentWidget(),
            dialog.inspection_view,
        )

        self.assertIsNotNone(
            dialog._inspection_text
        )

        self.assertTrue(dialog.copy_btn.isEnabled())
        self.assertTrue(dialog.close_btn.isEnabled())

        self.provider.assert_not_called()

    def test_inspection_without_prepared_analysis(self):

        with patch(
            f"{MODULE}.prepare_analysis",
            side_effect=AssertionError(
                "Musical analysis must not be initiated"
            ),
        ) as prepare:

            self.dialog = AnalysisContextDialog(
                self.working,
                database=self.database,
                prepared=None,
                mode="inspection",
            )

            self.wait_until(
                lambda: not self.dialog._busy
                and not self.dialog._inspection_busy
            )

            self.assertIs(
                self.dialog.tabs.currentWidget(),
                self.dialog.inspection_view,
            )

            self.assertIsNotNone(
                self.dialog._inspection_text
            )

            self.assertIsNone(
                self.dialog.worker.error
            )

            self.assertTrue(
                self.dialog.close_btn.isEnabled()
            )

            self.assertFalse(
                self.dialog.export_btn.isEnabled()
            )

            prepare.assert_not_called()
            self.provider.assert_not_called()

    def test_lazy_generation(self):

        dialog = self.open_dialog()

        self.assertIsNone(
            dialog._inspection_worker
        )

        self.assertIsNone(
            dialog._inspection_text
        )

        self.select_inspection()

        self.assertIn(
            "# MIDI Inspection",
            dialog._inspection_text,
        )

    def test_working_midi_used(self):

        dialog = self.open_dialog()

        self.select_inspection()

        self.assertIn(
            "| 1 | Unspecified | 73 | 1 | 0 | 0 |",
            dialog._inspection_text,
        )

        self.assertNotIn(
            "| 1 | Unspecified | 40 | 1 | 0 | 0 |",
            dialog._inspection_text,
        )

    def test_report_reused_within_dialog(self):

        with patch(
            f"{MODULE}.load_midi_inspection",
            wraps=load_midi_inspection,
        ) as loader:

            dialog = self.open_dialog()

            self.select_inspection()

            first = dialog._inspection_text

            dialog.tabs.setCurrentIndex(1)

            self.select_inspection()

            self.assertEqual(
                dialog._inspection_text,
                first,
            )

            loader.assert_called_once_with(
                self.working
            )

    def test_copy_original_markdown(self):

        dialog = self.open_dialog()

        self.select_inspection()

        self.assertTrue(
            dialog.copy_btn.isEnabled()
        )

        dialog.copy_text()

        self.assertEqual(
            QApplication.clipboard().text(),
            dialog._inspection_text,
        )

    def test_markdown_rendered(self):

        dialog = self.open_dialog()

        self.select_inspection()

        document = dialog.inspection_view.document()

        self.assertIn(
            "MIDI Inspection",
            document.toPlainText(),
        )

        self.assertIn(
            "<table",
            document.toHtml(),
        )

    def test_json_export_preserved(self):

        dialog = self.open_dialog()

        before = dialog._json_text

        self.select_inspection()

        self.assertEqual(
            dialog._json_text,
            before,
        )

        self.assertTrue(
            dialog.export_btn.isEnabled()
        )

    def test_inspection_failure_is_independent(self):

        with patch(
            f"{MODULE}.load_midi_inspection",
            side_effect=RuntimeError(
                "Inspection test failure"
            ),
        ):

            dialog = self.open_dialog()

            self.select_inspection()

            self.assertIn(
                "MIDI inspection unavailable",
                dialog.inspection_view.toPlainText(),
            )

            self.assertIsNone(
                dialog._inspection_text
            )

            self.assertFalse(
                dialog.copy_btn.isEnabled()
            )

            dialog.tabs.setCurrentIndex(1)

            self.assertEqual(
                dialog.summary_view.toPlainText(),
                "Musical summary",
            )

            self.assertTrue(
                dialog.copy_btn.isEnabled()
            )

    def test_review_failure_does_not_block_inspection(self):

        dialog = self.open_dialog(
            mode="review"
        )

        self.select_inspection()

        self.assertIsNotNone(
            dialog._inspection_text
        )

        self.assertIsNone(
            dialog._inspection_worker.error
        )

    def test_no_lm_call_in_summary_mode(self):

        self.open_dialog()

        self.select_inspection()

        self.provider.assert_not_called()

    def test_render_failure_preserves_source(self):

        dialog = self.open_dialog()

        with patch(
            f"{MODULE}._render_review",
            side_effect=RuntimeError(
                "Rendering test failure"
            ),
        ):

            self.select_inspection()

        self.assertEqual(
            dialog.inspection_view.toPlainText(),
            dialog._inspection_text,
        )

    def test_close_guard_during_inspection(self):

        dialog = self.open_dialog()

        dialog._inspection_busy = True

        try:

            dialog.accept()

            self.assertEqual(
                dialog.result(), 0
            )

        finally:

            dialog._inspection_busy = False

    def test_new_dialog_reads_changed_working_file(self):

        dialog = self.open_dialog()

        self.select_inspection()

        before = dialog._inspection_text

        self.close_dialog()

        create_midi(self.working, 41)

        dialog = self.open_dialog()

        self.select_inspection()

        self.assertNotEqual(
            before,
            dialog._inspection_text,
        )

        self.assertIn(
            "| 1 | Unspecified | 41 | 1 | 0 | 0 |",
            dialog._inspection_text,
        )


if __name__ == "__main__":
    unittest.main()
