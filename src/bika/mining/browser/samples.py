# -*- coding: utf-8 -*-
from cgi import escape as html_escape

from bika.lims import api
from bika.lims.utils import get_link
from bika.lims.utils import get_link_for
from bika.mining import _
from bika.mining.catalog.matrixreference import MATRIX_REFERENCE_SORT_INDEX
from bika.mining.config import is_installed
from bika.mining.tat import display_tat, target_hours
from senaite.app.listing.interfaces import IListingViewAdapter
from senaite.core.i18n import translate
from bika.lims import _ as core_message
from zope.interface import implementer


@implementer(IListingViewAdapter)
class SamplesListingViewAdapter(object):
    # Apply the Client Batch ID after the add-on that supplies the column.
    priority_order = 1100

    def __init__(self, listing, context):
        self.listing = listing
        self.context = context

    def before_render(self):
        if not is_installed():
            return
        if "getAnalysesKeywords" in self.listing.columns:
            self.listing.columns["getAnalysesKeywords"]["alt"] = _(
                u"Analysis Service titles for the sample and its partitions")
        self.listing.columns["MatrixReference"] = {
            "title": _(u"Matrix Reference"), "toggle": True,
            "index": MATRIX_REFERENCE_SORT_INDEX}
        for state in self.listing.review_states:
            columns = state["columns"]
            if "MatrixReference" not in columns:
                position = (columns.index("getId") + 1
                            if "getId" in columns else 0)
                columns.insert(position, "MatrixReference")
        for name, title in (("TimeTransferred", u"Time Transferred"),
                            ("TargetTAT", u"Target TAT (h)"),
                            ("TAT", u"TAT (h)")):
            self.listing.columns[name] = {"title": _(title), "toggle": True}
            for state in self.listing.review_states:
                if name not in state["columns"]:
                    state["columns"].append(name)

    def folder_item(self, obj, item, index):
        if not is_installed():
            return item
        sample = api.get_object(obj)
        client_sample_id = item.get("getClientSampleID")
        if client_sample_id:
            item["replace"]["getClientSampleID"] = get_link_for(
                sample, value=html_escape(api.safe_unicode(client_sample_id)))

        if "ClientBatchID" in item:
            batch = sample.getBatch()
            client_batch_id = batch.getClientBatchID() if batch else None
            if client_batch_id:
                item["ClientBatchID"] = client_batch_id
                item["replace"]["ClientBatchID"] = get_client_batch_link(
                    batch, client_batch_id)

        if "getAnalysesKeywords" in item:
            analyses = []
            containers = [sample]
            containers.extend(sample.getDescendants(all_descendants=True))
            for container in containers:
                for analysis in container.objectValues(spec="Analysis"):
                    service = analysis.getAnalysisService()
                    title = api.safe_unicode(api.get_title(
                        service if service is not None else analysis))
                    analyses.append((title, analysis.getKeyword()))
            analyses.sort(key=lambda entry: entry[0])
            item["getAnalysesKeywords"] = u", ".join(
                title for title, keyword in analyses)
            active_keywords = self.listing.get_active_keywords()
            item.setdefault("replace", {})["getAnalysesKeywords"] = u", ".join(
                self.analysis_filter_link(title, keyword, active_keywords)
                for title, keyword in analyses)
        field = sample.Schema().getField("MatrixReference")
        matrix = field.get(sample) if field is not None else None
        item["MatrixReference"] = (
            api.get_title(matrix) if matrix is not None else u"")
        if matrix is not None:
            item.setdefault("replace", {})["MatrixReference"] = get_link_for(
                matrix)
        field = sample.Schema().getField("TimeTransferred")
        transferred = field.get(sample) if field is not None else None
        item["TimeTransferred"] = self.listing.str_date(transferred)
        for name, value in (("TargetTAT", target_hours(sample)),
                            ("TAT", display_tat(sample))):
            item[name] = ("" if value is None else
                          ("{:.2f}" if name == "TAT" else "{:g}").format(value))
        if target_hours(sample) is not None:
            icons = item.get("after", {}).get("getId", "")
            item.setdefault("after", {})["getId"] = icons.replace(
                translate(core_message("Late Analyses")),
                translate(_(u"Late Sample")))
        return item

    def analysis_filter_link(self, title, keyword, active_keywords):
        label = html_escape(title)
        if not keyword:
            return label
        href = html_escape(self.listing.get_keyword_filter_url(keyword),
                           quote=True)
        active = keyword in active_keywords
        tooltip = (core_message("Remove this analysis from the filter")
                   if active else core_message("Filter samples by this analysis"))
        return (
            u'<a href="{href}" class="analysis-keyword-filter{active}" '
            u'title="{tooltip}" style="{style}">{label}</a>'
        ).format(href=href, active=" active" if active else "",
                 tooltip=html_escape(translate(tooltip), quote=True),
                 style="font-weight:bold" if active else "", label=label)


def get_client_batch_link(batch, client_batch_id):
    url = "{}/analysisrequests".format(api.get_url(batch))
    return get_link(url, value=html_escape(api.safe_unicode(client_batch_id)))


@implementer(IListingViewAdapter)
class BatchesListingViewAdapter(object):
    def __init__(self, listing, context):
        pass

    def before_render(self):
        pass

    def folder_item(self, obj, item, index):
        client_batch_id = item.get("ClientBatchID")
        if is_installed() and client_batch_id:
            item["replace"]["ClientBatchID"] = get_client_batch_link(
                obj, client_batch_id)
        return item
