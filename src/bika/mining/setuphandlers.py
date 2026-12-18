# -*- coding: utf-8 -*-
from bika.lims import api
from bika.mining.catalog.matrixreference import MATRIX_REFERENCE_SORT_INDEX
from bika.mining.catalog.process import PROCESS_INDEX
from Products.CMFPlone.interfaces import INonInstallable
from senaite.core.catalog import SAMPLE_CATALOG, SETUP_CATALOG
from senaite.core.setuphandlers import setup_other_catalogs
from zope.interface import implementer


INDEXES = [
    (SETUP_CATALOG, PROCESS_INDEX, "", "FieldIndex"),
    (SAMPLE_CATALOG, MATRIX_REFERENCE_SORT_INDEX, "", "FieldIndex"),
]


@implementer(INonInstallable)
class HiddenProfiles(object):

    def getNonInstallableProfiles(self):
        """Hide uninstall profile from site-creation and quickinstaller."""
        return [
            'bika.mining:uninstall',
        ]


def post_install(context):
    """Post install script"""
    setup_mining_folders(context)
    from bika.mining.idserver import setup_xlsx_format
    setup_xlsx_format()
    setup_sampling_methods()
    setup_template_sampling_method()
    setup_process_areas()
    setup_catalogs()


def setup_catalogs(context=None):
    """Install and backfill the mining catalog indexes."""
    setup_other_catalogs(api.get_portal(), indexes=INDEXES, columns=[])


def setup_template_sampling_method(context=None):
    """Use the mining template schema on existing installations."""
    from bika.lims import api
    types = api.get_tool("portal_types")
    types["SampleTemplate"].schema = (
        "bika.mining.extenders.sampletemplate.IMiningSampleTemplateSchema")


def setup_sampling_methods(context=None):
    """Reuse Sampling Deviations for mining sampling methods."""
    from bika.lims import api
    folder = api.get_senaite_setup().samplingdeviations
    folder.setTitle(u"Sampling Methods")
    folder.reindexObject()
    types = api.get_tool("portal_types")
    types["SamplingDeviations"].title = u"Sampling Methods"
    types["SamplingDeviation"].title = u"Sampling Method"
    existing = {api.get_title(obj).strip().lower()
                for obj in folder.objectValues()
                if api.get_portal_type(obj) == "SamplingDeviation"}
    for name in (u"Grab", u"Composite", u"Profile/Inventory"):
        if name.lower() not in existing:
            api.create(folder, "SamplingDeviation", title=name)


def setup_matrixreferences(context):
    """Keep Matrix References in the new setup, preserving existing UIDs."""
    migrate_setup_folders([
        ("matrixreferences", "Matrix References", "MatrixReferences"),
    ])


def setup_mining_folders(context):
    """Move all mining lookup folders to the new setup without copying."""
    migrate_setup_folders([
        ("matrixreferences", "Matrix References", "MatrixReferences"),
        ("shifts", "Shifts", "Shifts"),
        ("classifications", "Classifications", "Classifications"),
        ("drumbatches", "Drum/Batch", "DrumBatches"),
    ])


def migrate_setup_folders(items):
    """Preflight merges, then move folders or their existing records."""
    from bika.lims import api
    from senaite.core.setuphandlers import add_dexterity_items
    setup = api.get_senaite_setup()
    old_setup = api.get_setup()
    folders = []
    for id, title, portal_type in items:
        old_folder = old_setup.get(id) if old_setup is not None else None
        folder = setup.get(id)
        if old_folder is not None and folder is not None:
            collisions = set(old_folder.objectIds()).intersection(folder.objectIds())
            if collisions:
                raise ValueError("%s migration has conflicting IDs: %s"
                                 % (title, ", ".join(sorted(collisions))))
        folders.append((id, old_folder, folder))
    for id, old_folder, folder in folders:
        if old_folder is None:
            continue
        if folder is None:
            api.move_object(old_folder, setup, check_constraints=False)
        else:
            for obj in list(old_folder.objectValues()):
                api.move_object(obj, folder, check_constraints=False)
            old_setup.manage_delObjects([id])
    add_dexterity_items(setup, items)


def uninstall(context):
    """Uninstall script"""
    setup_catalog = api.get_tool(SETUP_CATALOG)
    if PROCESS_INDEX in setup_catalog.indexes():
        setup_catalog.delIndex(PROCESS_INDEX)
    api.get_tool("portal_types")["SamplePoint"].schema = (
        "senaite.core.content.samplepoint.ISamplePointSchema")
    catalog = api.get_tool(SAMPLE_CATALOG)
    if MATRIX_REFERENCE_SORT_INDEX in catalog.indexes():
        catalog.delIndex(MATRIX_REFERENCE_SORT_INDEX)


def setup_process_areas():
    from senaite.core.setuphandlers import add_dexterity_items
    api.get_tool("portal_types")["SamplePoint"].schema = (
        "bika.mining.extenders.samplepoint.IMiningSamplePointSchema")
    setup = api.get_senaite_setup()
    add_dexterity_items(setup, [
        ("processareas", "Process Areas", "ProcessAreas"),
    ])
    folder = setup.processareas
    if folder.objectIds():
        return
    titles = [
        u"Feed Prep & Milling", u"Pre-Leach & Leach", u"RIP", u"Elution",
        u"Precipitation", u"Tailings & Environment",
        u"Thickening-Drying & Packaging",
    ]
    for index, title in enumerate(titles, 1):
        api.create(folder, "ProcessArea", title=title, process_order=index * 10)
