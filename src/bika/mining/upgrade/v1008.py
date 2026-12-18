from bika.mining.setuphandlers import setup_catalogs, setup_process_areas


def upgrade(context):
    for step in ("typeinfo", "workflow", "rolemap"):
        context.runImportStepFromProfile(
            "profile-bika.mining:default", step, run_dependencies=False)
    setup_process_areas()
    setup_catalogs()
