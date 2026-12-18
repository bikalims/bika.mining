from AccessControl import Unauthorized
from bika.lims import api
from bika.lims.api.security import check_permission
from bika.mining import _
from bika.mining.catalog.process import PROCESS_INDEX, order_key
from bika.mining.extenders.samplepoint import get_process_area
from collections import OrderedDict
from Products.CMFCore.permissions import ModifyPortalContent
from senaite.core.browser.controlpanel.samplepoints.view import SamplePointsView


class MiningSamplePointsView(SamplePointsView):

    def __init__(self, context, request):
        super(MiningSamplePointsView, self).__init__(context, request)
        self.contentFilter["sort_on"] = PROCESS_INDEX
        self.show_categories = True
        self.expand_all_categories = False
        self.categories = []
        self.area_keys = {}
        self.columns["process_order"] = {
            "title": _(u"Process Order"), "index": PROCESS_INDEX,
            "ajax": True, "refetch": True,
        }
        names = ["Title", "process_order", "SampleTypes", "Description"]
        self.columns = OrderedDict((name, self.columns[name]) for name in names)
        for state in self.review_states:
            state["columns"] = names

    def folderitem(self, obj, item, index):
        point = api.get_object(obj)
        item = super(MiningSamplePointsView, self).folderitem(point, item, index)
        area = get_process_area(point)
        label = api.get_title(area) if area else _(u"Unassigned")
        item["category"] = label
        self.area_keys[label] = order_key(area)
        item["process_order"] = getattr(point, "process_order", 0) or 0
        if check_permission(ModifyPortalContent, point):
            item["allow_edit"].append("process_order")
        return item

    def folderitems(self):
        self.area_keys.clear()
        items = super(MiningSamplePointsView, self).folderitems()
        self.categories = sorted(self.area_keys, key=self.area_keys.get)
        return items

    def set_field(self, obj, name, value):
        if (name != "process_order" or api.get_portal_type(obj) != "SamplePoint"
                or api.get_parent(obj) != self.context
                or not check_permission(ModifyPortalContent, obj)):
            raise Unauthorized
        if not str(value).isdigit():
            return []
        obj.process_order = int(value)
        obj.reindexObject(idxs=[PROCESS_INDEX])
        return [obj]
