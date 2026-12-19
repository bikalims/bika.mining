# -*- coding: utf-8 -*-
from base64 import b64encode
from collections import OrderedDict
from datetime import datetime, timedelta
from DateTime import DateTime
from bika.lims import api
from bika.lims.api.security import check_permission
from bika.lims.utils import createPdf
from bika.lims.utils.analysis import format_numeric_result
from six.moves.urllib.parse import urlencode
from bika.mining.catalog.process import PROCESS_INDEX
from bika.mining.extenders.samplepoint import get_process_area
from bika.mining.browser.processplot import chart, number
from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from senaite.core.catalog import ANALYSIS_CATALOG, CLIENT_CATALOG
from senaite.core.catalog import SENAITE_CATALOG, SETUP_CATALOG
from senaite.core.permissions import ViewResults


EXCLUDED_STATES = ("retracted", "rejected", "cancelled")


def subset(options, allowed):
    return OrderedDict((k, v) for k, v in options.items() if k in allowed)


def title(obj):
    return api.safe_unicode(api.get_title(obj)) if obj else u""


def reference(sample, name):
    field = sample.Schema().getField(name)
    return title(field.get(sample)) if field else u""


def choices(kind, catalog=SETUP_CATALOG, client="", **query):
    query["portal_type"] = kind
    query.setdefault("sort_on", "sortable_title")
    if catalog == SETUP_CATALOG:
        query["is_active"] = True
    options = OrderedDict()
    for brain in api.search(query, catalog):
        owner = getattr(brain, "getClientUID", "")
        if client and owner and owner != client:
            continue
        options[api.get_uid(brain)] = title(brain)
    return options


def capture_dates(start, end):
    try:
        first, last = [datetime.strptime(d, "%Y-%m-%d") for d in (start, end)]
    except (TypeError, ValueError):
        raise ValueError("Select start and end dates or a batch.")
    if first > last:
        raise ValueError("The end date must be on or after the start date.")
    last += timedelta(hours=23, minutes=59, seconds=59)
    return {"query": (DateTime(first), DateTime(last)), "range": "min:max"}


def limits_for(spec, service):
    if spec:
        for entry in spec.getResultsRange() or []:
            if entry["keyword"] == service.getKeyword():
                return number(entry.get("min")), number(entry.get("max"))
    return None, None


def report_result(analysis):
    """Keep full precision for plotting and specification checks."""
    raw = analysis.getResult()
    if raw in ("", None):
        return None, u""
    value = number(raw)
    display = format_numeric_result(analysis) if value is not None else raw
    return value, api.safe_unicode(display)


def outside(value, low, high):
    return value is not None and (
        (low is not None and value < low) or
        (high is not None and value > high))


class ProcessResults(BrowserView):
    template = ViewPageTemplateFile("templates/processresults.pt")

    preview = ViewPageTemplateFile("templates/processpreview.pt")
    query_form = ViewPageTemplateFile("templates/processquery.pt")

    def __call__(self):
        self.prepare(self.request.form)
        if not self.run and self.request.form.get("options") == "1":
            self.request.response.setHeader("Cache-Control", "no-store")
            return self.query_form()
        if not self.run or self.error:
            return self.template()
        params = dict(client=self.client, batch=self.batch, area=self.area,
                      spec=self.spec, first=self.first, second=self.second,
                      start=self.start, end=self.end)
        params["points:list"] = self.selected
        self.back_url = "?" + urlencode(params, doseq=True)
        params.update(generate="1", pdf="1")
        self.pdf_url = "?" + urlencode(params, doseq=True)
        self.created = DateTime().strftime("%Y-%m-%d %H:%M")
        self.author = api.get_current_user().getUserName()
        self.heading = u" and ".join(self.services[uid] for uid in
                                     (self.first, self.second) if uid)
        self.printing = self.request.form.get("pdf") == "1" and bool(self.rows)
        if not self.printing:
            return self.preview()
        if self.graph:
            # The bundled WeasyPrint does not support inline SVG.
            from cairosvg import svg2png
            png = svg2png(bytestring=self.graph.encode("utf-8"))
            self.graph = ('<img alt="Process results" '
                          'src="data:image/png;base64,%s"/>' %
                          b64encode(png).decode("ascii"))
        pdf = createPdf(self.preview())
        response = self.request.response
        response.setHeader("Content-Type", "application/pdf")
        response.setHeader("Content-Disposition",
                           'attachment; filename="process-results-%s.pdf"'
                           % self.created[:10])
        response.setHeader("Cache-Control", "no-store")
        return pdf

    def prepare(self, form):
        self.error = self.graph = self.summary = u""
        self.rows = []
        self.missing_limits = []
        self.run = "generate" in form
        current = api.get_current_client()
        self.locked = bool(current)
        self.clients = (OrderedDict([(api.get_uid(current), title(current))])
                        if current else choices("Client", CLIENT_CATALOG))
        self.client = (api.get_uid(current) if current
                       else form.get("client", ""))
        batch_filter = {"getClientUID": self.client} if self.client else {}
        self.batches = choices("Batch", SENAITE_CATALOG, **batch_filter)
        self.services = choices("AnalysisService")
        self.batch = form.get("batch", "")
        owner = self.client
        if not owner and self.batch in self.batches:
            batch = api.get_object_by_uid(self.batch)
            owner = api.get_uid(batch.getClient()) if batch.getClient() else ""
        self.specs = choices("AnalysisSpec", client=owner)
        self.areas = choices("ProcessArea", sort_on=PROCESS_INDEX)
        self.area = form.get("area", "")
        self.spec = form.get("spec", "")
        self.first = form.get("first", "")
        self.second = form.get("second", "")
        self.selected = form.get("points", [])
        if not isinstance(self.selected, list):
            self.selected = [self.selected]
        now = DateTime()
        today = now.strftime("%Y-%m-%d")
        last_month = (now - 30).strftime("%Y-%m-%d")
        self.start = form.get("start", last_month if not self.run else "")
        self.end = form.get("end", today if not self.run else "")
        self.load_points(self.selected if self.run else [])
        if self.run:
            try:
                self.generate()
            except ValueError as exc:
                self.error = str(exc)
                self.load_points([])

        if not self.run or self.error:
            self.filter_choices()

    def load_points(self, selected):
        # A preview/download only needs the requested points, in catalog order.
        query = {"UID": selected} if selected else {}
        self.points = choices("SamplePoint", client=self.client,
                              sort_on=PROCESS_INDEX, **query)
        self.groups = {}
        if self.run and not self.error and not self.area:
            return
        for uid in self.points:
            area = get_process_area(api.get_object_by_uid(uid))
            self.groups[uid] = api.get_uid(area) if area else ""

    def filter_choices(self):
        """Narrow each field using the choices above it and capture dates."""
        scope = {}
        if self.client:
            scope["getClientUID"] = self.client
        # A batch replaces the date range. Keep older batches selectable.
        if self.batch not in self.batches:
            self.batch = ""
        if self.batch:
            scope["getBatchUID"] = self.batch
        elif self.start and self.end:
            try:
                scope["getResultCaptureDate"] = capture_dates(
                    self.start, self.end)
            except ValueError:
                pass  # Submission validates the dates.

        catalog = api.get_tool(ANALYSIS_CATALOG)
        # Point UID is indexed but absent from analysis brain metadata.
        # Read the index only for records returned by the permissioned query.
        point_index = catalog._catalog.indexes["getSamplePointUID"]
        available = {}
        for brain in catalog(portal_type="Analysis", **scope):
            if (brain.review_state in EXCLUDED_STATES or
                    brain.getResult in ("", None) or
                    brain.getServiceUID not in self.services):
                continue
            point = point_index.getEntryForObject(brain.getRID(), None)
            if point in self.points:
                available.setdefault(point, set()).add(
                    (brain.getServiceUID, brain.getSampleTypeUID))
        self.narrow_choices(available)

    def narrow_choices(self, available):
        self.areas = subset(self.areas, {self.groups[p] for p in available})
        if self.area not in self.areas:
            self.area = ""
        self.points = subset(self.points, {
            p for p in available
            if not self.area or self.groups[p] == self.area})
        self.selected = [p for p in self.selected if p in self.points]
        pairs = {pair for p in self.selected or self.points
                 for pair in available[p]}
        self.services = subset(self.services, {uid for uid, st in pairs})
        self.narrow_services(pairs)

    def narrow_services(self, pairs):
        services = {uid: api.get_object_by_uid(uid) for uid in self.services}
        keywords = {uid: obj.getKeyword() for uid, obj in services.items()}
        matches = {}
        for uid in self.specs:
            spec = api.get_object_by_uid(uid)
            types = spec.getSampleTypeUID()
            if not isinstance(types, (tuple, list)):
                types = [types] if types else []
            keys = {r["keyword"] for r in spec.getResultsRange() or []}
            valid = {service for service, st in pairs
                     if (not types or st in types)
                     and keywords[service] in keys}
            if valid:
                matches[uid] = valid
        self.specs = subset(self.specs, matches)
        if self.spec in matches:
            self.services = subset(self.services, matches[self.spec])
        else:
            self.spec = ""
        if self.first not in self.services:
            self.first = ""
        self.secondary = OrderedDict()
        if self.first:
            unit = (services[self.first].getUnit() or "").strip()
            self.secondary = subset(self.services, {
                uid for uid in self.services if uid != self.first
                and (services[uid].getUnit() or "").strip() == unit})
        if self.second not in self.secondary:
            self.second = ""

    def generate(self):
        for value, options in [(self.client, self.clients),
                               (self.batch, self.batches),
                               (self.area, self.areas),
                               (self.spec, self.specs)]:
            if value and value not in options:
                raise ValueError("Check the client and report filters.")
        ids = [self.first] + ([self.second] if self.second else [])
        if any(uid not in self.services for uid in ids):
            raise ValueError("Select an analysis service.")
        if self.first == self.second:
            raise ValueError("Choose two different analysis services.")
        chosen = set(self.selected)
        points = [uid for uid in self.points
                  if (not self.area or self.groups[uid] == self.area)
                  and (not chosen or uid in chosen)]
        if not points or chosen.difference(points):
            raise ValueError("Select sample points in this process area.")
        services = [api.get_object_by_uid(uid) for uid in ids]
        units = [api.safe_unicode(s.getUnit() or "").strip() for s in services]
        if len(set(units)) > 1:
            raise ValueError(
                "Choose services with the same unit for the shared axis.")
        query = dict(portal_type="Analysis", getServiceUID=ids,
                     getSamplePointUID=points, sort_on="getResultCaptureDate")
        if self.client:
            query["getClientUID"] = self.client
        if self.batch:
            query["getBatchUID"] = self.batch
            period = self.batches[self.batch]
        else:
            query["getResultCaptureDate"] = capture_dates(self.start, self.end)
            period = self.start + " to " + self.end
        spec = api.get_object_by_uid(self.spec) if self.spec else None
        limits = [limits_for(spec, s) for s in services]
        if spec:
            self.missing_limits = [
                self.services[uid] for uid, pair in zip(ids, limits)
                if pair == (None, None)]
        self.summary = u"  ·  ".join([
            self.clients.get(self.client, u"All clients"), period,
            self.areas.get(self.area, u"All process areas"),
            self.specs.get(self.spec, u"No specification")])
        grouped = {uid: [] for uid in points}
        for brain in api.search(query, ANALYSIS_CATALOG):
            analysis = api.get_object(brain)
            if (api.get_workflow_status_of(analysis) in EXCLUDED_STATES or
                    not check_permission(ViewResults, analysis)):
                continue
            value, display = report_result(analysis)
            if not display:
                continue
            sample = api.get_parent(analysis)
            point = sample.getSamplePoint()
            uid = api.get_uid(point) if point else None
            if uid not in grouped:
                continue
            i = ids.index(analysis.getServiceUID())
            low, high = limits[i]
            date = analysis.getResultCaptureDate()
            grouped[uid].append(dict(
                point=self.points[uid], area=title(get_process_area(point)),
                timestamp=date.timeTime() if date else 0,
                date=date.strftime("%Y-%m-%d %H:%M") if date else "",
                client=title(sample.getClient()),
                batch=title(sample.getBatch()),
                sample=sample.getId(), shift=reference(sample, "Shift"),
                matrix=reference(sample, "MatrixReference"), series=i,
                service=self.services[ids[i]], result=display,
                unit=units[i], low=low, high=high, value=value,
                alert=outside(value, low, high)))
        for rows in grouped.values():
            rows.sort(key=lambda r: (r["timestamp"], r["sample"]))
        if not chosen:
            points = [uid for uid in points if grouped[uid]]
        self.rows = [row for uid in points for row in grouped[uid]]
        if self.rows:
            self.graph = chart([(self.points[p], grouped[p]) for p in points],
                               [self.services[i] for i in ids],
                               units[0], limits,
                               printing=self.request.form.get("pdf") == "1")
