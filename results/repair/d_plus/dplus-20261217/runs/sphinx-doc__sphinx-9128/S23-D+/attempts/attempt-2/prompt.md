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

## File + function + relationship evidence
### sphinx/application.py
- Evidence ID: `sphinx-doc/sphinx@dfdc7626b5dd06bff3d326e6efddc492ef00c471:sphinx/application.py:Sphinx.__init__`
- Function: `Sphinx.__init__`
- Lines: 136-276
- Signature: `def __init__(self, srcdir`
- Parent class: `Sphinx`
- Module: `sphinx.application`
- Relationships: calls SphinxComponentRegistry; calls abspath; calls setup; calls EventManager; calls deque; calls info; calls Tags; calls pre_init_values
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 8, "dense": 363, "graph": 2, "path": null, "symbol": 3, "test": null}
```python
    def __init__(self, srcdir: str, confdir: Optional[str], outdir: str, doctreedir: str,
                 buildername: str, confoverrides: Dict = None,
                 status: IO = sys.stdout, warning: IO = sys.stderr,
                 freshenv: bool = False, warningiserror: bool = False, tags: List[str] = None,
                 verbosity: int = 0, parallel: int = 0, keep_going: bool = False) -> None:
        self.phase = BuildPhase.INITIALIZATION
        self.verbosity = verbosity
        self.extensions: Dict[str, Extension] = {}
        self.builder: Builder = None
        self.env: Build
```

### sphinx/ext/autosummary/generate.py
- Evidence ID: `sphinx-doc/sphinx@dfdc7626b5dd06bff3d326e6efddc492ef00c471:sphinx/ext/autosummary/generate.py:generate_autosummary_docs`
- Function: `generate_autosummary_docs`
- Lines: 350-440
- Signature: `def generate_autosummary_docs(sources`
- Module: `sphinx.ext.autosummary.generate`
- Relationships: calls list; calls info; calls AutosummaryRenderer; calls find_autosummary_in_files; calls sorted; calls warn; calls len; calls set
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 2, "dense": 224, "graph": 1, "path": null, "symbol": 8, "test": null}
```python
def generate_autosummary_docs(sources: List[str], output_dir: str = None,
                              suffix: str = '.rst', base_path: str = None,
                              builder: Builder = None, template_dir: str = None,
                              imported_members: bool = False, app: Any = None,
                              overwrite: bool = True, encoding: str = 'utf-8') -> None:
    if builder:
        warnings.warn('builder argument for generate_autosummary_docs() is deprecated.',
                      RemovedInSphinx50Warning, stacklevel=2)

    if template_dir:
        warnin
```

### sphinx/builders/__init__.py
- Evidence ID: `sphinx-doc/sphinx@dfdc7626b5dd06bff3d326e6efddc492ef00c471:sphinx/builders/__init__.py:Builder.build`
- Function: `Builder.build`
- Lines: 296-362
- Signature: `def build(self, docnames`
- Parent class: `Builder`
- Module: `sphinx.builders.__init__`
- Relationships: calls len; calls info; calls check_dependents; calls SerialTasks; calls write; calls finish; calls join; calls pending_warnings
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion; test or API usage shares issue symbols
- Signal ranks: {"bm25": 1, "dense": 219, "graph": 3, "path": null, "symbol": 183, "test": 2}
```python
    def build(self, docnames: Iterable[str], summary: str = None, method: str = 'update') -> None:  # NOQA
        """Main build method.

        First updates the environment, and then calls :meth:`write`.
        """
        if summary:
            logger.info(bold(__('building [%s]: ') % self.name) + summary)

        # while reading, collect all warnings from docutils
        with logging.pending_warnings():
            updated_docnames = set(self.read())

        doccount = len(updated_docnames)
        logger.info(bold(__('looking for now-outdated files... ')), nonl=True)
        for doc
```

### sphinx/builders/html/__init__.py
- Evidence ID: `sphinx-doc/sphinx@dfdc7626b5dd06bff3d326e6efddc492ef00c471:sphinx/builders/html/__init__.py:StandaloneHTMLBuilder.prepare_writing`
- Function: `StandaloneHTMLBuilder.prepare_writing`
- Lines: 425-524
- Signature: `def prepare_writing(self, docnames`
- Parent class: `StandaloneHTMLBuilder`
- Module: `sphinx.builders.html.__init__`
- Relationships: calls HTMLWriter; calls get_default_values; calls bool; calls collect_relations; calls list; calls update; calls IndexBuilder; calls load_indexer
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 7, "dense": 669, "graph": 31, "path": null, "symbol": 24, "test": null}
```python
    def prepare_writing(self, docnames: Set[str]) -> None:
        # create the search indexer
        self.indexer = None
        if self.search:
            from sphinx.search import IndexBuilder
            lang = self.config.html_search_language or self.config.language
            if not lang:
                lang = 'en'
            self.indexer = IndexBuilder(self.env, lang,
                                        self.config.html_search_options,
                                        self.config.html_search_scorer)
            self.load_indexer(docnames)

        self.docwriter = HTMLWr
```

### sphinx/environment/__init__.py
- Evidence ID: `sphinx-doc/sphinx@dfdc7626b5dd06bff3d326e6efddc492ef00c471:sphinx/environment/__init__.py:BuildEnvironment.get_outdated_files`
- Function: `BuildEnvironment.get_outdated_files`
- Lines: 380-435
- Signature: `def get_outdated_files(self, config_changed`
- Parent class: `BuildEnvironment`
- Module: `sphinx.environment.__init__`
- Relationships: calls set; calls join; calls getmtime; calls debug; calls add; calls isfile; calls doc2path; calls utcfromtimestamp
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 11, "dense": 362, "graph": 260, "path": null, "symbol": 26, "test": null}
```python
    def get_outdated_files(self, config_changed: bool) -> Tuple[Set[str], Set[str], Set[str]]:
        """Return (added, changed, removed) sets."""
        # clear all files no longer present
        removed = set(self.all_docs) - self.found_docs

        added: Set[str] = set()
        changed: Set[str] = set()

        if config_changed:
            # config values affect e.g. substitutions
            added = self.found_docs
        else:
            for docname in self.found_docs:
                if docname not in self.all_docs:
                    logger.debug('[build target] added %r', d
```

### sphinx/ext/autosummary/__init__.py
- Evidence ID: `sphinx-doc/sphinx@dfdc7626b5dd06bff3d326e6efddc492ef00c471:sphinx/ext/autosummary/__init__.py:Autosummary.get_items`
- Function: `Autosummary.get_items`
- Lines: 308-386
- Signature: `def get_items(self, names`
- Parent class: `Autosummary`
- Module: `sphinx.ext.autosummary.__init__`
- Relationships: calls get_import_prefixes_from_env; calls startswith; calls StringList; calls create_documenter; calls add_content; calls extract_summary; calls append; calls import_by_name
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 112, "dense": 326, "graph": 5, "path": null, "symbol": 2, "test": null}
```python
    def get_items(self, names: List[str]) -> List[Tuple[str, str, str, str]]:
        """Try to import the given names, and return a list of
        ``[(name, signature, summary_string, real_name), ...]``.
        """
        prefixes = get_import_prefixes_from_env(self.env)

        items: List[Tuple[str, str, str, str]] = []

        max_item_chars = 50

        for name in names:
            display_name = name
            if name.startswith('~'):
                name = name[1:]
                display_name = name.split('.')[-1]

            try:
                real_name, obj, parent, modn
```

### sphinx/builders/_epub_base.py
- Evidence ID: `sphinx-doc/sphinx@dfdc7626b5dd06bff3d326e6efddc492ef00c471:sphinx/builders/_epub_base.py:EpubBuilder.build_content`
- Function: `EpubBuilder.build_content`
- Lines: 500-609
- Signature: `def build_content(self) -> None`
- Parent class: `EpubBuilder`
- Module: `sphinx.builders._epub_base`
- Relationships: calls info; calls content_metadata; calls len; calls walk; calls set; calls copy_asset_file; calls __; calls endswith
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 18, "dense": null, "graph": 10, "path": null, "symbol": 186, "test": null}
```python
    def build_content(self) -> None:
        """Write the metainfo file content.opf It contains bibliographic data,
        a file list and the spine (the reading order).
        """
        logger.info(__('writing content.opf file...'))
        metadata = self.content_metadata()

        # files
        if not self.outdir.endswith(os.sep):
            self.outdir += os.sep
        olen = len(self.outdir)
        self.files: List[str] = []
        self.ignored_files = ['.buildinfo', 'mimetype', 'content.opf',
                              'toc.ncx', 'META-INF/container.xml',
                  
```

### sphinx/builders/singlehtml.py
- Evidence ID: `sphinx-doc/sphinx@dfdc7626b5dd06bff3d326e6efddc492ef00c471:sphinx/builders/singlehtml.py:SingleFileHTMLBuilder.write_additional_files`
- Function: `SingleFileHTMLBuilder.write_additional_files`
- Lines: 176-187
- Signature: `def write_additional_files(self) -> None`
- Parent class: `SingleFileHTMLBuilder`
- Module: `sphinx.builders.singlehtml`
- Relationships: calls progress_message; calls items; calls __; calls info; calls handle_page; calls join
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 6, "dense": null, "graph": 79, "path": null, "symbol": 42, "test": null}
```python
    def write_additional_files(self) -> None:
        # no indices or search pages are supported

        # additional pages from conf.py
        for pagename, template in self.config.html_additional_pages.items():
            logger.info(' ' + pagename, nonl=True)
            self.handle_page(pagename, {}, template)

        if self.config.html_use_opensearch:
            logger.info(' opensearch', nonl=True)
            fn = path.join(self.outdir, '_static', 'opensearch.xml')
            self.handle_page('opensearch', {}, 'opensearch.xml', outfilename=fn)
```

### sphinx/ext/autodoc/__init__.py
- Evidence ID: `sphinx-doc/sphinx@dfdc7626b5dd06bff3d326e6efddc492ef00c471:sphinx/ext/autodoc/__init__.py:RuntimeInstanceAttributeMixin.import_object`
- Function: `RuntimeInstanceAttributeMixin.import_object`
- Lines: 2275-2299
- Signature: `def import_object(self, raiseerror`
- Parent class: `RuntimeInstanceAttributeMixin`
- Module: `sphinx.ext.autodoc.__init__`
- Relationships: calls import_object; calls super; calls warning; calls note_reread; calls mock; calls is_runtime_instance_attribute
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 74, "dense": 142, "graph": 311, "path": null, "symbol": 4, "test": null}
```python
    def import_object(self, raiseerror: bool = False) -> bool:
        """Check the existence of runtime instance attribute when failed to import the
        attribute."""
        try:
            return super().import_object(raiseerror=True)  # type: ignore
        except ImportError as exc:
            try:
                with mock(self.config.autodoc_mock_imports):
                    ret = import_object(self.modname, self.objpath[:-1], 'class',
                                        attrgetter=self.get_attr,  # type: ignore
                                        warningiserror=self.conf
```

### sphinx/builders/__init__.py
- Evidence ID: `sphinx-doc/sphinx@dfdc7626b5dd06bff3d326e6efddc492ef00c471:sphinx/builders/__init__.py:Builder.read`
- Function: `Builder.read`
- Lines: 364-426
- Signature: `def read(self) -> List[str]`
- Parent class: `Builder`
- Module: `sphinx.builders.__init__`
- Relationships: calls info; calls find_files; calls get_outdated_files; calls emit; calls sorted; calls bold; calls update; calls __
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 4, "dense": 218, "graph": 8, "path": null, "symbol": 122, "test": null}
```python
    def read(self) -> List[str]:
        """(Re-)read all files new or changed since last update.

        Store all environment docnames in the canonical format (ie using SEP as
        a separator in place of os.path.sep).
        """
        logger.info(bold(__('updating environment: ')), nonl=True)

        self.env.find_files(self.config, self)
        updated = (self.env.config_status != CONFIG_OK)
        added, changed, removed = self.env.get_outdated_files(updated)

        # allow user intervention as well
        for docs in self.events.emit('env-get-outdated', self.env, added, chan
```

### sphinx/application.py
- Evidence ID: `sphinx-doc/sphinx@dfdc7626b5dd06bff3d326e6efddc492ef00c471:sphinx/application.py:Sphinx._init_i18n`
- Function: `Sphinx._init_i18n`
- Lines: 278-304
- Signature: `def _init_i18n(self) -> None`
- Parent class: `Sphinx`
- Module: `sphinx.application`
- Relationships: calls init; calls info; calls CatalogRepository; calls list; calls bold; calls join; calls is_outdated; calls write_mo
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 26, "dense": 320, "graph": 58, "path": null, "symbol": 82, "test": null}
```python
    def _init_i18n(self) -> None:
        """Load translated strings from the configured localedirs if enabled in
        the configuration.
        """
        if self.config.language is None:
            self.translator, has_translation = locale.init([], None)
        else:
            logger.info(bold(__('loading translations [%s]... ') % self.config.language),
                        nonl=True)

            # compile mo files if sphinx.po file in user locale directories are updated
            repo = CatalogRepository(self.srcdir, self.config.locale_dirs,
                                  
```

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
Failing tests: FAILED (tests/test_domain_py.py::test_canonical_definition_overrides), FAILED (tests/test_domain_py.py::test_canonical_definition_skip), FAILED (tests/test_domain_py.py::test_canonical_duplicated)
Previous patch files: sphinx/domains/python.py
Revise only the source patch and retain the supplied evidence.

## D+ execution budget
Target a complete minimal patch within 480 seconds, before the 480-second soft budget and 600-second hard timeout. Save the best working source patch first. Spend any remaining time on a focused check, then stop. Do not produce a narrative report or temporary files.