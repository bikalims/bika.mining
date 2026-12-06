# -*- coding: utf-8 -*-
from DateTime import DateTime
from bika.lims import api
from bika.mining import _
from bika.mining.tat import actual_tat, actual_tat_status, classify_tat
from bika.mining.tat import elapsed_hours, target_hours
from senaite.core.i18n import translate


class TATRenderer(object):
    def __init__(self, context):
        self.context = context

    def __call__(self, field):
        sample = self.context
        if api.get_workflow_status_of(sample) == "published":
            hours = actual_tat(sample)
            status = actual_tat_status(sample, hours)
        else:
            hours = elapsed_hours(sample.getDateReceived(), DateTime())
            status = classify_tat(target_hours(sample), hours)
        if field.getName() == "TATStatus":
            return translate(_(status)) if status else u""
        return u"{:.2f}".format(hours) if hours is not None else u""
