# -*- coding: utf-8 -*-
import os
import unittest
from openpyxl import Workbook, load_workbook

from bika.mining.browser.overrides import setupdata


class Record(object):
    def __init__(self, **values):
        self.__dict__.update(values)

    def Title(self):
        return self.title

    def reindexObject(self):
        pass


def setup_search(test, records):
    test.addCleanup(setattr, setupdata.api, "search", setupdata.api.search)

    def search(query, catalog):
        test.assertEqual(catalog, setupdata.SETUP_CATALOG)
        test.assertEqual(query["path"]["depth"], 1)
        path = query["path"]["query"]
        return [Record(getObject=lambda obj=obj: obj)
                for obj in records[path]
                if obj.portal_type == query["portal_type"]]

    setupdata.api.search = search


class TestMatrixReferenceImport(unittest.TestCase):
    def setUp(self):
        self.created = []
        folder = Record(getPhysicalPath=lambda: ("", "site", "setup", "matrixreferences"))
        setup_search(self, {"/site/setup/matrixreferences": self.created})
        self.importer = setupdata.Matrix_References(None)
        self.importer.context = Record(setup=Record(matrixreferences=folder))
        self.importer.lsd = Record(deferred=[])
        self.original_create = setupdata.api.create
        self.original_get_setup = setupdata.api.get_senaite_setup
        setupdata.api.get_senaite_setup = lambda: self.importer.context.setup

        def create(folder, portal_type, **values):
            self.assertIs(folder, self.importer.context.setup.matrixreferences)
            obj = Record(portal_type=portal_type, **values)
            self.created.append(obj)
            return obj

        setupdata.api.create = create

    def tearDown(self):
        setupdata.api.create = self.original_create
        setupdata.api.get_senaite_setup = self.original_get_setup

    def run_rows(self, rows):
        self.importer.get_rows = lambda start: iter(rows)
        self.importer.Import()

    def test_fields_and_deferred_references(self):
        self.run_rows([{"Matrix Ref": "Feed", "Area": "Plant",
                        "Circuit / Area": "Mill", "Target TAT (h)": 0,
                        "Plant Sample ID": "Feed point", "Sample Type": "Ore"}])
        obj = self.created[0]
        self.assertEqual(obj.title, "Feed")
        self.assertFalse(hasattr(obj, "area"))
        self.assertFalse(hasattr(obj, "circuit_area"))
        self.assertEqual(obj.target_tat, 0.0)
        deferred = self.importer.lsd.deferred
        self.assertEqual(len(deferred), 2)
        self.assertEqual(deferred[0]["src_field"], "plant_sample_id")
        self.assertEqual(deferred[0]["dest_query"]["title"], "Feed point")
        self.assertEqual(deferred[1]["dest_query"]["portal_type"], "SampleType")

    def test_duplicates_and_blank_titles(self):
        rows = [{"Title": "Feed"}, {"Title": " feed "}, {"Title": ""}]
        self.run_rows(rows)
        self.run_rows(rows)
        self.assertEqual(len(self.created), 1)
        self.assertIsNone(self.created[0].target_tat)

    def test_rejects_invalid_tat_before_creation(self):
        for value in ("invalid", "-1", "nan", "inf", "72 in-house; 336 external"):
            with self.assertRaises(ValueError):
                self.run_rows([{"Title": "Feed", "Target TAT": value}])
        self.assertEqual(self.created, [])

    def test_standard_worksheet_layout(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Matrix References"
        sheet.append(["Title", "Target TAT (h)"])
        sheet.append(["Description of columns", None])
        sheet.append(["Example only", None])
        sheet.append(["Feed", 8])
        self.importer.lsd.context = self.importer.context
        self.importer(self.importer.lsd, workbook, "bika.mining", "test")
        self.assertEqual(len(self.created), 1)
        self.assertEqual(self.created[0].title, "Feed")
        self.assertEqual(self.created[0].target_tat, 8.0)

    def test_lotus_workbook(self):
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                            "setupdata", "Lotus new setup data v4.xlsx")
        if not os.path.exists(path):
            self.skipTest("Local Lotus v4 setup workbook is not bundled")
        workbook = load_workbook(path, data_only=True)
        sheet = workbook["Matrix References"]
        self.assertEqual(sheet["D79"].value, 408)
        self.assertTrue(
            any(setupdata._key(cell.value) in
                ("title", "matrix ref", "matrix reference")
                for cell in next(sheet.iter_rows())),
            "Unrecognized Matrix References headers: %r" %
            ([cell.value for cell in next(sheet.iter_rows())],))
        expected = [tuple(cell.value for cell in row[:5])
                    for row in list(sheet.rows)[3:] if row[0].value]
        self.assertTrue(expected)
        self.importer.lsd.context = self.importer.context
        self.importer(self.importer.lsd, workbook, "bika.mining", "Lotus")
        self.assertEqual(len(self.created), len(expected))
        deferred = self.importer.lsd.deferred
        expected_references = sum(bool(values[1]) + bool(values[4])
                                  for values in expected)
        self.assertEqual(len(deferred), expected_references)
        reference_index = 0
        for index, values in enumerate(expected):
            title, point, description, tat, sample_type = values
            obj = self.created[index]
            self.assertEqual(obj.title, title)
            self.assertFalse(hasattr(obj, "area"))
            self.assertFalse(hasattr(obj, "circuit_area"))
            self.assertEqual(obj.target_tat, tat)
            for field, value in (("plant_sample_id", point),
                                 ("sample_type", sample_type)):
                if not value:
                    continue
                reference = deferred[reference_index]
                self.assertIs(reference["src_obj"], obj)
                self.assertEqual(reference["src_field"], field)
                self.assertEqual(reference["dest_query"]["title"], value)
                reference_index += 1
        self.assertEqual(self.created[0].title, "SM-01")
        self.assertEqual(self.created[1].title, "SM-03")
        self.assertEqual(self.created[1].target_tat, 6.0)
        self.importer(self.importer.lsd, workbook, "bika.mining", "Lotus")
        self.assertEqual(len(self.created), len(expected))
        self.assertEqual(len(deferred), expected_references)


class TestSampleTemplateUpdates(unittest.TestCase):
    def setUp(self):
        self.matrix = Record(title="SM-07", portal_type="MatrixReference")
        self.template = Record(title="SM-07", portal_type="SampleTemplate",
                               matrix_reference=None, target_tat=6)
        self.templates = [self.template]
        self.matrices = [self.matrix]
        setup_search(self, {
            "/site/setup/sampletemplates": self.templates,
            "/site/setup/matrixreferences": self.matrices,
        })
        self.setup = Record(
            sampletemplates=Record(
                getPhysicalPath=lambda: ("", "site", "setup", "sampletemplates")),
            matrixreferences=Record(
                getPhysicalPath=lambda: ("", "site", "setup", "matrixreferences")),
        )
        self.get_setup = setupdata.api.get_senaite_setup
        self.schema = setupdata.IMiningSampleTemplate
        setupdata.api.get_senaite_setup = lambda: self.setup
        setupdata.IMiningSampleTemplate = {"matrix_reference": Record(
            get=lambda template: template.matrix_reference,
            set=lambda template, matrix: setattr(template, "matrix_reference", matrix),
        )}
        self.addCleanup(setattr, setupdata.api, "get_senaite_setup", self.get_setup)
        self.addCleanup(setattr, setupdata, "IMiningSampleTemplate", self.schema)

    def run_import(self, rows):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = setupdata.TEMPLATE_UPDATE_SHEET
        headings = ["Sample Template", "Matrix Reference", "Target TAT (h)"]
        sheet.append(headings)
        sheet.append([sheet.title])
        sheet.append(headings)
        for row in rows:
            sheet.append(row)
        importer = setupdata.Import_to_Sample_Templates(None)
        importer(Record(context=None), workbook, "bika.mining", "test")

    def test_sets_reference_and_preserves_blank_target(self):
        self.run_import([[" sm-07 ", "SM-07", None]])
        self.assertIs(self.template.matrix_reference, self.matrix)
        self.assertEqual(self.template.target_tat, 6)
        self.run_import([["SM-07", "SM-07", 0]])
        self.assertEqual(self.template.target_tat, 0)
        self.template.reindexObject = lambda: self.fail("Unchanged template reindexed")
        self.run_import([["SM-07", "SM-07", 0]])

    def test_rejects_duplicate_workbook_rows_before_writing(self):
        with self.assertRaisesRegexp(ValueError, "Row 5: duplicate template"):
            self.run_import([["SM-07", "SM-07", 1], ["sm-07", "SM-07", 2]])
        self.assertIsNone(self.template.matrix_reference)
        self.assertEqual(self.template.target_tat, 6)

    def test_reports_ambiguous_templates_and_missing_references(self):
        self.templates.append(Record(title="sm-07", portal_type="SampleTemplate"))
        with self.assertRaisesRegexp(ValueError, "found 2"):
            self.run_import([["SM-07", "Unknown", 1]])
        self.assertIsNone(self.template.matrix_reference)

    def test_skips_lookup_tab_in_template_update_workbook(self):
        workbook = Workbook()
        workbook.active.title = "Matrix References"
        workbook.create_sheet(setupdata.TEMPLATE_UPDATE_SHEET)
        importer = setupdata.Matrix_References(None)
        importer.Import = lambda: self.fail("Lookup tab was imported")
        importer(Record(context=None), workbook, "bika.mining", "test")
