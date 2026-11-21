You are fixing a real bug in the Python repository at the current working directory.

## Issue report
Remove ifequal from the template language.
Description
	
No modern project uses ifequal. No one recommends it. I argue it is taking up valuable bytes in the project. Let's remove it.

## Code search
No external IR candidates are supplied. Use your normal repository search and read tools.

## Result of your previous attempt (real test run)
The automated test suite was run against your patch and did not pass.
Failing tests:
- test_if_equal (unittest.loader._FailedTest)
- (errors=1)

Failure messages:
- ImportError: Failed to import test module: test_if_equal
- ImportError: cannot import name 'IfEqualNode' from 'django.template.defaulttags' (/repo/django/template/defaulttags.py)

Relevant traceback frames (repo path:line in function):
- /usr/local/lib/python3.10/unittest/loader.py:154 in loadTestsFromName
- tests/template_tests/syntax_tests/test_if_equal.py:2 in <module>

Files your previous attempt changed: django/template/defaulttags.py, docs/ref/templates/builtins.txt, docs/releases/3.1.txt, tests/template_tests/syntax_tests/test_autoescape.py, tests/template_tests/syntax_tests/test_resetcycle.py, tests/template_tests/test_nodelist.py, django/bin/django-admin.py, django/conf/project_template/manage.py-tpl, docs/_theme/djangodocs-epub/static/docicons-behindscenes.png, docs/_theme/djangodocs-epub/static/docicons-note.png, docs/_theme/djangodocs-epub/static/docicons-philosophy.png, docs/_theme/djangodocs-epub/static/docicons-warning.png, extras/django_bash_completion, tests/admin_scripts/custom_templates/project_template/manage.py-tpl, tests/i18n/sampleproject/manage.py, tests/i18n/sampleproject/update_catalogs.py, tests/runtests.py

## Task
Edit the repository source so the reported bug is fixed. Work only inside this directory.
You may read any file in the repository. Do not use the network, do not look for an upstream fix,
and do not run the project test suite (its dependencies are not installed here).
Keep the change minimal and do not reformat unrelated code. When you are done, stop.