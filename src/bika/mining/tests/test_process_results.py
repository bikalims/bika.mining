# -*- coding: utf-8 -*-
import unittest
from xml.etree import ElementTree

from bika.mining.browser import processresults
from bika.mining.browser.processplot import axis_ticks, chart, number
from bika.mining.browser.processplot import point_labels
from bika.mining.browser.processresults import capture_dates, outside
from bika.mining.browser.processresults import ProcessResults, report_result


class TestProcessResults(unittest.TestCase):

    def test_open_batches_for_selected_client(self):
        queries = []

        def lookup(kind, catalog, **query):
            queries.append((kind, catalog, query))
            return {"b1": "First", "b2": "Second"}

        self.addCleanup(setattr, processresults, "choices",
                        processresults.choices)
        processresults.choices = lookup
        self.assertFalse(processresults.open_batches(""))
        self.assertEqual(set(processresults.open_batches("aa")), {"b1", "b2"})
        self.assertEqual(queries, [
            ("Batch", processresults.SENAITE_CATALOG,
             {"getClientUID": "aa", "review_state": "open"})])

    def test_pdf_filename(self):
        view = ProcessResults(None, None)
        view.area_name = u"RIP"
        view.end = "2026-12-20"
        view.batch = ""
        self.assertEqual(view.pdf_filename(),
                         "Process Trend RIP 2026-12-20.pdf")

        class Batch(object):
            def getId(self):
                return "B-123"

        api = processresults.api
        self.addCleanup(setattr, api, "get_object_by_uid",
                        api.get_object_by_uid)
        api.get_object_by_uid = lambda uid: Batch()
        view.batch = "uid"
        view.area_name = u"RIP/West"
        self.assertEqual(view.pdf_filename(),
                         "Process Trend RIP_West B-123.pdf")

    def test_dates(self):
        first, last = capture_dates("2026-12-18", "2026-12-18")["query"]
        self.assertEqual(first.hour(), 0)
        self.assertEqual(last.hour(), 23)
        self.assertEqual(last.minute(), 59)
        self.assertRaises(ValueError, capture_dates, "", "")
        self.assertRaises(ValueError, capture_dates,
                          "2026-12-18", "2026-12-17")

    def test_report_result_precision(self):
        class Analysis(object):
            def getResult(self):
                return self.raw

            def getPrecision(self):
                return self.precision

            def getExponentialFormatPrecision(self):
                return 6

        analysis = Analysis()
        analysis.precision = 2
        analysis.raw = "92.6666666667"
        value, display = report_result(analysis)
        self.assertEqual(display, u"92.67")
        self.assertTrue(outside(value, 92.67, None))
        analysis.raw = "83.0"
        self.assertEqual(report_result(analysis), (83.0, u"83.00"))
        analysis.precision = 1
        self.assertEqual(report_result(analysis), (83.0, u"83.0"))
        analysis.raw = "<0.01"
        self.assertEqual(report_result(analysis), (None, u"<0.01"))

    def test_specification(self):
        self.assertTrue(outside(-1, 0, None))
        self.assertTrue(outside(1, None, 0))
        self.assertFalse(outside(0, 0, 1))
        self.assertFalse(outside(1, 0, 1))
        for value in ["<0.01", "ND", None, "nan", "inf"]:
            self.assertIsNone(number(value))

    def test_axis_ticks(self):
        ticks, precision = axis_ticks(65.5, 95.5)
        self.assertEqual(ticks, list(range(60, 101, 5)))
        self.assertEqual(precision, 0)
        for span, step in [(10.1, 2), (60, 10), (300, 50), (600, 100)]:
            ticks, precision = axis_ticks(0, span)
            self.assertEqual(ticks[1] - ticks[0], step)
            self.assertEqual(precision, 0)
        ticks, precision = axis_ticks(-0.5, 0.5)
        self.assertAlmostEqual(ticks[1] - ticks[0], 0.2)
        self.assertEqual(precision, 1)
        ticks, precision = axis_ticks(0, 0)
        self.assertTrue(ticks[0] < 0 < ticks[-1])

    def test_plot(self):
        def row(i, val):
            return dict(series=i, value=val, sample=u"A&B", result=str(val))
        data = [(u"P<1", [row(0, 1), row(0, 2), row(1, 3)]),
                (u"P2", [row(1, 4)]), (u"P3", [row(0, 3), row(1, 5)])]
        svg = chart(data, [u"Fe & Al", u"Zn"], u"%", [(0, 4), (1, None)])
        root = ElementTree.fromstring(svg.encode("utf-8"))
        dots = [el for el in root if el.tag.endswith("circle")]
        self.assertEqual(len(dots), 6)
        self.assertEqual(dots[0].get("fill"), "white")
        xs = sorted(set(float(el.get("cx")) for el in dots))
        self.assertAlmostEqual(xs[1] - xs[0], xs[2] - xs[1], places=2)
        self.assertIn("Min 0", svg)
        self.assertIn("Max 4", svg)
        self.assertEqual(
            svg.count('stroke-width="2" stroke-dasharray="none"'), 2)
        self.assertEqual(chart([(u"A", [])], [u"Fe"], "", [(0, 1)]), "")

    def test_invalid_point_selection(self):
        view = ProcessResults(None, None)
        view.client = view.batch = view.spec = view.second = ""
        view.clients = view.batches = view.specs = {}
        view.area = "a"
        view.areas = {"a": "Area"}
        view.services = {"s": "Fe"}
        view.first = "s"
        view.points = {"p": "Other point"}
        view.groups = {"p": "b"}
        view.selected = ["p"]
        self.assertRaises(ValueError, view.generate)

    def test_cascading_points_and_services(self):
        view = ProcessResults(None, None)
        view.groups = {"p1": "a", "p2": "b", "p3": "a", "p4": "c"}
        view.points = {"p1": "Feed", "p2": "Mill", "p3": "RIP", "p4": "Dry"}
        view.areas = {"a": "A", "b": "B", "c": "C"}
        view.area = "a"
        view.selected = ["p1", "p2"]
        view.services = {"x": "XRF", "y": "Titration"}
        view.narrow_services = lambda pairs: None
        view.narrow_choices({"p1": {("x", "ore")}, "p2": {("y", "ore")},
                             "p3": {("y", "ore")}})
        self.assertEqual(set(view.areas), {"a", "b"})
        self.assertEqual(set(view.points), {"p1", "p3"})
        self.assertEqual(view.selected, ["p1"])
        self.assertEqual(list(view.services), ["x"])

    def test_point_label_angle_threshold(self):
        names = [u"RIP", u"DEMO 05 - RIP inlet", u"ENV-LONGID1234567890"]
        groups = [(name, [dict(series=0, value=1, sample="S", result="1")])
                  for name in names * 5]
        labels = point_labels(groups, 105)
        self.assertEqual(labels[0], [u"RIP"])
        self.assertEqual(labels[1], [u"DEMO 05 -", u"RIP inlet"])
        self.assertEqual(u"".join(labels[2]), names[2])
        for printing in (True, False):
            svg = chart(groups[:6], [u"Fe"], u"%", [(0, 2)], printing)
            self.assertNotIn("rotate(-40)", svg)
            self.assertEqual(svg.count('text-anchor="middle">RIP inlet'), 2)
            svg = chart(groups[:7], [u"Fe"], u"%", [(0, 2)], printing)
            self.assertEqual(svg.count("rotate(-40)"), 7)
