# -*- coding: utf-8 -*-
from bika.mining import _
from plone.autoform import directives
from senaite.core.catalog import SETUP_CATALOG
from senaite.core.content.samplepoint import ISamplePointSchema
from senaite.core.schema import UIDReferenceField
from senaite.core.z3cform.widgets.uidreference import UIDReferenceWidgetFactory
from zope import schema


class IMiningSamplePointSchema(ISamplePointSchema):
    directives.widget(
        "process_area", UIDReferenceWidgetFactory, catalog=SETUP_CATALOG,
        query={"is_active": True, "sort_on": "mining_process_sequence"},
    )
    process_area = UIDReferenceField(
        title=_(u"Process Area"), allowed_types=("ProcessArea",),
        multi_valued=False, relationship="SamplePointProcessArea",
        required=False,
    )
    process_order = schema.Int(
        title=_(u"Process Order"), min=0, default=0,
        description=_(u"Sequence within the process area for trend reports."),
    )


def get_process_area(point):
    if getattr(point, "process_area", None):
        return IMiningSamplePointSchema["process_area"].get(point)
