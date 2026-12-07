# -*- coding: utf-8 -*-
"""Mining setup-data worksheet importers."""
import math
from collections import defaultdict

from Products.CMFPlone.utils import safe_unicode
from bika.lims import api, logger
from bika.mining.extenders.sampletemplate import IMiningSampleTemplate
from senaite.core.catalog import SETUP_CATALOG
from senaite.core.exportimport.setupdata import WorksheetImporter


TEMPLATE_UPDATE_SHEET = "Import to Sample Templates"


def _as_text(value):
    if value is None:
        return u""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    value = safe_unicode(value)
    if not hasattr(value, "strip"):
        value = safe_unicode(str(value))
    return value.strip()


def _key(value):
    return u" ".join(_as_text(value).split()).lower()


def _records(folder, portal_type):
    query = {
        "portal_type": portal_type,
        "path": {"query": "/".join(folder.getPhysicalPath()), "depth": 1},
    }
    return (brain.getObject() for brain in api.search(query, SETUP_CATALOG))


class Matrix_References(WorksheetImporter):
    """Import the Matrix References sheet using the setup-data conventions.

    Headers occupy row 1, descriptions row 2, examples row 3 and data row 4
    onwards. References are deferred so sheet order does not matter.
    """

    def __call__(self, lsd, workbook, dataset_project, dataset_name):
        # The template update workbook includes a Matrix References lookup tab.
        if TEMPLATE_UPDATE_SHEET in workbook.sheetnames:
            return
        return super(Matrix_References, self).__call__(
            lsd, workbook, dataset_project, dataset_name)

    def value(self, row, *names):
        for name in names:
            if _key(name) in row:
                return _as_text(row[_key(name)])
        return u""

    def Import(self):
        folder = api.get_senaite_setup().matrixreferences
        existing = set(_key(obj.Title())
                       for obj in _records(folder, "MatrixReference"))
        for number, source in enumerate(self.get_rows(3), 4):
            row = {_key(name): value for name, value in source.items()}
            title = self.value(row, "Title", "Matrix Ref", "Matrix Reference")
            if not title:
                continue
            if _key(title) in existing:
                logger.info("Skipping existing Matrix Reference '%s'", title)
                continue
            tat = self.value(row, "Target TAT (h)", "Target TAT", "target_tat")
            target_tat = None
            if tat:
                try:
                    target_tat = float(tat)
                except ValueError:
                    raise ValueError("Matrix References row %s: invalid Target TAT '%s'"
                                     % (number, tat))
                if (target_tat < 0 or math.isnan(target_tat)
                        or math.isinf(target_tat)):
                    raise ValueError("Matrix References row %s: Target TAT must be finite and non-negative"
                                     % number)
            obj = api.create(
                folder, "MatrixReference", title=title,
                description=self.value(row, "Description"),
                target_tat=target_tat,
            )
            for field, portal_type, names in (
                    ("plant_sample_id", "SamplePoint", ("Plant Sample ID", "Sample Point", "plant_sample_id")),
                    ("sample_type", "SampleType", ("Sample Type", "sample_type"))):
                value = self.value(row, *names)
                if value:
                    self.defer(src_obj=obj, src_field=field,
                               dest_catalog=SETUP_CATALOG,
                               dest_query={"portal_type": portal_type,
                                           "title": value})
            obj.reindexObject()
            existing.add(_key(title))
            logger.info("Created Matrix Reference '%s'", title)


class Import_to_Sample_Templates(WorksheetImporter):
    """Update Mining defaults on existing lab-level Sample Templates."""

    def plan_updates(self, worksheet):
        """Validate the entire worksheet and return changes without writing."""
        setup = api.get_senaite_setup()
        templates = defaultdict(list)
        references = defaultdict(list)
        for template in _records(setup.sampletemplates, "SampleTemplate"):
            templates[_key(template.Title())].append(template)
        for matrix in _records(setup.matrixreferences, "MatrixReference"):
            references[_key(matrix.Title())].append(matrix)

        headers = next(worksheet.iter_rows(max_row=1, values_only=True))
        required = ("sample template", "matrix reference")
        headers = [_key(value) for value in headers]
        for name in required + ("target tat (h)",):
            if headers.count(name) > 1 or (name in required and name not in headers):
                raise ValueError("Expected one '%s' column in %s" %
                                 (name, TEMPLATE_UPDATE_SHEET))

        seen = set()
        changes = []
        errors = []
        for number, values in enumerate(
                worksheet.iter_rows(min_row=4, values_only=True), 4):
            row = dict(zip(headers, values))
            title = _as_text(row.get("sample template"))
            matrix_title = _as_text(row.get("matrix reference"))
            target = _as_text(row.get("target tat (h)"))
            if not any((title, matrix_title, target)):
                continue
            key = _key(title)
            if key in seen:
                errors.append("Row %s: duplicate template '%s'" % (number, title))
                continue
            seen.add(key)
            matches = templates.get(key, ())
            matrices = references.get(_key(matrix_title), ())
            if not title or len(matches) != 1:
                errors.append("Row %s: expected one lab Sample Template '%s', found %s"
                              % (number, title, len(matches)))
            if not matrix_title or len(matrices) != 1:
                errors.append("Row %s: expected one Matrix Reference '%s', found %s"
                              % (number, matrix_title, len(matrices)))
            try:
                hours = float(target) if target else None
                if hours is not None and not 0 <= hours < float("inf"):
                    raise ValueError()
            except ValueError:
                errors.append("Row %s: invalid Target TAT '%s'" % (number, target))
                continue
            if title and matrix_title and len(matches) == len(matrices) == 1:
                changes.append((matches[0], matrices[0], hours))

        if errors:
            raise ValueError(u"%s:\n%s" % (TEMPLATE_UPDATE_SHEET, u"\n".join(errors)))
        return changes

    def Import(self):
        field = IMiningSampleTemplate["matrix_reference"]
        plan = self.plan_updates(self.worksheet)
        updated = 0
        blank_targets = 0
        for template, matrix, hours in plan:
            matrix_changed = field.get(template) != matrix
            target_changed = (hours is not None and
                              getattr(template, "target_tat", None) != hours)
            if hours is None:
                blank_targets += 1
            if matrix_changed:
                field.set(template, matrix)
            if target_changed:
                template.target_tat = hours
            if matrix_changed or target_changed:
                template.reindexObject()
                updated += 1
                logger.info("Updated Mining defaults on '%s'", template.Title())
        logger.info(
            "Sample Template import: %s matched, %s updated, %s unchanged, "
            "%s blank Target TAT cells preserved",
            len(plan), updated, len(plan) - updated, blank_targets,
        )
