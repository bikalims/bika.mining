# -*- coding: utf-8 -*-
"""Sample deadlines, independent of analysis service turnaround times."""
from DateTime import DateTime
from bika.lims import api
from bika.lims.content.analysisrequest import AnalysisRequest


_get_due_date = AnalysisRequest.getDueDate
_get_late = AnalysisRequest.getLate


def target_hours(sample):
    field = sample.Schema().getField("TargetTAT")
    return field.get(sample) if field is not None else None


def elapsed_hours(received, published):
    if received is None or published is None:
        return None
    hours = (DateTime(published).timeTime() -
             DateTime(received).timeTime()) / 3600.0
    return hours if hours >= 0 else None


def classify_tat(target, elapsed):
    if target is None or elapsed is None:
        return ""
    return "On Time" if elapsed <= target else "Late"


def get_due_date(self):
    hours = target_hours(self)
    if hours is None:
        return _get_due_date(self)
    received = self.getDateReceived()
    return DateTime(received) + hours / 24.0 if received else None


def get_late(self):
    if target_hours(self) is None:
        return _get_late(self)
    due = get_due_date(self)
    return bool(due and due < (self.getDatePublished() or DateTime()))


def actual_tat(sample):
    """Compute for existing published samples too, without a data migration."""
    if api.get_workflow_status_of(sample) != "published":
        return None
    field = sample.Schema().getField("TAT")
    value = field.get(sample) if field is not None else None
    if value is not None:
        return value
    return elapsed_hours(sample.getDateReceived(), sample.getDatePublished())


def display_tat(sample):
    """Show elapsed hours after receipt and final hours after publication."""
    if api.get_workflow_status_of(sample) == "published":
        return actual_tat(sample)
    return elapsed_hours(sample.getDateReceived(), DateTime())


def actual_tat_status(sample, elapsed):
    """Use the recorded outcome, or recover it for older publications."""
    if elapsed is None:
        return ""
    field = sample.Schema().getField("TATStatus")
    status = field.get(sample) if field is not None else None
    return status or classify_tat(target_hours(sample), elapsed)
