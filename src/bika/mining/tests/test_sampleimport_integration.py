# -*- coding: utf-8 -*-
"""Verify mining registrations against the configured Plone fixture."""
import unittest

import Products.DataGridField
import senaite.sampleimporter
from bika.lims import api
from bika.lims.interfaces import IClient
from bika.mining.catalog.matrixreference import MATRIX_REFERENCE_SORT_INDEX
from bika.mining.interfaces import IBikaMiningLayer
from bika.mining.testing import BikaMiningLayer
from plone.app.testing import IntegrationTesting, TEST_USER_ID, applyProfile, setRoles
from plone.testing import z2
from senaite.core.catalog import SAMPLE_CATALOG
from senaite.sampleimporter.content.sampleimport import SampleImport, SampleData
from senaite.sampleimporter.interfaces import ISenaiteSampleImporterLayer
from zope.component import queryMultiAdapter
from zope.interface import alsoProvides, noLongerProvides
from zope.lifecycleevent import modified


class SampleImportLayer(BikaMiningLayer):

    def setUpZope(self, app, configurationContext):
        self.loadZCML(package=Products.DataGridField)
        self.loadZCML(package=senaite.sampleimporter)
        super(SampleImportLayer, self).setUpZope(app, configurationContext)
        z2.installProduct(app, senaite.sampleimporter.PRODUCT_NAME)

    def setUpPloneSite(self, portal):
        from zope.component import getGlobalSiteManager
        from zope.component.hooks import setSite
        portal.getSiteManager().__bases__ = (getGlobalSiteManager(),)
        setSite(portal)
        applyProfile(portal, 'senaite.sampleimporter:default')
        super(SampleImportLayer, self).setUpPloneSite(portal)


SAMPLE_IMPORT_TESTING = IntegrationTesting(
    bases=(SampleImportLayer(),), name='SampleImportLayer:IntegrationTesting')


class TestSampleImportIntegration(unittest.TestCase):
    layer = SAMPLE_IMPORT_TESTING

    def test_template_rows_create_samples_with_defaults_and_overrides(self):
        portal = self.layer['portal']
        request = self.layer['request']
        setRoles(portal, TEST_USER_ID, ['Manager'])
        alsoProvides(request, IBikaMiningLayer)
        setup = api.get_senaite_setup()
        client = api.create(portal.clients, 'Client', title=u'Mining',
                            ClientID='MINING')
        contact = api.create(client, 'Contact', Firstname='Sample',
                             Lastname='Contact')
        sampletype = api.create(setup.sampletypes, 'SampleType', title=u'Ore',
                                Prefix='ORE')
        service = api.create(portal.bika_setup.bika_analysisservices,
                             'AnalysisService', title='Assay', Keyword='ASY')
        point = api.create(setup.samplepoints, 'SamplePoint', title=u'Mill')
        templates = []
        for name, reference in ((u'SM-01', u'SM-06.4'),
                                (u'SM-03', u'sm-06.2')):
            template = api.create(setup.sampletemplates, 'SampleTemplate',
                                  title=name)
            matrix = api.create(setup.matrixreferences, 'MatrixReference',
                                title=reference)
            template.matrix_reference = [api.get_uid(matrix)]
            template.setSampleType(sampletype)
            template.setSamplePoint(point)
            template.setServices([{'uid': api.get_uid(service)}])
            template.target_tat = 8
            templates.append(template)
        sampleimport = api.create(client, 'SampleImport')
        sampleimport.setContact(api.get_uid(contact))
        sampleimport.setOriginalFile(
            'Samples,ClientSampleID,DateSampled,Sample Template,TargetTAT\n'
            'Sample 1,FIRST,2026-12-01,SM-01,\n'
            'Sample 2,SECOND,2026-12-01,SM-03,0\n')
        sampleimport.save_sample_data()
        sampleimport.validate_samples()
        self.assertFalse(sampleimport.getErrors(), sampleimport.getErrors())
        sampleimport.workflow_script_import()
        samples = {sample.getClientSampleID(): sample
                   for sample in client.objectValues('AnalysisRequest')}
        self.assertEqual(set(samples), {'FIRST', 'SECOND'})
        for name, template, target in zip(('FIRST', 'SECOND'), templates, (8, 0)):
            sample = samples[name]
            self.assertEqual(sample.getTemplate(), template)
            self.assertEqual(sample.getSampleType(), sampletype)
            self.assertEqual(sample.getSamplePoint(), point)
            self.assertEqual(sample.Schema()['TargetTAT'].get(sample), target)
            self.assertEqual(len(sample.getAnalyses()), 1)

        matrix = samples['FIRST'].Schema()['MatrixReference'].get(
            samples['FIRST'])
        noLongerProvides(request, IBikaMiningLayer)
        catalog = api.get_tool(SAMPLE_CATALOG)
        first, second = [api.get_uid(samples[name])
                         for name in ('FIRST', 'SECOND')]
        query = {'UID': [first, second], 'sort_on': MATRIX_REFERENCE_SORT_INDEX}
        self.assertEqual([brain.UID for brain in catalog(query)],
                         [second, first])
        query['sort_order'] = 'descending'
        self.assertEqual([brain.UID for brain in catalog(query)],
                         [first, second])
        matrix.title = u'SM-06.1'
        modified(matrix)
        query['sort_order'] = 'ascending'
        self.assertEqual([brain.UID for brain in catalog(query)],
                         [first, second])

    def test_registered_modifier_extends_instance_schema_only(self):
        sampleimport = SampleImport('test-import').__of__(self.layer['portal'])
        field = sampleimport.Schema()['SampleData']
        self.assertIn('TargetTAT', field.columns)
        self.assertIn('SamplingDeviation', field.columns)
        self.assertNotIn('TargetTAT', SampleData.columns)

    def test_registered_validation_wrapper_rejects_negative_hours(self):
        request = self.layer['request']
        alsoProvides(request, IBikaMiningLayer)
        sampleimport = SampleImport('test-import').__of__(self.layer['portal'])
        with self.assertRaises(ValueError):
            sampleimport.munge_field_value({'TargetTAT': object()},
                                          1, 'TargetTAT', '-1')

    def test_template_view_registered_for_mining_request(self):
        request = self.layer['request']
        alsoProvides(request, IBikaMiningLayer)
        client = type('Client', (object,), {})()
        alsoProvides(client, IClient)
        view = queryMultiAdapter((client, request), name='sampleimport_template')
        self.assertIsNotNone(view)

    def test_workbook_upload_view_takes_precedence(self):
        from bika.mining.browser.sampleimport import MiningSampleImportAddView
        request = self.layer['request']
        alsoProvides(request, IBikaMiningLayer, ISenaiteSampleImporterLayer)
        client = type('Client', (object,), {})()
        alsoProvides(client, IClient)
        view = queryMultiAdapter((client, request), name='sampleimport_add')
        self.assertIsInstance(view, MiningSampleImportAddView)
