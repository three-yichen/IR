You are fixing a real bug in the Python repository at the current working directory.

## Issue report
Remove ifequal from the template language.
Description
	
No modern project uses ifequal. No one recommends it. I argue it is taking up valuable bytes in the project. Let's remove it.

## File + function + relationship evidence
### django/core/management/templates.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/core/management/templates.py:TemplateCommand.handle`
- Function: `TemplateCommand.handle`
- Lines: 58-183
- Signature: `def handle(self, app_or_project, name, target=None, **options)`
- Parent class: `TemplateCommand`
- Module: `django.core.management.templates`
- Relationships: calls validate_name; calls tuple; calls join; calls Context; calls handle_template; calls walk; calls abspath; calls handle_extensions
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 3, "dense": null, "graph": 1, "path": null, "symbol": 5, "test": null}
```python
    def handle(self, app_or_project, name, target=None, **options):
        self.app_or_project = app_or_project
        self.a_or_an = 'an' if app_or_project == 'app' else 'a'
        self.paths_to_remove = []
        self.verbosity = options['verbosity']

        self.validate_name(name)

        # if some directory is given, make sure it's nicely expanded
        if target is None:
            top_dir = os.path.join(os.getcwd(), name)
            try:
                os.makedirs(top_dir)
            except FileExistsError:
                raise CommandError("'%s' already exists" % top_dir)

```

### django/templatetags/i18n.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/templatetags/i18n.py:language`
- Function: `language`
- Lines: 537-553
- Signature: `def language(parser, token)`
- Module: `django.templatetags.i18n`
- Relationships: calls split_contents; calls compile_filter; calls parse; calls delete_first_token; calls LanguageNode; calls len; calls TemplateSyntaxError
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 5, "dense": null, "graph": 6, "path": null, "symbol": 29, "test": null}
```python
def language(parser, token):
    """
    Enable the given language just for this block.

    Usage::

        {% language "de" %}
            This is {{ bar }} and {{ boo }}.
        {% endlanguage %}
    """
    bits = token.split_contents()
    if len(bits) != 2:
        raise TemplateSyntaxError("'%s' takes one argument (language)" % bits[0])
    language = parser.compile_filter(bits[1])
    nodelist = parser.parse(('endlanguage',))
    parser.delete_first_token()
    return LanguageNode(nodelist, language)
```

### django/contrib/syndication/views.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/contrib/syndication/views.py:Feed.get_feed`
- Function: `Feed.get_feed`
- Lines: 123-219
- Signature: `def get_feed(self, obj, request)`
- Parent class: `Feed`
- Module: `django.contrib.syndication.views`
- Relationships: calls get_current_site; calls _get_dynamic_attr; calls add_domain; calls feed_type; calls is_secure; calls get_context_data; calls get_default_timezone; calls add_item
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 8, "dense": null, "graph": 24, "path": null, "symbol": 34, "test": null}
```python
    def get_feed(self, obj, request):
        """
        Return a feedgenerator.DefaultFeed object, fully populated, for
        this feed. Raise FeedDoesNotExist for invalid parameters.
        """
        current_site = get_current_site(request)

        link = self._get_dynamic_attr('link', obj)
        link = add_domain(current_site.domain, link, request.is_secure())

        feed = self.feed_type(
            title=self._get_dynamic_attr('title', obj),
            subtitle=self._get_dynamic_attr('subtitle', obj),
            link=link,
            description=self._get_dynamic_attr('desc
```

### django/template/defaulttags.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/template/defaulttags.py:do_ifequal`
- Function: `do_ifequal`
- Lines: 822-836
- Signature: `def do_ifequal(parser, token, negate)`
- Module: `django.template.defaulttags`
- Relationships: calls list; calls parse; calls next_token; calls compile_filter; calls IfEqualNode; calls split_contents; calls len; calls TemplateSyntaxError
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 4, "dense": null, "graph": 2, "path": null, "symbol": 135, "test": null}
```python
def do_ifequal(parser, token, negate):
    bits = list(token.split_contents())
    if len(bits) != 3:
        raise TemplateSyntaxError("%r takes two arguments" % bits[0])
    end_tag = 'end' + bits[0]
    nodelist_true = parser.parse(('else', end_tag))
    token = parser.next_token()
    if token.contents == 'else':
        nodelist_false = parser.parse((end_tag,))
        parser.delete_first_token()
    else:
        nodelist_false = NodeList()
    val1 = parser.compile_filter(bits[1])
    val2 = parser.compile_filter(bits[2])
    return IfEqualNode(val1, val2, nodelist_true, nodelist_false,
```

### django/template/loader_tags.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/template/loader_tags.py:do_extends`
- Function: `do_extends`
- Lines: 255-273
- Signature: `def do_extends(parser, token)`
- Module: `django.template.loader_tags`
- Relationships: calls tag; calls split_contents; calls construct_relative_path; calls compile_filter; calls parse; calls get_nodes_by_type; calls ExtendsNode; calls len
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 7, "dense": null, "graph": 4, "path": null, "symbol": 1019, "test": null}
```python
def do_extends(parser, token):
    """
    Signal that this template extends a parent template.

    This tag may be used in two ways: ``{% extends "base" %}`` (with quotes)
    uses the literal value "base" as the name of the parent template to extend,
    or ``{% extends variable %}`` uses the value of ``variable`` as either the
    name of the parent template to extend (if it evaluates to a string) or as
    the parent template itself (if it evaluates to a Template object).
    """
    bits = token.split_contents()
    if len(bits) != 2:
        raise TemplateSyntaxError("'%s' takes one arg
```

### django/test/testcases.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/test/testcases.py:TestCase.setUpClass`
- Function: `TestCase.setUpClass`
- Lines: 1108-1127
- Signature: `def setUpClass(cls)`
- Parent class: `TestCase`
- Module: `django.test.testcases`
- Relationships: calls setUpClass; calls _enter_atomics; calls _databases_support_transactions; calls _databases_names; calls setUpTestData; calls super; calls _rollback_atomics; calls _remove_databases_failures
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 14, "dense": null, "graph": 763, "path": null, "symbol": 30, "test": null}
```python
    def setUpClass(cls):
        super().setUpClass()
        if not cls._databases_support_transactions():
            return
        cls.cls_atomics = cls._enter_atomics()

        if cls.fixtures:
            for db_name in cls._databases_names(include_mirrors=False):
                try:
                    call_command('loaddata', *cls.fixtures, **{'verbosity': 0, 'database': db_name})
                except Exception:
                    cls._rollback_atomics(cls.cls_atomics)
                    cls._remove_databases_failures()
                    raise
        try:
            cls.setUp
```

### django/db/migrations/state.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/db/migrations/state.py:ProjectState.remove_model`
- Function: `ProjectState.remove_model`
- Lines: 97-103
- Signature: `def remove_model(self, app_label, model_name)`
- Parent class: `ProjectState`
- Module: `django.db.migrations.state`
- Relationships: calls unregister_model; calls clear_cache
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 20, "dense": null, "graph": 3516, "path": null, "symbol": 41, "test": null}
```python
    def remove_model(self, app_label, model_name):
        del self.models[app_label, model_name]
        if 'apps' in self.__dict__:  # hasattr would cache the property
            self.apps.unregister_model(app_label, model_name)
            # Need to do this explicitly since unregister_model() doesn't clear
            # the cache automatically (#24513)
            self.apps.clear_cache()
```

### django/utils/translation/trans_real.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/utils/translation/trans_real.py:get_language_from_request`
- Function: `get_language_from_request`
- Lines: 515-555
- Signature: `def get_language_from_request(request, check_path=False)`
- Module: `django.utils.translation.trans_real`
- Relationships: calls get; calls parse_accept_lang_header; calls get_language_from_path; calls check_for_language; calls get_supported_language_variant; calls get_languages; calls search
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 107, "dense": null, "graph": 67, "path": null, "symbol": 4, "test": null}
```python
def get_language_from_request(request, check_path=False):
    """
    Analyze the request to find what language the user wants the system to
    show. Only languages listed in settings.LANGUAGES are taken into account.
    If the user requests a sublanguage where we have a main language, we send
    out the main language.

    If check_path is True, the URL path prefix will be checked for a language
    code, otherwise this is skipped for backwards compatibility.
    """
    if check_path:
        lang_code = get_language_from_path(request.path_info)
        if lang_code is not None:
         
```

### django/utils/translation/__init__.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/utils/translation/__init__.py:round_away_from_one`
- Function: `round_away_from_one`
- Lines: 338-339
- Signature: `def round_away_from_one(value)`
- Module: `django.utils.translation.__init__`
- Relationships: calls int; calls quantize; calls Decimal
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 19, "dense": null, "graph": 3456, "path": null, "symbol": 47, "test": null}
```python
def round_away_from_one(value):
    return int(Decimal(value - 1).quantize(Decimal('0'), rounding=ROUND_UP)) + 1
```

### django/core/handlers/asgi.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/core/handlers/asgi.py:ASGIHandler.chunk_bytes`
- Function: `ASGIHandler.chunk_bytes`
- Lines: 265-279
- Signature: `def chunk_bytes(cls, data)`
- Parent class: `ASGIHandler`
- Module: `django.core.handlers.asgi`
- Relationships: calls len
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 11, "dense": null, "graph": 409, "path": null, "symbol": 303, "test": null}
```python
    def chunk_bytes(cls, data):
        """
        Chunks some data up so it can be sent in reasonable size messages.
        Yields (chunk, last_chunk) tuples.
        """
        position = 0
        if not data:
            yield data, True
            return
        while position < len(data):
            yield (
                data[position:position + cls.chunk_size],
                (position + cls.chunk_size) >= len(data),
            )
            position += cls.chunk_size
```

### django/templatetags/i18n.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/templatetags/i18n.py:do_get_language_info`
- Function: `do_get_language_info`
- Lines: 213-230
- Signature: `def do_get_language_info(parser, token)`
- Module: `django.templatetags.i18n`
- Relationships: calls tag; calls split_contents; calls GetLanguageInfoNode; calls TemplateSyntaxError; calls compile_filter; calls len
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 27, "dense": null, "graph": 14, "path": null, "symbol": 27, "test": null}
```python
def do_get_language_info(parser, token):
    """
    Store the language information dictionary for the given language code in a
    context variable.

    Usage::

        {% get_language_info for LANGUAGE_CODE as l %}
        {{ l.code }}
        {{ l.name }}
        {{ l.name_translated }}
        {{ l.name_local }}
        {{ l.bidi|yesno:"bi-directional,uni-directional" }}
    """
    args = token.split_contents()
    if len(args) != 5 or args[1] != 'for' or args[3] != 'as':
        raise TemplateSyntaxError("'%s' requires 'for string as variable' (got %r)" % (args[0], args[1:]))
    retur
```

### django/templatetags/i18n.py
- Evidence ID: `django/django@ccb1cfb64e919e163c51995ed99bff3c92d7d006:django/templatetags/i18n.py:do_get_current_language`
- Function: `do_get_current_language`
- Lines: 280-295
- Signature: `def do_get_current_language(parser, token)`
- Module: `django.templatetags.i18n`
- Relationships: calls tag; calls split; calls GetCurrentLanguageNode; calls TemplateSyntaxError; calls len
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 24, "dense": null, "graph": 45, "path": null, "symbol": 25, "test": null}
```python
def do_get_current_language(parser, token):
    """
    Store the current language in the context.

    Usage::

        {% get_current_language as language %}

    This fetches the currently active language and puts its value into the
    ``language`` context variable.
    """
    # token.split_contents() isn't useful here because this tag doesn't accept variable as arguments
    args = token.contents.split()
    if len(args) != 3 or args[1] != 'as':
        raise TemplateSyntaxError("'get_current_language' requires 'as variable' (got %r)" % args)
    return GetCurrentLanguageNode(args[2])
```

### django/db/models/fields/related_descriptors.py
- Evidence ID: `file:django/db/models/fields/related_descriptors.py:None:None`
- File-level fallback: no function record was parsed
- Module: `django/db/models/fields/related_descriptors.py`
- Why relevant: file-level candidate retained after function reranking
- File reference only; the relevant callable was not retained.

## Task
The current repository is the entire available experiment. Do not inspect parent directories, other runs, hidden test patches, or results from another arm.
Do not inspect installed packages outside this repository, search the machine for Python environments or build artifacts, build the project, or run its test suite.
Use the supplied evidence to identify the target function and its callers/callees.
Keep the change minimal and do not reformat unrelated code. When you are done, stop.