You are fixing a real bug in the Python repository at the current working directory.

## Issue report
glossary duplicate term with a different case
**Describe the bug**
```
Warning, treated as error:
doc/glossary.rst:243:duplicate term description of mysql, other instance in glossary
```

**To Reproduce**
Steps to reproduce the behavior:
[.travis.yml#L168](https://github.com/phpmyadmin/phpmyadmin/blob/f7cc383674b7099190771b1db510c62bfbbf89a7/.travis.yml#L168)
```
$ git clone --depth 1 https://github.com/phpmyadmin/phpmyadmin.git
$ cd doc
$ pip install 'Sphinx'
$ make html
```

**Expected behavior**
MySQL != mysql term right ?

**Your project**
https://github.com/phpmyadmin/phpmyadmin/blame/master/doc/glossary.rst#L234


**Environment info**
- OS: Unix
- Python version: 3.6
- Sphinx version: 3.0.0

**Additional context**
Did occur some hours ago, maybe you just released the version

- https://travis-ci.org/github/williamdes/phpmyadmintest/jobs/671352365#L328

## Code search
No external IR candidates are supplied. Use your normal repository search and read tools.

## Result of your previous attempt (real test run)
The automated test suite was run against your patch and did not pass.
Failing tests:
- FAILED (tests/test_domain_std.py::test_glossary)

Files your previous attempt changed: repro_tmp/doctree/environment.pickle, repro_tmp/doctree/index.doctree, repro_tmp/out/.buildinfo, repro_tmp/out/.doctrees/environment.pickle, repro_tmp/out/.doctrees/index.doctree, repro_tmp/out/_sources/index.rst.txt, repro_tmp/out/_static/alabaster.css, repro_tmp/out/_static/basic.css, repro_tmp/out/_static/custom.css, repro_tmp/out/_static/doctools.js, repro_tmp/out/_static/documentation_options.js, repro_tmp/out/_static/file.png, repro_tmp/out/_static/jquery-3.4.1.js, repro_tmp/out/_static/jquery.js, repro_tmp/out/_static/language_data.js, repro_tmp/out/_static/minus.png, repro_tmp/out/_static/plus.png, repro_tmp/out/_static/pygments.css, repro_tmp/out/_static/searchtools.js, repro_tmp/out/_static/underscore-1.3.1.js, repro_tmp/out/_static/underscore.js, repro_tmp/out/genindex.html, repro_tmp/out/index.html, repro_tmp/out/objects.inv, repro_tmp/out/search.html, repro_tmp/out/searchindex.js, repro_tmp/out2/.buildinfo, repro_tmp/out2/_sources/index.rst.txt, repro_tmp/out2/_static/alabaster.css, repro_tmp/out2/_static/basic.css, repro_tmp/out2/_static/custom.css, repro_tmp/out2/_static/doctools.js, repro_tmp/out2/_static/documentation_options.js, repro_tmp/out2/_static/file.png, repro_tmp/out2/_static/jquery-3.4.1.js, repro_tmp/out2/_static/jquery.js, repro_tmp/out2/_static/language_data.js, repro_tmp/out2/_static/minus.png, repro_tmp/out2/_static/plus.png, repro_tmp/out2/_static/pygments.css, repro_tmp/out2/_static/searchtools.js, repro_tmp/out2/_static/underscore-1.3.1.js, repro_tmp/out2/_static/underscore.js, repro_tmp/out2/genindex.html, repro_tmp/out2/index.html, repro_tmp/out2/objects.inv, repro_tmp/out2/search.html, repro_tmp/out2/searchindex.js, repro_tmp/src/conf.py, repro_tmp/src/index.rst

## Task
Edit the repository source so the reported bug is fixed. Work only inside this directory.
You may read any file in the repository. Do not use the network, do not look for an upstream fix,
and do not run the project test suite (its dependencies are not installed here).
Keep the change minimal and do not reformat unrelated code. When you are done, stop.