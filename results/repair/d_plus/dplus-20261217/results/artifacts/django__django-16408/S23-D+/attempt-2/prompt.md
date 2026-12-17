You are fixing a real bug in the Python repository at the current working directory.

## Issue report
Multi-level FilteredRelation with select_related() may set wrong related object.
Description
	
test case:
# add to known_related_objects.tests.ExistingRelatedInstancesTests
	def test_wrong_select_related(self):
		with self.assertNumQueries(3):
			p = list(PoolStyle.objects.annotate(
				tournament_pool=FilteredRelation('pool__tournament__pool'),
				).select_related('tournament_pool'))
			self.assertEqual(p[0].pool.tournament, p[0].tournament_pool.tournament)
result:
======================================================================
FAIL: test_wrong_select_related (known_related_objects.tests.ExistingRelatedInstancesTests.test_wrong_select_related)
----------------------------------------------------------------------
Traceback (most recent call last):
 File "D:\Work\django\tests\known_related_objects\tests.py", line 171, in test_wrong_select_related
	self.assertEqual(p[0].pool.tournament, p[0].tournament_pool.tournament)
AssertionError: <Tournament: Tournament object (1)> != <PoolStyle: PoolStyle object (1)>
----------------------------------------------------------------------

## File + function + relationship evidence
### django__django-16408/django/db/models/query.py
- Evidence ID: `django/django@ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96:django__django-16408/django/db/models/query.py:prefetch_related_objects`
- Function: `prefetch_related_objects`
- Lines: 2207-2358
- Signature: `def prefetch_related_objects(model_instances, *related_lookups)`
- Module: `django__django-16408.django.db.models.query`
- Relationships: calls set; calls normalize_prefetch_lookups; calls reversed; calls pop; calls split; calls enumerate; calls get_current_prefetch_to; calls get_prefetcher
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 2, "dense": null, "graph": 2, "path": null, "symbol": 7, "test": null}
```python
def prefetch_related_objects(model_instances, *related_lookups):
    """
    Populate prefetched object caches for a list of model instances based on
    the lookups/Prefetch instances given.
    """
    if not model_instances:
        return  # nothing to do

    # We need to be able to dynamically add to the list of prefetch_related
    # lookups that we look up (see below).  So we need some book keeping to
    # ensure we don't do duplicate work.
    done_queries = {}  # dictionary of things like 'foo__bar': [results]

    auto_lookups = set()  # we add to this as we go through.
    followe
```

### django__django-16408/django/db/models/deletion.py
- Evidence ID: `django/django@ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96:django__django-16408/django/db/models/deletion.py:Collector.collect`
- Function: `Collector.collect`
- Lines: 247-401
- Signature: `def collect(`
- Parent class: `Collector`
- Module: `django__django-16408.django.db.models.deletion`
- Relationships: calls can_fast_delete; calls add; calls defaultdict; calls get_candidate_relations_to_delete; calls items; calls append; calls values; calls set
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 4, "dense": null, "graph": 5, "path": null, "symbol": 31, "test": null}
```python
    def collect(
        self,
        objs,
        source=None,
        nullable=False,
        collect_related=True,
        source_attr=None,
        reverse_dependency=False,
        keep_parents=False,
        fail_on_restricted=True,
    ):
        """
        Add 'objs' to the collection of objects to be deleted as well as all
        parent instances.  'objs' must be a homogeneous iterable collection of
        model instances (e.g. a QuerySet).  If 'collect_related' is True,
        related objects will be handled by their respective on_delete handler.

        If the call is the res
```

### django__django-16408/django/test/testcases.py
- Evidence ID: `django/django@ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96:django__django-16408/django/test/testcases.py:TransactionTestCase.assertQuerySetEqual`
- Function: `TransactionTestCase.assertQuerySetEqual`
- Lines: 1161-1175
- Signature: `def assertQuerySetEqual(self, qs, values, transform=None, ordered=True, msg=None)`
- Parent class: `TransactionTestCase`
- Module: `django__django-16408.django.test.testcases`
- Relationships: calls list; calls assertEqual; calls map; calls assertDictEqual; calls hasattr; calls ValueError; calls Counter; calls len
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion; test or API usage shares issue symbols
- Signal ranks: {"bm25": 23, "dense": null, "graph": 57, "path": null, "symbol": 2, "test": 16}
```python
    def assertQuerySetEqual(self, qs, values, transform=None, ordered=True, msg=None):
        values = list(values)
        items = qs
        if transform is not None:
            items = map(transform, items)
        if not ordered:
            return self.assertDictEqual(Counter(items), Counter(values), msg=msg)
        # For example qs.iterator() could be passed as qs, but it does not
        # have 'ordered' attribute.
        if len(values) > 1 and hasattr(qs, "ordered") and not qs.ordered:
            raise ValueError(
                "Trying to compare non-ordered queryset against mor
```

### django__django-16408/django/db/models/sql/compiler.py
- Evidence ID: `django/django@ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96:django__django-16408/django/db/models/sql/compiler.py:SQLCompiler.get_related_selections`
- Function: `SQLCompiler.get_related_selections`
- Lines: 1112-1337
- Signature: `def get_related_selections(`
- Parent class: `SQLCompiler`
- Module: `django__django-16408.django.db.models.sql.compiler`
- Relationships: calls set; calls chain; calls get_meta; calls get_initial_alias; calls isinstance; calls add; calls append; calls setup_joins
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 42, "dense": null, "graph": 10, "path": null, "symbol": 26, "test": null}
```python
    def get_related_selections(
        self,
        select,
        select_mask,
        opts=None,
        root_alias=None,
        cur_depth=1,
        requested=None,
        restricted=None,
    ):
        """
        Fill in the information needed for a select_related query. The current
        depth is measured as the number of connections away from the root model
        (for example, cur_depth=1 means we are looking at models with direct
        connections to the root model).
        """

        def _get_field_choices():
            direct_choices = (f.name for f in opts.fields if 
```

### django__django-16408/django/db/models/sql/query.py
- Evidence ID: `django/django@ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96:django__django-16408/django/db/models/sql/query.py:Query.names_to_path`
- Function: `Query.names_to_path`
- Lines: 1605-1719
- Signature: `def names_to_path(self, names, opts, allow_many=True, fail_on_missing=False)`
- Parent class: `Query`
- Module: `django__django-16408.django.db.models.sql.query`
- Relationships: calls enumerate; calls hasattr; calls get_field; calls get_path_to_parent; calls extend; calls append; calls FieldError; calls sorted
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 9, "dense": null, "graph": 14, "path": null, "symbol": 183, "test": null}
```python
    def names_to_path(self, names, opts, allow_many=True, fail_on_missing=False):
        """
        Walk the list of names and turns them into PathInfo tuples. A single
        name in 'names' can generate multiple PathInfos (m2m, for example).

        'names' is the path of names to travel, 'opts' is the model Options we
        start the name resolving from, 'allow_many' is as for setup_joins().
        If fail_on_missing is set to True, then a name that can't be resolved
        will generate a FieldError.

        Return a list of PathInfo tuples. In addition return the final field
    
```

### django__django-16408/django/test/runner.py
- Evidence ID: `django/django@ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96:django__django-16408/django/test/runner.py:reorder_tests`
- Function: `reorder_tests`
- Lines: 1144-1180
- Signature: `def reorder_tests(tests, classes, reverse=False, shuffler=None)`
- Module: `django__django-16408.django.test.runner`
- Relationships: calls defaultdict; calls zip; calls add; calls list; calls range; calls isinstance; calls from_iterable; calls reorder_test_bin
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 3, "dense": null, "graph": 43, "path": null, "symbol": 192, "test": null}
```python
def reorder_tests(tests, classes, reverse=False, shuffler=None):
    """
    Reorder an iterable of tests, grouping by the given TestCase classes.

    This function also removes any duplicates and reorders so that tests of the
    same type are consecutive.

    The result is returned as an iterator. `classes` is a sequence of types.
    Tests that are instances of `classes[0]` are grouped first, followed by
    instances of `classes[1]`, etc. Tests that are not instances of any of the
    classes are grouped last.

    If `reverse` is True, the tests within each `classes` group are reversed,
```

### django__django-16408/django/db/models/fields/related_descriptors.py
- Evidence ID: `django/django@ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96:django__django-16408/django/db/models/fields/related_descriptors.py:create_forward_many_to_many_manager`
- Function: `create_forward_many_to_many_manager`
- Lines: 978-1506
- Signature: `def create_forward_many_to_many_manager(superclass, rel, reverse)`
- Module: `django__django-16408.django.db.models.fields.related_descriptors`
- Relationships: calls __init__; calls get_field; calls get_foreign_related_value; calls getattr; calls create_forward_many_to_many_manager; calls manager_class; calls create; calls _add_hints
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 127, "dense": null, "graph": 1, "path": null, "symbol": 5, "test": null}
```python
def create_forward_many_to_many_manager(superclass, rel, reverse):
    """
    Create a manager for the either side of a many-to-many relation.

    This manager subclasses another manager, generally the default manager of
    the related model, and adds behaviors specific to many-to-many relations.
    """

    class ManyRelatedManager(superclass, AltersData):
        def __init__(self, instance=None):
            super().__init__()

            self.instance = instance

            if not reverse:
                self.model = rel.model
                self.query_field_name = rel.field.relate
```

### django__django-16408/django/db/models/query.py
- Evidence ID: `django/django@ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96:django__django-16408/django/db/models/query.py:QuerySet._annotate`
- Function: `QuerySet._annotate`
- Lines: 1586-1638
- Signature: `def _annotate(self, args, kwargs, select=True)`
- Parent class: `QuerySet`
- Module: `django__django-16408.django.db.models.query`
- Relationships: calls _validate_values_are_expressions; calls update; calls _chain; calls items; calls set; calls isinstance; calls tuple; calls from_iterable
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 17, "dense": null, "graph": 36, "path": null, "symbol": 18, "test": null}
```python
    def _annotate(self, args, kwargs, select=True):
        self._validate_values_are_expressions(
            args + tuple(kwargs.values()), method_name="annotate"
        )
        annotations = {}
        for arg in args:
            # The default_alias property may raise a TypeError.
            try:
                if arg.default_alias in kwargs:
                    raise ValueError(
                        "The named annotation '%s' conflicts with the "
                        "default name for another annotation." % arg.default_alias
                    )
            except TypeError:
 
```

### django__django-16408/django/test/testcases.py
- Evidence ID: `django/django@ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96:django__django-16408/django/test/testcases.py:SimpleTestCase.assertXMLEqual`
- Function: `SimpleTestCase.assertXMLEqual`
- Lines: 942-963
- Signature: `def assertXMLEqual(self, xml1, xml2, msg=None)`
- Parent class: `SimpleTestCase`
- Module: `django__django-16408.django.test.testcases`
- Relationships: calls compare_xml; calls fail; calls _truncateMessage; calls _formatMessage; calls join; calls safe_repr; calls ndiff; calls splitlines
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 6, "dense": null, "graph": 146, "path": null, "symbol": 34, "test": null}
```python
    def assertXMLEqual(self, xml1, xml2, msg=None):
        """
        Assert that two XML snippets are semantically the same.
        Whitespace in most cases is ignored and attribute ordering is not
        significant. The arguments must be valid XML.
        """
        try:
            result = compare_xml(xml1, xml2)
        except Exception as e:
            standardMsg = "First or second argument is not valid XML\n%s" % e
            self.fail(self._formatMessage(msg, standardMsg))
        else:
            if not result:
                standardMsg = "%s != %s" % (
                  
```

### django__django-16408/django/test/testcases.py
- Evidence ID: `django/django@ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96:django__django-16408/django/test/testcases.py:SimpleTestCase.assertHTMLEqual`
- Function: `SimpleTestCase.assertHTMLEqual`
- Lines: 850-872
- Signature: `def assertHTMLEqual(self, html1, html2, msg=None)`
- Parent class: `SimpleTestCase`
- Module: `django__django-16408.django.test.testcases`
- Relationships: calls assert_and_parse_html; calls _truncateMessage; calls fail; calls join; calls _formatMessage; calls safe_repr; calls ndiff; calls splitlines
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 20, "dense": null, "graph": 160, "path": null, "symbol": 21, "test": null}
```python
    def assertHTMLEqual(self, html1, html2, msg=None):
        """
        Assert that two HTML snippets are semantically the same.
        Whitespace in most cases is ignored, and attribute ordering is not
        significant. The arguments must be valid HTML.
        """
        dom1 = assert_and_parse_html(
            self, html1, msg, "First argument is not valid HTML:"
        )
        dom2 = assert_and_parse_html(
            self, html2, msg, "Second argument is not valid HTML:"
        )

        if dom1 != dom2:
            standardMsg = "%s != %s" % (safe_repr(dom1, True), safe_rep
```

### django__django-16408/django/db/models/fields/related.py
- Evidence ID: `file:django__django-16408/django/db/models/fields/related.py:None:None`
- File-level fallback: no function record was parsed
- Module: `django__django-16408/django/db/models/fields/related.py`
- Why relevant: file-level candidate retained after function reranking
- File reference only; the relevant callable was not retained.

## Task
The current repository is the entire available experiment. Do not inspect parent directories, other runs, hidden test patches, or results from another arm.
Do not inspect installed packages outside this repository, search the machine for Python environments or build artifacts, build the project, or run its test suite.
Use the supplied evidence to identify the target function and its callers/callees.
Keep the change minimal and do not reformat unrelated code. When you are done, stop.
Start with the supplied function evidence and inspect only the nearby call sites needed to resolve uncertainty.
Form the smallest source patch early, then save it before performing optional checks.
Do not repeat repository-wide searches already answered by the evidence, write long explanations, or create temporary examples, logs, or generated artifacts.
Do not modify tests to make them pass and do not leave unrelated files in the worktree.

## Result of your previous attempt (real test run)
Previous patch files: docs/_theme/djangodocs-epub/static/docicons-behindscenes.png, docs/_theme/djangodocs-epub/static/docicons-note.png, docs/_theme/djangodocs-epub/static/docicons-philosophy.png, docs/_theme/djangodocs-epub/static/docicons-warning.png
Revise only the source patch and retain the supplied evidence.

## D+ execution budget
Target a complete minimal patch within 480 seconds, before the 480-second soft budget and 600-second hard timeout. Save the best working source patch first. Spend any remaining time on a focused check, then stop. Do not produce a narrative report or temporary files.