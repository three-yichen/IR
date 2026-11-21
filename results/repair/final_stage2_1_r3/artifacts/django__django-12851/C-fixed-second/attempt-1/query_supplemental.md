Remove ifequal from the template language.
Description
	
No modern project uses ifequal. No one recommends it. I argue it is taking up valuable bytes in the project. Let's remove it.
Failure feedback from the failing test run:
Error signals: ImportError, test_if_equal (unittest.loader._FailedTest), (errors=1)
Messages: ImportError: Failed to import test module: test_if_equal | ImportError: cannot import name 'IfEqualNode' from 'django.template.defaulttags' (/repo/django/template/defaulttags.py)
Identifiers in the failure path: loadTestsFromName, ImportError, Failed, import, test, module, test_if_equal, cannot, name, IfEqualNode, from, django, template, defaulttags, repo
Already modified (fix was insufficient): django/template/defaulttags.py, tests/template_tests/syntax_tests/test_autoescape.py, tests/template_tests/syntax_tests/test_resetcycle.py, tests/template_tests/test_nodelist.py, docs/ref/templates/builtins.txt, docs/releases/3.1.txt, django/bin/django-admin.py, django/conf/project_template/manage.py-tpl, docs/_theme/djangodocs-epub/static/docicons-behindscenes.png, docs/_theme/djangodocs-epub/static/docicons-note.png, docs/_theme/djangodocs-epub/static/docicons-philosophy.png, docs/_theme/djangodocs-epub/static/docicons-warning.png, extras/django_bash_completion, tests/admin_scripts/custom_templates/project_template/manage.py-tpl, tests/i18n/sampleproject/manage.py, tests/i18n/sampleproject/update_catalogs.py, tests/runtests.py