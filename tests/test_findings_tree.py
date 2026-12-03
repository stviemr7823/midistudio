"""Hierarchical findings presentation and evidence preservation."""

import unittest

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from midi_studio.engine.diagnostics import Diagnostic
from midi_studio.ui.problems_panel import ProblemsPanel


def finding(severity, rule, channel, bar, time):
    return Diagnostic(
        rule_id=rule,
        tier="symbolic",
        severity=severity,
        channel=channel,
        bar_start=bar,
        bar_end=bar + 1,
        time_sec=time,
        summary=f"{rule}: example at bar {bar}",
    )


class FindingsTreeTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.panel = ProblemsPanel()
        self.addCleanup(self.panel.close)

        self.items = [
            finding("warning", "breath_limit", 2, 4, 7.5),
            finding("error", "hard_range", 0, 20, 40.5),
            finding("info", "low_interval_mud", -1, 2, 1.5),
            finding("error", "hard_range", 0, 3, 4.25),
            finding("error", "string_chord", 1, 10, 20.0),
        ]

        self.panel.set_diagnostics(self.items)

    def roots(self):
        tree = self.panel.tree
        return [
            tree.topLevelItem(i)
            for i in range(tree.topLevelItemCount())
        ]

    def leaves(self):
        return [
            root.child(i).child(j)
            for root in self.roots()
            for i in range(root.childCount())
            for j in range(root.child(i).childCount())
        ]

    def records(self):
        return [
            leaf.data(0, Qt.ItemDataRole.UserRole)
            for leaf in self.leaves()
        ]

    def test_severity_grouping_and_counts(self):
        roots = self.roots()
        self.assertEqual(
            [root.text(0) for root in roots],
            ["Errors (3)", "Warnings (1)", "Information (1)"],
        )

        self.assertEqual(roots[0].childCount(), 2)
        self.assertEqual(
            roots[0].child(0).text(0),
            "Instrument range (2)",
        )

    def test_initial_expansion(self):
        errors, warnings, info = self.roots()

        self.assertTrue(errors.isExpanded())
        self.assertFalse(warnings.isExpanded())
        self.assertFalse(info.isExpanded())

        for root in self.roots():
            for i in range(root.childCount()):
                self.assertFalse(root.child(i).isExpanded())

    def test_all_original_records_remain_accessible(self):
        self.assertCountEqual(
            self.records(), self.items
        )

    def test_category_chronology(self):
        category = self.roots()[0].child(0)

        times = [
            category.child(i).data(
                0, Qt.ItemDataRole.UserRole
            ).time_sec
            for i in range(category.childCount())
        ]

        self.assertEqual(times, [4.25, 40.5])

    def test_severity_and_channel_filters(self):
        self.panel.warn_chk.setChecked(False)
        self.assertEqual(len(self.records()), 4)

        index = self.panel.channel_combo.findData(0)
        self.panel.channel_combo.setCurrentIndex(index)

        self.assertEqual(len(self.records()), 2)
        self.assertTrue(
            all(d.channel == 0 for d in self.records())
        )

        self.assertEqual(
            self.panel.summary_lbl.text(),
            "Showing 2 of 5 findings",
        )

    def test_leaf_selection_preserves_seek_record(self):
        received = []
        self.panel.diagnostic_selected.connect(received.append)

        root = self.roots()[0]
        category = root.child(0)
        leaf = category.child(0)

        self.panel.tree.itemClicked.emit(root, 0)
        self.panel.tree.itemClicked.emit(category, 0)

        self.assertEqual(received, [])

        self.panel.tree.itemClicked.emit(leaf, 0)

        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].time_sec, 4.25)
        self.assertEqual(received[0], self.items[3])

    def test_large_collection_is_not_discarded(self):
        items = [
            finding(
                "warning",
                "breath_limit",
                i % 16,
                i + 1,
                float(i),
            )
            for i in range(400)
        ]

        self.panel.set_diagnostics(items)

        self.assertEqual(len(self.roots()), 1)
        self.assertEqual(self.roots()[0].childCount(), 1)
        self.assertFalse(self.roots()[0].isExpanded())
        self.assertEqual(len(self.records()), 400)

    def test_empty_collection_clears_tree(self):
        self.panel.set_diagnostics([])

        self.assertEqual(self.roots(), [])
        self.assertEqual(
            self.panel.summary_lbl.text(),
            "Showing 0 of 0 findings",
        )

    def test_unknown_rule_is_retained(self):
        item = finding(
            "info", "future_diagnostic", 0, 1, 0.0
        )

        self.panel.set_diagnostics([item])

        self.assertEqual(
            self.roots()[0].child(0).text(0),
            "Future diagnostic (1)",
        )
        self.assertEqual(self.records(), [item])


if __name__ == "__main__":
    unittest.main()
