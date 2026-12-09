# -*- coding: utf-8 -*-
import csv
from datetime import datetime
from datetime import time
from StringIO import StringIO
from zipfile import BadZipfile

from bika.lims import api
from bika.lims.browser import BrowserView
from bika.mining.config import is_installed
from bika.mining.sampleimport import MINING_COLUMNS
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from plone.protect import CheckAuthenticator
from Products.Archetypes.utils import addStatusMessage
from senaite.sampleimporter.browser.sampleimporter import ClientSampleImportAddView


def workbook_csv(upload):
    """Read the Import worksheet using the importer CSV layout."""
    workbook = load_workbook(upload, read_only=True, data_only=True)
    try:
        if 'Import' not in workbook:
            raise ValueError('The workbook needs a worksheet named Import.')
        output = StringIO()
        writer = csv.writer(output)
        for cells in workbook['Import'].iter_rows(values_only=True):
            values = []
            for value in cells:
                if isinstance(value, datetime):
                    value = value.date() if value.time() == time() else value
                if value is None:
                    value = ''
                elif isinstance(value, unicode):
                    value = value.encode('utf-8')
                values.append(value)
            if any(value != '' for value in values):
                writer.writerow(values)
        output.seek(0)
        return output
    finally:
        workbook.close()


class MiningSampleImportAddView(ClientSampleImportAddView):
    """Accept the Import worksheet or a CSV through the usual upload view."""

    def __call__(self):
        form = self.request.form
        upload = form.get('csvfile')
        if not (is_installed() and form.get('submitted') and upload and
                upload.filename.lower().endswith('.xlsx')):
            return super(MiningSampleImportAddView, self).__call__()
        # Check before doing any workbook processing on a submitted form.
        CheckAuthenticator(form)
        try:
            converted = workbook_csv(upload)
        except (BadZipfile, InvalidFileException, KeyError, ValueError) as error:
            addStatusMessage(
                self.request, 'Invalid workbook: %s' % error, 'error')
            return self.template()
        converted.filename = upload.filename[:-5] + '.csv'
        form['csvfile'] = converted
        try:
            return super(MiningSampleImportAddView, self).__call__()
        finally:
            form['csvfile'] = upload
            converted.close()


class SampleImportTemplateView(BrowserView):
    """Download a client-specific CSV template, including mining inputs."""

    def __call__(self):
        output = StringIO()
        writer = csv.writer(output)

        def write_row(values):
            writer.writerow([v.encode('utf-8') if isinstance(v, unicode)
                             else v for v in values])
        write_row(['Header', 'Client name', 'Client ID', 'Contact'])
        write_row(['Header Data', self.context.Title(),
                   self.context.getClientID(), ''])
        write_row([])
        columns = ['ClientSampleID', 'DateSampled', 'SamplePoint', 'SampleType',
                   'SampleContainer'] + [
                       label if name in ('SamplingDeviation', 'Template') else name
                       for name, label in MINING_COLUMNS]
        catalog = api.get_tool('senaite_catalog_setup')
        keywords = sorted(k for k in catalog.uniqueValuesFor('getKeyword')
                          if k and k not in columns)
        write_row(['Samples'] + columns + keywords)
        write_row(['Sample 1'] + [''] * (len(columns) + len(keywords)))
        self.request.response.setHeader('Content-Type', 'text/csv; charset=utf-8')
        self.request.response.setHeader(
            'Content-Disposition',
            'attachment; filename="SampleImportTemplate.csv"')
        return output.getvalue()
