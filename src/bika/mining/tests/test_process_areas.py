import unittest

from bika.lims import api
from bika.mining.browser.samplepoints import MiningSamplePointsView
from bika.mining.catalog.process import PROCESS_INDEX
from bika.mining.extenders.samplepoint import IMiningSamplePointSchema
from bika.mining.interfaces import IBikaMiningLayer
from bika.mining.testing import BIKA_MINING_INTEGRATION_TESTING
from plone.app.testing import TEST_USER_ID, setRoles
from senaite.core.catalog import SETUP_CATALOG
from zope.interface import alsoProvides


class TestProcessAreas(unittest.TestCase):
    layer = BIKA_MINING_INTEGRATION_TESTING

    def test_process_areas(self):
        setRoles(self.layer["portal"], TEST_USER_ID, ["Manager"])
        request = self.layer["request"]
        alsoProvides(request, IBikaMiningLayer)
        setup = api.get_senaite_setup()
        catalog = api.get_tool(SETUP_CATALOG)
        areas = catalog(portal_type="ProcessArea", sort_on=PROCESS_INDEX)
        self.assertEqual(len(areas), 7)
        rip = api.get_object(areas[2])
        self.assertEqual(rip.Title(), "RIP")
        folder = setup.samplepoints
        view = folder.restrictedTraverse("@@view")
        self.assertIsInstance(view, MiningSamplePointsView)
        points = []
        for title in (u"A", u"B", u"C"):
            point = api.create(folder, "SamplePoint", title=title)
            if title != u"C":
                IMiningSamplePointSchema["process_area"].set(point, rip)
            points.append(point)
            point.reindexObject()
        self.assertFalse(view.set_field(points[0], "process_order", "-1"))
        view.set_field(points[0], "process_order", "20")
        view.set_field(points[1], "process_order", "10")
        brains = catalog(UID=list(map(api.get_uid, points)),
                         sort_on=PROCESS_INDEX)
        self.assertEqual([b.Title for b in brains], ["B", "A", "C"])
        item = view.folderitem(points[0], {"replace": {}, "allow_edit": []}, 0)
        self.assertEqual(item["category"], "RIP")
        self.assertEqual(item["process_order"], 20)
        self.assertIn("process_order", item["allow_edit"])
        from zope.lifecycleevent import modified
        IMiningSamplePointSchema["process_area"].set(
            points[2], api.get_object(areas[3]))
        points[2].reindexObject()
        rip.process_order = 50
        modified(rip)
        brains = catalog(UID=list(map(api.get_uid, points)),
                         sort_on=PROCESS_INDEX)
        self.assertEqual([b.Title for b in brains], ["C", "B", "A"])
        view.folderitems()
        self.assertEqual(view.categories[:2], ["Elution", "RIP"])

    def test_upgrade(self):
        from bika.mining.upgrade.v1008 import upgrade
        setRoles(self.layer["portal"], TEST_USER_ID, ["Manager"])
        upgrade(api.get_tool("portal_setup"))
        self.assertEqual(len(api.get_senaite_setup().processareas), 7)
