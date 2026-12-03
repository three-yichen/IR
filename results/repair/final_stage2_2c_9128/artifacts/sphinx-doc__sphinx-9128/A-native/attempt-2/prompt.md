You are fixing a real bug in the Python repository at the current working directory.

## Issue report
autodoc: duplication warning on documenting aliased object
**Describe the bug**
autodoc: duplication warning on documenting aliased object

**To Reproduce**
```
# example.py
from io import StringIO
```
```
# index.rst
.. autoclass:: example.StringIO
.. autoclass:: io.StringIO
```
```
Removing everything under '_build'...
Running Sphinx v4.0.0+/dfdc7626b
making output directory... done
[autosummary] generating autosummary for: index.rst
building [mo]: targets for 0 po files that are out of date
building [html]: targets for 1 source files that are out of date
updating environment: [new config] 1 added, 0 changed, 0 removed
reading sources... [100%] index
docstring of _io.StringIO:1: WARNING: duplicate object description of _io.StringIO, other instance in index, use :noindex: for one of them
looking for now-outdated files... none found
pickling environment... done
checking consistency... done
preparing documents... done
writing output... [100%] index
generating indices... genindex done
writing additional pages... search done
copying static files... done
copying extra files... done
dumping search index in English (code: en)... done
dumping object inventory... done
build succeeded, 1 warning.

The HTML pages are in _build/html.
```

**Expected behavior**
No warning

**Your project**
N/A

**Screenshots**
N/A

**Environment info**
- OS: Mac
- Python version: 3.9.4
- Sphinx version: HEAD of 4.0.x
- Sphinx extensions: sphinx.ext.autodoc
- Extra tools: No

**Additional context**
No

## Code search
No external IR candidates are supplied. Use your normal repository search and read tools.

## Result of your previous attempt (real test run)
The automated test suite was run against your patch and did not pass.
Failing tests:
- FAILED (tests/test_domain_py.py::test_canonical_definition_skip)
- FAILED (tests/test_domain_py.py::test_canonical_duplicated)

Files your previous attempt changed: sphinx/domains/python.py, tests/roots/test-apidoc-toc/mypackage/main.py, utils/bump_docker.sh, utils/bump_version.py

## Task
Edit the repository source so the reported bug is fixed. Work only inside this directory.
Treat the current repository as the entire available experiment. Do not inspect parent
directories, other run artifacts, test patches, or results from another arm.
You may read any file in the repository. Do not use the network, do not look for an upstream fix,
and do not run the project test suite (its dependencies are not installed here).
Keep the change minimal and do not reformat unrelated code. When you are done, stop.