# -*- coding: utf-8 -*-
import unittest
from DateTime import DateTime
from bika.mining import tat, events
from bika.mining.browser import samples
from bika.mining.extenders.analysisrequest import AnalysisRequestSchemaExtender
from bika.mining.upgrade.v1003 import upgrade as upgrade_sample_tat


class Field(object):
    def __init__(self, value=None):
        self.value = value

    def get(self, context):
        return self.value

    def set(self, context, value):
        self.value = value


class Sample(object):
    def __init__(self, target=8.0):
        self.fields = dict(TargetTAT=Field(target), TAT=Field(),
                           TATStatus=Field())
        self.received = DateTime("2026/10/01 08:00 UTC")
        self.published = None
        self.reindexed = False

    def Schema(self):
        return self

    def getField(self, name):
        return self.fields.get(name)

    def getDateReceived(self):
        return self.received

    def getDatePublished(self):
        return self.published

    def reindexObject(self, **kw):
        self.reindexed = True


class TestSampleTAT(unittest.TestCase):

    def test_target_field_validation(self):
        field = next(f for f in AnalysisRequestSchemaExtender.fields
                     if f.getName() == "TargetTAT")
        for value in ("", "0", "1.5"):
            self.assertTrue(field.validators(value, field=field) is True)
        for value in ("-1", "nan", "inf", "invalid"):
            self.assertIn("Target TAT", field.validators(value, field=field))

    def test_sample_target_overrides_analysis_due_date(self):
        sample = Sample()
        self.assertEqual(tat.get_due_date(sample), sample.received + 8.0 / 24)

    def test_zero_target_is_receipt_deadline(self):
        sample = Sample(0.0)
        self.assertEqual(tat.get_due_date(sample), sample.received)

    def test_no_receipt_has_no_deadline(self):
        sample = Sample()
        sample.received = None
        self.assertIsNone(tat.get_due_date(sample))
        self.assertFalse(tat.get_late(sample))

    def test_missing_target_delegates_to_core(self):
        due, late = tat._get_due_date, tat._get_late
        try:
            tat._get_due_date = lambda sample: "core deadline"
            tat._get_late = lambda sample: "core late"
            sample = Sample(None)
            self.assertEqual(tat.get_due_date(sample), "core deadline")
            self.assertEqual(tat.get_late(sample), "core late")
            del sample.fields["TargetTAT"]
            self.assertEqual(tat.get_due_date(sample), "core deadline")
        finally:
            tat._get_due_date, tat._get_late = due, late

    def test_publication_at_deadline_is_on_time(self):
        sample = Sample()
        sample.published = tat.get_due_date(sample)
        self.assertFalse(tat.get_late(sample))
        self.assertEqual(events.tat_status(8, sample.received,
                                           sample.published), "On Time")
        sample.published += 1.0 / 86400
        self.assertTrue(tat.get_late(sample))
        self.assertEqual(events.tat_status(8, sample.received,
                                           sample.published), "Late")

    def test_publication_records_actual_hours_and_clears_on_reopen(self):
        sample = Sample()
        sample.published = sample.received + 10.0 / 24
        event = type("Event", (), {})()
        event.transition = type("Transition", (), {
            "id": "publish", "new_state_id": "published"})()
        events.after_transition(sample, event)
        self.assertAlmostEqual(sample.fields["TAT"].value, 10)
        self.assertEqual(sample.fields["TATStatus"].value, "Late")
        event.transition.id = "retract"
        event.transition.new_state_id = "sample_received"
        sample.reindexed = False
        events.after_transition(sample, event)
        self.assertIsNone(sample.fields["TAT"].value)
        self.assertEqual(sample.fields["TATStatus"].value, "")
        self.assertTrue(sample.reindexed)

    def test_actual_tat_is_published_only_and_supports_existing_samples(self):
        original = tat.api.get_workflow_status_of
        try:
            sample = Sample()
            sample.published = sample.received + 0.5
            tat.api.get_workflow_status_of = lambda obj: "published"
            self.assertEqual(tat.actual_tat(sample), 12)
            sample.fields["TAT"].value = 0.0
            self.assertEqual(tat.actual_tat(sample), 0)
            tat.api.get_workflow_status_of = lambda obj: "verified"
            self.assertIsNone(tat.actual_tat(sample))
        finally:
            tat.api.get_workflow_status_of = original

    def test_listing_columns_are_added_once_to_every_state(self):
        original = samples.is_installed
        try:
            samples.is_installed = lambda: True
            listing = type("Listing", (), {})()
            listing.columns = {}
            listing.review_states = [{"columns": ["Title"]},
                                     {"columns": ["getId", "SampleType"]}]
            adapter = samples.SamplesListingViewAdapter(listing, None)
            adapter.before_render()
            adapter.before_render()
            self.assertEqual(listing.review_states[0]["columns"],
                             ["MatrixReference", "Title", "TimeTransferred",
                              "TargetTAT", "TAT"])
            self.assertEqual(listing.review_states[1]["columns"],
                             ["getId", "MatrixReference", "SampleType",
                              "TimeTransferred", "TargetTAT", "TAT"])
        finally:
            samples.is_installed = original

    def test_listing_shows_service_titles_for_sample_and_partition(self):
        sample = Sample(None)
        partition = Sample(None)
        sample.getDescendants = lambda all_descendants: [partition]
        class Listing(object):
            def str_date(self, date):
                return ""

            def get_active_keywords(self):
                return ["Fe2"]

            def get_keyword_filter_url(self, keyword):
                return "?filter=" + keyword

        listing = Listing()
        adapter = samples.SamplesListingViewAdapter(listing, None)
        column = "getAnalysesKeywords"
        item = {column: "Fe", "replace": {column: "<a>Fe</a>"}}

        class Analysis(object):
            def __init__(self, title, keyword):
                self.title = title
                self.keyword = keyword

            def getAnalysisService(self):
                return self

            def getKeyword(self):
                return self.keyword

        sample.objectValues = lambda spec: [Analysis("Iron (II)", "Fe2")]
        partition.objectValues = lambda spec: [Analysis("Iron & salts", "Fe")]
        installed = samples.is_installed
        get_object = samples.api.get_object
        get_title = samples.api.get_title
        get_status = samples.api.get_workflow_status_of
        try:
            samples.is_installed = lambda: True
            samples.api.get_object = lambda obj: obj
            samples.api.get_title = lambda obj: obj.title
            samples.api.get_workflow_status_of = lambda obj: "sample_received"
            adapter.folder_item(sample, item, 0)
            self.assertEqual(item[column], u"Iron & salts, Iron (II)")
            links = item["replace"][column]
            self.assertIn('href="?filter=Fe"', links)
            self.assertIn('href="?filter=Fe2" class="analysis-keyword-filter active"',
                          links)
            self.assertIn('>Iron &amp; salts</a>, <a ', links)
            self.assertIn('>Iron (II)</a>', links)
        finally:
            samples.is_installed = installed
            samples.api.get_object = get_object
            samples.api.get_title = get_title
            samples.api.get_workflow_status_of = get_status

    def test_listing_shows_elapsed_and_published_hours(self):
        installed = samples.is_installed
        get_object = tat.api.get_object
        get_status = tat.api.get_workflow_status_of
        try:
            sample = Sample(0.5)
            sample.received = DateTime() - 3.35 / 24
            listing = type("Listing", (), {"str_date": lambda self, date: ""})()
            adapter = samples.SamplesListingViewAdapter(listing, None)
            samples.is_installed = lambda: True
            tat.api.get_object = lambda obj: obj
            tat.api.get_workflow_status_of = lambda obj: "sample_received"
            self.assertEqual(adapter.folder_item(sample, {}, 0)["TAT"], "3.35")
            self.assertIsNone(tat.actual_tat(sample))
            tat.api.get_workflow_status_of = lambda obj: "published"
            sample.fields["TAT"].value = 4.5
            self.assertEqual(adapter.folder_item(sample, {}, 0)["TAT"], "4.50")
        finally:
            samples.is_installed = installed
            tat.api.get_object = get_object
            tat.api.get_workflow_status_of = get_status

    def test_upgrade_backfills_published_samples_and_refreshes_deadlines(self):
        search = tat.api.search
        get_object = tat.api.get_object
        status = tat.api.get_workflow_status_of
        try:
            published, pending = Sample(), Sample()
            published.published = published.received + 0.5
            tat.api.search = lambda query: [published, pending]
            tat.api.get_object = lambda obj: obj
            tat.api.get_workflow_status_of = lambda obj: (
                "published" if obj is published else "sample_received")
            upgrade_sample_tat(None)
            self.assertEqual(published.fields["TAT"].value, 12)
            self.assertEqual(published.fields["TATStatus"].value, "Late")
            self.assertIsNone(pending.fields["TAT"].value)
            self.assertTrue(published.reindexed)
            self.assertTrue(pending.reindexed)
        finally:
            tat.api.search = search
            tat.api.get_object = get_object
            tat.api.get_workflow_status_of = status
