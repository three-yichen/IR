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

## Retrieved candidate files (ranked, excerpt only; read the full files yourself)
### 1. sphinx/cmd/build.py  (score 0.015873)
~~~python
                         'want to report the issue to the developers.') % tbpath),
                  file=stderr)
            print(__('Please also report this if it was a user error, so '
                     'that a better error message can be provided next time.'),
                  file=stderr)
            print(__('A bug report can be filed in the tracker at '
                     '<https://github.com/sphinx-doc/sphinx/issues>. Thanks!'),
                  file=stderr)


def jobs_argument(value: str) -> int:
    """
    Special type to handle 'auto' flags passed to 'sphinx-build' via -j flag. Can
    be expanded to handle other special scaling requests, such as setting job count
    to cpu_count.
    """
    if value == 'auto':
        return multiprocessing.cpu_count()
    else:
        jobs = int(value)
        if jobs <= 0:
            raise argparse.ArgumentTypeError(__('job number should be a positive number'))
~~~

### 2. sphinx/transforms/i18n.py  (score 0.014643)
~~~python
from docutils.io import StringInput
from docutils.nodes import Element
from docutils.utils import relative_path

from sphinx import addnodes
from sphinx.config import Config
from sphinx.domains.std import make_glossary_term, split_term_classifiers
from sphinx.locale import __, init as init_locale
from sphinx.transforms import SphinxTransform
from sphinx.util import split_index_msg, logging, get_filetype
from sphinx.util.i18n import docname_to_domain
from sphinx.util.nodes import (
    LITERAL_TYPE_NODES, IMAGE_TYPE_NODES, NodeMatcher,
    extract_messages, is_pending_meta, traverse_translatable_index,
)

if False:
    # For type annotation
    from typing import Type  # for python3.5.1
    from sphinx.application import Sphinx


~~~

### 3. doc/conf.py  (score 0.014221)
~~~python
              'sphinx.ext.intersphinx',
              'sphinx.ext.viewcode', 'sphinx.ext.inheritance_diagram']

master_doc = 'contents'
templates_path = ['_templates']
exclude_patterns = ['_build']

project = 'Sphinx'
copyright = '2007-2020, Georg Brandl and the Sphinx team'
version = sphinx.__display_version__
release = version
show_authors = True

html_theme = 'sphinx13'
html_theme_path = ['_themes']
modindex_common_prefix = ['sphinx.']
html_static_path = ['_static']
html_sidebars = {'index': ['indexsidebar.html', 'searchbox.html']}
html_additional_pages = {'index': 'index.html'}
html_use_opensearch = 'http://sphinx-doc.org'

htmlhelp_basename = 'Sphinxdoc'
~~~

### 4. sphinx/application.py  (score 0.012781)
~~~python
from pygments.lexer import Lexer

import sphinx
from sphinx import package_dir, locale
from sphinx.config import Config
from sphinx.deprecation import RemovedInSphinx40Warning
from sphinx.domains import Domain, Index
from sphinx.environment import BuildEnvironment
from sphinx.environment.collectors import EnvironmentCollector
from sphinx.errors import ApplicationError, ConfigError, VersionRequirementError
from sphinx.events import EventManager
from sphinx.extension import Extension
from sphinx.highlighting import lexer_classes, lexers
from sphinx.locale import __
from sphinx.project import Project
from sphinx.registry import SphinxComponentRegistry
from sphinx.roles import XRefRole
from sphinx.theming import Theme
from sphinx.util import docutils
from sphinx.util import logging
from sphinx.util import progress_message
from sphinx.util.build_phase import BuildPhase
~~~

### 5. sphinx/roles.py  (score 0.011813)
~~~python
from typing import Type  # for python3.5.1

from docutils import nodes, utils
from docutils.nodes import Element, Node, TextElement, system_message
from docutils.parsers.rst.states import Inliner

from sphinx import addnodes
from sphinx.deprecation import RemovedInSphinx40Warning
from sphinx.locale import _
from sphinx.util import ws_re
from sphinx.util.docutils import ReferenceRole, SphinxRole
from sphinx.util.nodes import (
    split_explicit_title, process_index_entry, set_role_source_info
)
from sphinx.util.typing import RoleFunction

if False:
    # For type annotation
    from sphinx.application import Sphinx
    from sphinx.environment import BuildEnvironment


~~~

### 6. sphinx/cmd/quickstart.py  (score 0.011768)
~~~python
    if 'version' not in d:
        print()
        print(__('Sphinx has the notion of a "version" and a "release" for the\n'
                 'software. Each version can have multiple releases. For example, for\n'
                 'Python the version is something like 2.5 or 3.0, while the release is\n'
                 'something like 2.5.1 or 3.0a1.  If you don\'t need this dual structure,\n'
                 'just set both to the same value.'))
        d['version'] = do_prompt(__('Project version'), '', allow_empty)
    if 'release' not in d:
        d['release'] = do_prompt(__('Project release'), d['version'], allow_empty)

    if 'language' not in d:
        print()
        print(__('If the documents are to be written in a language other than English,\n'
                 'you can select a language here by its language code. Sphinx will then\n'
                 'translate text that it generates into that language.\n'
                 '\n'
                 'For a list of supported codes, see\n'
                 'https://www.sphinx-doc.org/en/master/usage/configuration.html#confval-language.'))  # NOQA
        d['language'] = do_prompt(__('Project language'), 'en')
        if d['language'] == 'en':
            d['language'] = None
~~~

### 7. sphinx/util/docutils.py  (score 0.011508)
~~~python
from docutils.statemachine import StateMachine, State, StringList
from docutils.utils import Reporter, unescape

from sphinx.errors import SphinxError
from sphinx.util import logging
from sphinx.util.typing import RoleFunction

logger = logging.getLogger(__name__)
report_re = re.compile('^(.+?:(?:\\d+)?): \\((DEBUG|INFO|WARNING|ERROR|SEVERE)/(\\d+)?\\) ')

if False:
    # For type annotation
    from typing import Type  # for python3.5.1
    from sphinx.builders import Builder
    from sphinx.config import Config
    from sphinx.environment import BuildEnvironment


__version_info__ = tuple(LooseVersion(docutils.__version__).version)
additional_nodes = set()  # type: Set[Type[nodes.Element]]


~~~

### 8. sphinx/errors.py  (score 0.01141)
~~~python


class ConfigError(SphinxError):
    """Configuration error."""
    category = 'Configuration error'


class DocumentError(SphinxError):
    """Document error."""
    category = 'Document error'


class ThemeError(SphinxError):
    """Theme error."""
    category = 'Theme error'


class VersionRequirementError(SphinxError):
    """Incompatible Sphinx version error."""
    category = 'Sphinx version error'


~~~

### 9. sphinx/config.py  (score 0.011381)
~~~python


def check_primary_domain(app: "Sphinx", config: Config) -> None:
    primary_domain = config.primary_domain
    if primary_domain and not app.registry.has_domain(primary_domain):
        logger.warning(__('primary_domain %r not found, ignored.'), primary_domain)
        config.primary_domain = None  # type: ignore


def check_master_doc(app: "Sphinx", env: "BuildEnvironment", added: Set[str],
                     changed: Set[str], removed: Set[str]) -> Set[str]:
    """Adjust master_doc to 'contents' to support an old project which does not have
    no master_doc setting.
    """
    if (app.config.master_doc == 'index' and
            'index' not in app.project.docnames and
            'contents' in app.project.docnames):
        logger.warning(__('Since v2.0, Sphinx uses "index" as master_doc by default. '
                          'Please add "master_doc = \'contents\'" to your conf.py.'))
        app.config.master_doc = "contents"  # type: ignore

    return changed
~~~

### 10. tests/test_intl.py  (score 0.011309)
~~~python

@sphinx_intl
@pytest.mark.sphinx('text')
@pytest.mark.test_params(shared_result='test_intl_basic')
def test_text_glossary_term_inconsistencies(app, warning):
    app.build()
    # --- glossary term inconsistencies: regression test for #1090
    result = (app.outdir / 'glossary_terms_inconsistency.txt').read_text()
    expect = ("19. I18N WITH GLOSSARY TERMS INCONSISTENCY"
              "\n******************************************\n"
              "\n1. LINK TO *SOME NEW TERM*.\n")
    assert result == expect

    warnings = getwarning(warning)
    expected_warning_expr = (
        '.*/glossary_terms_inconsistency.txt:\\d+: '
        'WARNING: inconsistent term references in translated message.'
        " original: \\[':term:`Some term`', ':term:`Some other term`'\\],"
        " translated: \\[':term:`SOME NEW TERM`'\\]\n")
    assert_re_search(expected_warning_expr, warnings)


~~~

## Result of your previous attempt (real test run)
The automated test suite was run against your patch and did not pass.
Failing tests:
- FAILED (tests/test_domain_std.py::test_glossary)

Files your previous attempt changed: _scratch/out2/.buildinfo, _scratch/out2/.doctrees/environment.pickle, _scratch/out2/.doctrees/index.doctree, _scratch/out2/_sources/index.rst.txt, _scratch/out2/_static/alabaster.css, _scratch/out2/_static/basic.css, _scratch/out2/_static/custom.css, _scratch/out2/_static/doctools.js, _scratch/out2/_static/documentation_options.js, _scratch/out2/_static/file.png, _scratch/out2/_static/jquery-3.4.1.js, _scratch/out2/_static/jquery.js, _scratch/out2/_static/language_data.js, _scratch/out2/_static/minus.png, _scratch/out2/_static/plus.png, _scratch/out2/_static/pygments.css, _scratch/out2/_static/searchtools.js, _scratch/out2/_static/underscore-1.3.1.js, _scratch/out2/_static/underscore.js, _scratch/out2/genindex.html, _scratch/out2/index.html, _scratch/out2/objects.inv, _scratch/out2/search.html, _scratch/out2/searchindex.js, _scratch/src/_build/.buildinfo, _scratch/src/_build/.doctrees/environment.pickle, _scratch/src/_build/.doctrees/index.doctree, _scratch/src/_build/_sources/index.rst.txt, _scratch/src/_build/_static/alabaster.css, _scratch/src/_build/_static/basic.css, _scratch/src/_build/_static/custom.css, _scratch/src/_build/_static/doctools.js, _scratch/src/_build/_static/documentation_options.js, _scratch/src/_build/_static/file.png, _scratch/src/_build/_static/jquery-3.4.1.js, _scratch/src/_build/_static/jquery.js, _scratch/src/_build/_static/language_data.js, _scratch/src/_build/_static/minus.png, _scratch/src/_build/_static/plus.png, _scratch/src/_build/_static/pygments.css, _scratch/src/_build/_static/searchtools.js, _scratch/src/_build/_static/underscore-1.3.1.js, _scratch/src/_build/_static/underscore.js, _scratch/src/_build/genindex.html, _scratch/src/_build/index.html, _scratch/src/_build/objects.inv, _scratch/src/_build/search.html, _scratch/src/_build/searchindex.js, _scratch/src/conf.py, _scratch/src/index.rst

## Task
Edit the repository source so the reported bug is fixed. Work only inside this directory.
Treat the current repository as the entire available experiment. Do not inspect parent
directories, other run artifacts, test patches, or results from another arm.
You may read any file in the repository. Do not use the network, do not look for an upstream fix,
and do not run the project test suite (its dependencies are not installed here).
Keep the change minimal and do not reformat unrelated code. When you are done, stop.