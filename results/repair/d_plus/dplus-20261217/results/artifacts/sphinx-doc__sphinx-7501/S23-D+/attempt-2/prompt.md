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

## File + function + relationship evidence
### sphinx/application.py
- Evidence ID: `sphinx-doc/sphinx@50d2d289e150cb429de15770bdd48a723de8c45d:sphinx/application.py:Sphinx.__init__`
- Function: `Sphinx.__init__`
- Lines: 137-277
- Signature: `def __init__(self, srcdir`
- Parent class: `Sphinx`
- Module: `sphinx.application`
- Relationships: calls SphinxComponentRegistry; calls abspath; calls setup; calls EventManager; calls deque; calls info; calls Tags; calls pre_init_values
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 13, "dense": null, "graph": 3, "path": null, "symbol": 1, "test": null}
```python
    def __init__(self, srcdir: str, confdir: str, outdir: str, doctreedir: str,
                 buildername: str, confoverrides: Dict = None,
                 status: IO = sys.stdout, warning: IO = sys.stderr,
                 freshenv: bool = False, warningiserror: bool = False, tags: List[str] = None,
                 verbosity: int = 0, parallel: int = 0, keep_going: bool = False) -> None:
        self.phase = BuildPhase.INITIALIZATION
        self.verbosity = verbosity
        self.extensions = {}                    # type: Dict[str, Extension]
        self.builder = None                 
```

### sphinx/builders/changes.py
- Evidence ID: `sphinx-doc/sphinx@50d2d289e150cb429de15770bdd48a723de8c45d:sphinx/builders/changes.py:ChangesBuilder.write`
- Function: `ChangesBuilder.write`
- Lines: 53-149
- Signature: `def write(self, *ignored`
- Parent class: `ChangesBuilder`
- Module: `sphinx.builders.changes`
- Relationships: calls cast; calls get_changesets_for; calls info; calls copy_asset_file; calls get_domain; calls bold; calls isinstance; calls replace
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 18, "dense": null, "graph": 2, "path": null, "symbol": 24, "test": null}
```python
    def write(self, *ignored: Any) -> None:
        version = self.config.version
        domain = cast(ChangeSetDomain, self.env.get_domain('changeset'))
        libchanges = {}     # type: Dict[str, List[Tuple[str, str, int]]]
        apichanges = []     # type: List[Tuple[str, str, int]]
        otherchanges = {}   # type: Dict[Tuple[str, str], List[Tuple[str, str, int]]]

        changesets = domain.get_changesets_for(version)
        if not changesets:
            logger.info(bold(__('no changes in version %s.') % version))
            return
        logger.info(bold(__('writing summary f
```

### sphinx/domains/std.py
- Evidence ID: `sphinx-doc/sphinx@50d2d289e150cb429de15770bdd48a723de8c45d:sphinx/domains/std.py:make_glossary_term`
- Function: `make_glossary_term`
- Lines: 276-316
- Signature: `def make_glossary_term(env`
- Module: `sphinx.domains.std`
- Relationships: calls term; calls astext; calls cast; calls note_object; calls index; calls append; calls get_domain; calls make_id
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 11, "dense": null, "graph": 68, "path": null, "symbol": 3, "test": null}
```python
def make_glossary_term(env: "BuildEnvironment", textnodes: Iterable[Node], index_key: str,
                       source: str, lineno: int, node_id: str = None,
                       document: nodes.document = None) -> nodes.term:
    # get a text-only representation of the term and register it
    # as a cross-reference target
    term = nodes.term('', '', *textnodes)
    term.source = source
    term.line = lineno
    termtext = term.astext()

    if node_id:
        # node_id is given from outside (mainly i18n module), use it forcedly
        term['ids'].append(node_id)
    elif document:

```

### sphinx/builders/html/__init__.py
- Evidence ID: `sphinx-doc/sphinx@50d2d289e150cb429de15770bdd48a723de8c45d:sphinx/builders/html/__init__.py:StandaloneHTMLBuilder.handle_page`
- Function: `StandaloneHTMLBuilder.handle_page`
- Lines: 951-1036
- Signature: `def handle_page(self, pagename`
- Parent class: `StandaloneHTMLBuilder`
- Module: `sphinx.builders.html.__init__`
- Relationships: calls copy; calls get_target_uri; calls add_sidebars; calls update; calls update_page_context; calls emit_firstresult; calls ensuredir; calls rsplit
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 111, "dense": null, "graph": 1, "path": null, "symbol": 2, "test": null}
```python
    def handle_page(self, pagename: str, addctx: Dict, templatename: str = 'page.html',
                    outfilename: str = None, event_arg: Any = None) -> None:
        ctx = self.globalcontext.copy()
        # current_page_name is backwards compatibility
        ctx['pagename'] = ctx['current_page_name'] = pagename
        ctx['encoding'] = self.config.html_output_encoding
        default_baseuri = self.get_target_uri(pagename)
        # in the singlehtml builder, default_baseuri still contains an #anchor
        # part, which relative_uri doesn't really like...
        default_baseuri = 
```

### sphinx/cmd/quickstart.py
- Evidence ID: `sphinx-doc/sphinx@50d2d289e150cb429de15770bdd48a723de8c45d:sphinx/cmd/quickstart.py:ask_user`
- Function: `ask_user`
- Lines: 207-342
- Signature: `def ask_user(d`
- Module: `sphinx.cmd.quickstart`
- Relationships: calls print; calls __; calls do_prompt; calls isfile; calls items; calls issubset; calls bold; calls join
- Why relevant: module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 2, "dense": null, "graph": 19, "path": null, "symbol": null, "test": null}
```python
def ask_user(d: Dict) -> None:
    """Ask the user for quickstart values missing from *d*.

    Values are:

    * path:      root path
    * sep:       separate source and build dirs (bool)
    * dot:       replacement for dot in _templates etc.
    * project:   project name
    * author:    author names
    * version:   version of project
    * release:   release of project
    * language:  document language
    * suffix:    source file suffix
    * master:    master document name
    * extensions:  extensions to use (list)
    * makefile:  make Makefile
    * batchfile: make command file
  
```

### sphinx/domains/c.py
- Evidence ID: `sphinx-doc/sphinx@50d2d289e150cb429de15770bdd48a723de8c45d:sphinx/domains/c.py:CObject.handle_signature`
- Function: `CObject.handle_signature`
- Lines: 3029-3068
- Signature: `def handle_signature(self, sig`
- Parent class: `CObject`
- Module: `sphinx.domains.c`
- Relationships: calls DefinitionParser; calls dict; calls describe_signature; calls parse_definition; calls assert_end; calls add_declaration; calls _add_enumerator_to_parent; calls warning
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 78, "dense": null, "graph": 41, "path": null, "symbol": 8, "test": null}
```python
    def handle_signature(self, sig: str, signode: TextElement) -> ASTDeclaration:
        parentSymbol = self.env.temp_data['c:parent_symbol']  # type: Symbol

        parser = DefinitionParser(sig, location=signode, config=self.env.config)
        try:
            ast = self.parse_definition(parser)
            parser.assert_end()
        except DefinitionError as e:
            logger.warning(e, location=signode)
            # It is easier to assume some phony name than handling the error in
            # the possibly inner declarations.
            name = _make_phony_error_name()
          
```

### sphinx/builders/_epub_base.py
- Evidence ID: `sphinx-doc/sphinx@50d2d289e150cb429de15770bdd48a723de8c45d:sphinx/builders/_epub_base.py:EpubBuilder.build_content`
- Function: `EpubBuilder.build_content`
- Lines: 504-621
- Signature: `def build_content(self, outdir`
- Parent class: `EpubBuilder`
- Module: `sphinx.builders._epub_base`
- Relationships: calls info; calls content_metadata; calls len; calls walk; calls set; calls copy_asset_file; calls warn; calls __
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 31, "dense": null, "graph": 9, "path": null, "symbol": 142, "test": null}
```python
    def build_content(self, outdir: str = None, outname: str = 'content.opf') -> None:
        """Write the metainfo file content.opf It contains bibliographic data,
        a file list and the spine (the reading order).
        """
        if outdir:
            warnings.warn('The arguments of EpubBuilder.build_content() is deprecated.',
                          RemovedInSphinx40Warning, stacklevel=2)
        else:
            outdir = self.outdir

        logger.info(__('writing %s file...'), outname)
        metadata = self.content_metadata()

        # files
        if not outdir.endswith
```

### sphinx/domains/cpp.py
- Evidence ID: `sphinx-doc/sphinx@50d2d289e150cb429de15770bdd48a723de8c45d:sphinx/domains/cpp.py:CPPObject.handle_signature`
- Function: `CPPObject.handle_signature`
- Lines: 6529-6569
- Signature: `def handle_signature(self, sig`
- Parent class: `CPPObject`
- Module: `sphinx.domains.cpp`
- Relationships: calls DefinitionParser; calls dict; calls describe_signature; calls parse_definition; calls assert_end; calls add_declaration; calls _add_enumerator_to_parent; calls warning
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 89, "dense": null, "graph": 38, "path": null, "symbol": 10, "test": null}
```python
    def handle_signature(self, sig: str, signode: desc_signature) -> ASTDeclaration:
        parentSymbol = self.env.temp_data['cpp:parent_symbol']

        parser = DefinitionParser(sig, location=signode, config=self.env.config)
        try:
            ast = self.parse_definition(parser)
            parser.assert_end()
        except DefinitionError as e:
            logger.warning(e, location=signode)
            # It is easier to assume some phony name than handling the error in
            # the possibly inner declarations.
            name = _make_phony_error_name()
            symbol = 
```

### sphinx/builders/__init__.py
- Evidence ID: `sphinx-doc/sphinx@50d2d289e150cb429de15770bdd48a723de8c45d:sphinx/builders/__init__.py:Builder.read`
- Function: `Builder.read`
- Lines: 369-431
- Signature: `def read(self) -> List[str]`
- Parent class: `Builder`
- Module: `sphinx.builders.__init__`
- Relationships: calls info; calls find_files; calls get_outdated_files; calls emit; calls sorted; calls bold; calls update; calls __
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 90, "dense": null, "graph": 50, "path": null, "symbol": 23, "test": null}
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

### sphinx/ext/autosectionlabel.py
- Evidence ID: `sphinx-doc/sphinx@50d2d289e150cb429de15770bdd48a723de8c45d:sphinx/ext/autosectionlabel.py:register_sections_as_label`
- Function: `register_sections_as_label`
- Lines: 35-58
- Signature: `def register_sections_as_label(app`
- Module: `sphinx.ext.autosectionlabel`
- Relationships: calls traverse; calls cast; calls getattr; calls clean_astext; calls astext; calls fully_normalize_name; calls warning; calls get_node_depth
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 61, "dense": null, "graph": 127, "path": null, "symbol": 17, "test": null}
```python
def register_sections_as_label(app: Sphinx, document: Node) -> None:
    labels = app.env.domaindata['std']['labels']
    anonlabels = app.env.domaindata['std']['anonlabels']
    for node in document.traverse(nodes.section):
        if (app.config.autosectionlabel_maxdepth and
                get_node_depth(node) >= app.config.autosectionlabel_maxdepth):
            continue
        labelid = node['ids'][0]
        docname = app.env.docname
        title = cast(nodes.title, node[0])
        ref_name = getattr(title, 'rawsource', title.astext())
        if app.config.autosectionlabel_prefix_doc
```

### sphinx/transforms/i18n.py
- Evidence ID: `sphinx-doc/sphinx@50d2d289e150cb429de15770bdd48a723de8c45d:sphinx/transforms/i18n.py:Locale.apply`
- Function: `Locale.apply`
- Lines: 98-469
- Signature: `def apply(self, **kwargs`
- Parent class: `Locale`
- Module: `sphinx.transforms.i18n`
- Relationships: calls startswith; calls docname_to_domain; calls init_locale; calls extract_messages; calls traverse; calls splitext; calls join; calls gettext
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 204, "dense": null, "graph": 4, "path": null, "symbol": 11, "test": null}
```python
    def apply(self, **kwargs: Any) -> None:
        settings, source = self.document.settings, self.document['source']
        msgstr = ''

        # XXX check if this is reliable
        assert source.startswith(self.env.srcdir)
        docname = path.splitext(relative_path(path.join(self.env.srcdir, 'dummy'),
                                              source))[0]
        textdomain = docname_to_domain(docname, self.config.gettext_compact)

        # fetch translations
        dirs = [path.join(self.env.srcdir, directory)
                for directory in self.config.locale_dirs]
        ca
```

### sphinx/writers/html.py
- Evidence ID: `file:sphinx/writers/html.py:None:None`
- File-level fallback: no function record was parsed
- Module: `sphinx/writers/html.py`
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
Failing tests: FAILED (tests/test_domain_std.py::test_glossary)
Previous patch files: sphinx/domains/std.py
Revise only the source patch and retain the supplied evidence.

## D+ execution budget
Target a complete minimal patch within 480 seconds, before the 480-second soft budget and 600-second hard timeout. Save the best working source patch first. Spend any remaining time on a focused check, then stop. Do not produce a narrative report or temporary files.