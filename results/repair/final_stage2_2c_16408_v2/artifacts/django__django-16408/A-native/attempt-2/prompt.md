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

## Code search
No external IR candidates are supplied. Use your normal repository search and read tools.

## Result of your previous attempt (real test run)
The automated test suite was run against your patch and did not pass.
Failing tests:
- test_multilevel_reverse_fk_cyclic_select_related (known_related_objects.tests.ExistingRelatedInstancesTests)
- test_multilevel_reverse_fk_select_related (known_related_objects.tests.ExistingRelatedInstancesTests)
- (failures=2)

Failure messages:
- AssertionError: <PoolStyle: PoolStyle object (1)> != <Tournament: Tournament object (1)>
- AssertionError: <Tournament: Tournament object (2)> != <Pool: Pool object (3)>

Relevant traceback frames (repo path:line in function):
- tests/known_related_objects/tests.py:175 in test_multilevel_reverse_fk_cyclic_select_related
- tests/known_related_objects/tests.py:186 in test_multilevel_reverse_fk_select_related

Files your previous attempt changed: docs/_theme/djangodocs-epub/static/docicons-behindscenes.png, docs/_theme/djangodocs-epub/static/docicons-note.png, docs/_theme/djangodocs-epub/static/docicons-philosophy.png, docs/_theme/djangodocs-epub/static/docicons-warning.png, _stubs/asgiref/__init__.py, _stubs/asgiref/local.py, _stubs/asgiref/sync.py, _stubs/sqlparse/__init__.py

## Task
Edit the repository source so the reported bug is fixed. Work only inside this directory.
Treat the current repository as the entire available experiment. Do not inspect parent
directories, other run artifacts, test patches, or results from another arm.
You may read any file in the repository. Do not use the network, do not look for an upstream fix,
and do not run the project test suite (its dependencies are not installed here).
Keep the change minimal and do not reformat unrelated code. When you are done, stop.