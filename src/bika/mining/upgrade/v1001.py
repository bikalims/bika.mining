# -*- coding: utf-8 -*-
from bika.mining.setuphandlers import post_install


def upgrade(context):
    """Apply new definitions without purging existing setup records."""
    context.runImportStepFromProfile("profile-bika.mining:default", "rolemap")
    context.runImportStepFromProfile("profile-bika.mining:default", "typeinfo")
    context.runImportStepFromProfile("profile-bika.mining:default", "workflow")
    post_install(context)
