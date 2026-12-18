from bika.mining.browser.processresults import ProcessResults
from bika.lims.api.security import check_permission
from bika.reports.browser.reports import ProductivityView
from senaite.core.permissions import ViewResults
from xml.sax.saxutils import quoteattr


class MiningProductivityView(ProductivityView):

    def __call__(self):
        html = super(MiningProductivityView, self).__call__()
        if not check_permission(ViewResults, self.context):
            return html
        # The upstream additional_reports block is commented out.
        anchor = html.find('id="analysis_results_selector"')
        end = html.find("</li>", anchor) if anchor >= 0 else -1
        if end < 0:
            return html
        end += len("</li>")
        url = quoteattr(self.context.absolute_url() + "/@@process-results")
        report = ProcessResults(self.context, self.request)
        report.prepare({})
        link = ('<li><a id="process_results_selector" href=%s>'
                'Process results</a><br/>'
                'Compare analysis results across sample points in process '
                'order.<div class="criteria" id="process_results" '
                'style="display:none">%s</div></li>') % (
                    url, report.query_form())
        return html[:end] + link + html[end:]
