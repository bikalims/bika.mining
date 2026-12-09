# -*- coding: utf-8 -*-
def upgrade(context):
    """Refresh Sample deadlines and backfill published turnaround values."""
    from bika.lims import api
    from bika.mining.events import tat_status
    from bika.mining.tat import elapsed_hours, target_hours
    for brain in api.search({"portal_type": "AnalysisRequest"}):
        sample = api.get_object(brain)
        if api.get_workflow_status_of(sample) == "published":
            received = sample.getDateReceived()
            published = sample.getDatePublished()
            for name, value in (
                ("TAT", elapsed_hours(received, published)),
                ("TATStatus", tat_status(target_hours(sample), received, published)),
            ):
                field = sample.Schema().getField(name)
                if field is not None:
                    field.set(sample, value)
        sample.reindexObject(idxs=["getDueDate"])
