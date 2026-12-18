from bika.lims import api
from senaite.core.schema.uidreferencefield import get_backrefs
from bika.mining.extenders.samplepoint import get_process_area
from bika.mining.interfaces import IProcessArea
from plone.indexer import indexer
from senaite.core.catalog import SETUP_CATALOG
from senaite.core.interfaces import ISamplePoint, ISetupCatalog


PROCESS_INDEX = "mining_process_sequence"


def order_key(obj):
    if obj is None:
        return u"1"
    return u"0%020d:%s" % (getattr(obj, "process_order", 0) or 0,
                           api.safe_unicode(api.get_title(obj)).lower())


@indexer(IProcessArea, ISetupCatalog)
def area_sequence(area):
    return order_key(area)


@indexer(ISamplePoint, ISetupCatalog)
def point_sequence(point):
    return order_key(get_process_area(point)) + u"\0" + order_key(point)


def reindex_points(area, event):
    catalog = api.get_tool(SETUP_CATALOG)
    if PROCESS_INDEX not in catalog.indexes():
        return
    for uid in get_backrefs(area, "SamplePointProcessArea"):
        point = api.get_object_by_uid(uid, None)
        if point is not None:
            point.reindexObject(idxs=[PROCESS_INDEX])
