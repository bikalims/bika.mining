# -*- coding: utf-8 -*-
"""Optional mining integration for senaite.sampleimporter."""
from copy import copy

from archetypes.schemaextender.interfaces import IBrowserLayerAwareExtender
from archetypes.schemaextender.interfaces import ISchemaModifier
from bika.lims import api
from bika.lims.vocabularies import CatalogVocabulary
from bika.mining.config import is_installed
from bika.mining.extenders.analysisrequest import validate_target_tat
from bika.mining.extenders.sampletemplate import get_template_reference
from bika.mining.interfaces import IBikaMiningLayer
from Products.Archetypes.interfaces import IVocabulary
from Products.DataGridField import Column, SelectColumn
from senaite.sampleimporter.content.sampleimport import SampleImport
from senaite.sampleimporter.interfaces import ISampleImport
from zope.component import adapts
from zope.interface import implementer


MINING_COLUMNS = (
    ('Template', 'Sample Template'),
    ('MatrixReference', 'Matrix Reference'),
    ('Shift', 'Shift'),
    ('Classification', 'Classification'),
    ('DrumBatch', 'Drum/Batch'),
    ('SamplingDeviation', 'Sampling Method'),
    ('TargetTAT', 'Target TAT (h)'),
)

HIDDEN_COLUMNS = (
    'PublicationSpecification', 'SampleCondition', 'SampleContainer',
    'Profiles',
)


@implementer(IVocabulary)
class MiningVocabulary(object):
    """Supply lookup choices without adding methods to SampleImport."""

    def __init__(self, portal_type):
        self.portal_type = portal_type

    def getDisplayList(self, instance):
        vocabulary = CatalogVocabulary(instance)
        vocabulary.catalog = 'senaite_catalog_setup'
        return vocabulary(allow_blank=True, portal_type=self.portal_type,
                          is_active=True)


@implementer(ISchemaModifier, IBrowserLayerAwareExtender)
class SampleImportSchemaModifier(object):
    adapts(ISampleImport)
    layer = IBikaMiningLayer

    def __init__(self, context):
        self.context = context

    def fiddle(self, schema):
        # Copy the field and widget before modifying shared importer schema.
        field = schema['SampleData'].copy()
        for name in HIDDEN_COLUMNS:
            column = copy(field.widget.columns[name])
            column.visible = False
            field.widget.columns[name] = column
        columns = list(field.columns)
        position = columns.index('SampleType') + 1
        for name, label in MINING_COLUMNS:
            if name not in columns:
                columns.insert(position, name)
                position += 1
            if name in ('DrumBatch', 'TargetTAT'):
                column = Column(label)
            else:
                portal_type = 'SampleTemplate' if name == 'Template' else name
                column = SelectColumn(label, MiningVocabulary(portal_type))
            field.widget.columns[name] = column
        field.columns = tuple(columns)
        schema['SampleData'] = field
        return schema


def target_hours(row_nr, value):
    error = validate_target_tat(value)
    if error is not True:
        raise ValueError('Row %s: TargetTAT: %s (%s)' %
                         (row_nr, error, value))
    return None if value in (None, '') else float(value)


# Keep the importer implementation available for every other field and site.
_munge_field_value = SampleImport.munge_field_value.im_func
_validate_against_schema = SampleImport.validate_against_schema.im_func
_get_sample_values = SampleImport.get_sample_values.im_func


def get_sample_values(self):
    data = _get_sample_values(self)
    if not is_installed():
        return data
    aliases = {'Sampling Method': 'SamplingDeviation',
               'SamplingMethod': 'SamplingDeviation',
               'Sample Template': 'Template',
               'SampleTemplate': 'Template',
               'Analysis Specification': 'AnalysisSpecification'}
    headers = [aliases.get(name, name) for name in data.get('headers', [])]
    if headers.count('SamplingDeviation') > 1:
        raise ValueError('Use only one Sampling Method column')
    if headers.count('Template') > 1:
        self.error('Use only one Sample Template column')
        return {'headers': headers, 'samples': []}
    if 'headers' in data:
        data['headers'] = headers
    rows = []
    for row_nr, pairs in enumerate(data['samples'], 1):
        row = dict((aliases.get(name, name), value) for name, value in pairs)
        if row.get('Template'):
            try:
                template = resolve_template(self, row_nr, row['Template'])
                apply_template(row, template)
            except ValueError as error:
                self.error(str(error))
                row.pop('Template')
        rows.append(row.items())
    data['samples'] = rows
    return data


def resolve_template(importer, row_nr, value):
    """Resolve one active template available to the importing client."""
    catalog = api.get_tool('senaite_catalog_setup')
    query = dict(portal_type='SampleTemplate', is_active=True)
    client_uid = api.get_uid(importer.aq_parent)
    if api.is_uid(value):
        query['UID'] = value
    else:
        query['title'] = value
    matches = [brain.getObject() for brain in catalog(**query)]
    matches = [obj for obj in matches
               if obj.getClientUID() in ('', client_uid)]
    if len(matches) != 1:
        reason = 'ambiguous' if matches else 'unknown or inactive'
        raise ValueError('Row %s: Sample Template is %s (%s)' %
                         (row_nr, reason, value))
    return matches[0]


def apply_template(row, template):
    """Expand the template into import inputs and retain its reference."""
    row['Template'] = api.get_uid(template)
    references = (
        ('SamplePoint', template.getSamplePoint()),
        ('SampleType', template.getSampleType()),
        ('MatrixReference', get_template_reference(template, 'matrix_reference')),
        ('SamplingDeviation', get_template_reference(template, 'sampling_method')),
    )
    for name, obj in references:
        if obj is not None and not row.get(name):
            row[name] = api.get_uid(obj)
    target = getattr(template, 'target_tat', None)
    if target is not None and not row.get('TargetTAT'):
        row['TargetTAT'] = str(target)
    for service in template.getServices():
        keyword = service.getKeyword()
        if keyword:
            row[keyword] = '1'


def munge_field_value(self, schema, row_nr, fieldname, value):
    if fieldname == 'Template' and is_installed():
        return api.get_uid(resolve_template(self, row_nr, value))
    if fieldname == 'TargetTAT' and is_installed():
        hours = target_hours(row_nr, value)
        # DataGridField scalar cells must remain strings, including zero.
        return '' if hours is None else str(hours)
    return _munge_field_value(self, schema, row_nr, fieldname, value)


def validate_against_schema(self, schema, row_nr, fieldname, value):
    if fieldname == 'Template' and value and is_installed():
        return api.get_uid(resolve_template(self, row_nr, value))
    if fieldname == 'TargetTAT' and is_installed():
        return target_hours(row_nr, value)
    return _validate_against_schema(self, schema, row_nr, fieldname, value)
