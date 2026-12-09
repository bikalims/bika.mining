# -*- coding: utf-8 -*-
from bika.lims import api
from bika.lims.browser.fields.uidreferencefield import get_backreferences
from bika.lims.interfaces import IAnalysisRequest
from bika.mining.extenders.analysisrequest import MATRIX_REFERENCE_FIELD
from plone.indexer import indexer
from senaite.core.catalog import SAMPLE_CATALOG
from senaite.core.catalog.utils import sortable_title
from senaite.core.interfaces.catalog import ISampleCatalog


MATRIX_REFERENCE_SORT_INDEX = "sortable_matrix_reference_title"


@indexer(IAnalysisRequest, ISampleCatalog)
def sortable_matrix_reference_title(sample):
    # Indexing also runs without the mining browser layer.
    matrix = MATRIX_REFERENCE_FIELD.get(sample)
    if matrix is None:
        return u""
    return api.safe_unicode(sortable_title(matrix))


def reindex_matrix_reference_samples(matrix, event):
    """Refresh the sort key of samples linked to the edited reference."""
    uids = get_backreferences(matrix, MATRIX_REFERENCE_FIELD.relationship)
    if not uids:
        return
    catalog = api.get_tool(SAMPLE_CATALOG)
    if MATRIX_REFERENCE_SORT_INDEX in catalog.indexes():
        for brain in catalog.unrestrictedSearchResults(UID=uids):
            api.get_object(brain).reindexObject(
                idxs=[MATRIX_REFERENCE_SORT_INDEX])
