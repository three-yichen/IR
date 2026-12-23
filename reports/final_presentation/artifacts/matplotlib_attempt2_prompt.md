You are fixing a real bug in the Python repository at the current working directory.

## Issue report
[ENH]: Add get/set_antialiased to Text objects
### Problem

Currently, Text objects always retrieve their antialiasing state via the global rcParams["text.antialias"], unlike other artists for which this can be configured on a per-artist basis via `set_antialiased` (and read via `set_antialiased`).

### Proposed solution

Add similar getters/setters on Text objects (also adjusting Annotations accordingly, if needed) and use that info in the drawing stage.

Should be relatively easy to implement, except that the slight fiddling needed with backends requires some understanding of backend code (I think we need to replace the access to `rcParams["text.antialiased"]` by going through the GraphicsContext state).

## File + function + relationship evidence
### lib/matplotlib/backends/backend_cairo.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/backends/backend_cairo.py:RendererCairo.draw_text`
- Function: `RendererCairo.draw_text`
- Lines: 190-214
- Signature: `def draw_text(self, gc, x, y, s, prop, angle, ismath=False, mtext=None)`
- Parent class: `RendererCairo`
- Module: `lib.matplotlib.backends.backend_cairo`
- Relationships: calls _draw_mathtext; calls new_path; calls move_to; calls save; calls select_font_face; calls set_font_size; calls FontOptions; calls set_antialias
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 4, "dense": 3004, "graph": 4, "path": null, "symbol": 5, "test": null}
```python
    def draw_text(self, gc, x, y, s, prop, angle, ismath=False, mtext=None):
        # docstring inherited

        # Note: (x, y) are device/display coords, not user-coords, unlike other
        # draw_* methods
        if ismath:
            self._draw_mathtext(gc, x, y, s, prop, angle)

        else:
            ctx = gc.ctx
            ctx.new_path()
            ctx.move_to(x, y)

            ctx.save()
            ctx.select_font_face(*_cairo_font_args_from_font_prop(prop))
            ctx.set_font_size(self.points_to_pixels(prop.get_size_in_points()))
            opts = cairo.FontOptions
```

### lib/matplotlib/textpath.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/textpath.py:TextPath.__init__`
- Function: `TextPath.__init__`
- Lines: 298-358
- Signature: `def __init__(self, xy, s, size=None, prop=None,`
- Parent class: `TextPath`
- Module: `lib.matplotlib.textpath`
- Relationships: calls _from_any; calls set_size; calls _preprocess_math; calls __init__; calls get_size_in_points; calls Text; calls super; calls get_text_path
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 7, "dense": 513, "graph": 10, "path": null, "symbol": 88, "test": null}
```python
    def __init__(self, xy, s, size=None, prop=None,
                 _interpolation_steps=1, usetex=False):
        r"""
        Create a path from the text. Note that it simply is a path,
        not an artist. You need to use the `.PathPatch` (or other artists)
        to draw this path onto the canvas.

        Parameters
        ----------
        xy : tuple or array of two float values
            Position of the text. For no offset, use ``xy=(0, 0)``.

        s : str
            The text to convert to a path.

        size : float, optional
            Font size in points. Defaults to t
```

### lib/matplotlib/legend.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/legend.py:Legend.__init__`
- Function: `Legend.__init__`
- Lines: 347-673
- Signature: `def __init__(`
- Parent class: `Legend`
- Module: `lib.matplotlib.legend`
- Relationships: calls __init__; calls get_size_in_points; calls val_or_rc; calls zip; calls isinstance; calls set_bbox_to_anchor; calls FancyBboxPatch; calls _set_artist_props
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 33, "dense": 3990, "graph": 8, "path": null, "symbol": 14, "test": null}
```python
    def __init__(
        self, parent, handles, labels,
        *,
        loc=None,
        numpoints=None,      # number of points in the legend line
        markerscale=None,    # relative size of legend markers vs. original
        markerfirst=True,    # left/right ordering of legend marker and label
        reverse=False,       # reverse ordering of legend marker and label
        scatterpoints=None,  # number of scatter points
        scatteryoffsets=None,
        prop=None,           # properties for the legend texts
        fontsize=None,       # keyword to set font size directly
    
```

### lib/matplotlib/backends/_backend_pdf_ps.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/backends/_backend_pdf_ps.py:RendererPDFPSBase.get_text_width_height_descent`
- Function: `RendererPDFPSBase.get_text_width_height_descent`
- Lines: 109-133
- Signature: `def get_text_width_height_descent(self, s, prop, ismath)`
- Parent class: `RendererPDFPSBase`
- Module: `lib.matplotlib.backends._backend_pdf_ps`
- Relationships: calls get_text_width_height_descent; calls parse; calls super; calls _get_font_afm; calls get_str_bbox_and_descent; calls _get_font_ttf; calls set_text; calls get_width_height
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 169, "dense": 573, "graph": 7, "path": null, "symbol": 12, "test": null}
```python
    def get_text_width_height_descent(self, s, prop, ismath):
        # docstring inherited
        if ismath == "TeX":
            return super().get_text_width_height_descent(s, prop, ismath)
        elif ismath:
            parse = self._text2path.mathtext_parser.parse(s, 72, prop)
            return parse.width, parse.height, parse.depth
        elif mpl.rcParams[self._use_afm_rc_name]:
            font = self._get_font_afm(prop)
            l, b, w, h, d = font.get_str_bbox_and_descent(s)
            scale = prop.get_size_in_points() / 1000
            w *= scale
            h *= scale
  
```

### lib/matplotlib/backends/backend_agg.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/backends/backend_agg.py:RendererAgg.get_text_width_height_descent`
- Function: `RendererAgg.get_text_width_height_descent`
- Lines: 221-240
- Signature: `def get_text_width_height_descent(self, s, prop, ismath)`
- Parent class: `RendererAgg`
- Module: `lib.matplotlib.backends.backend_agg`
- Relationships: calls check_in_list; calls _prepare_font; calls set_text; calls get_width_height; calls get_descent; calls get_text_width_height_descent; calls parse; calls get_hinting_flag
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 997, "dense": 142, "graph": 9, "path": null, "symbol": 13, "test": null}
```python
    def get_text_width_height_descent(self, s, prop, ismath):
        # docstring inherited

        _api.check_in_list(["TeX", True, False], ismath=ismath)
        if ismath == "TeX":
            return super().get_text_width_height_descent(s, prop, ismath)

        if ismath:
            ox, oy, width, height, descent, font_image = \
                self.mathtext_parser.parse(s, self.dpi, prop)
            return width, height, descent

        font = self._prepare_font(prop)
        font.set_text(s, 0.0, flags=get_hinting_flag())
        w, h = font.get_width_height()  # width and height of
```

### lib/matplotlib/animation.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/animation.py:Animation.save`
- Function: `Animation.save`
- Lines: 907-1095
- Signature: `def save(self, filename, writer=None, fps=None, dpi=None, codec=None,`
- Parent class: `Animation`
- Module: `lib.matplotlib.animation`
- Relationships: calls isinstance; calls info; calls get; calls _pre_composite_to_white; calls extend; calls dict; calls hasattr; calls writer_cls
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 29, "dense": 2201, "graph": 71, "path": null, "symbol": 104, "test": null}
```python
    def save(self, filename, writer=None, fps=None, dpi=None, codec=None,
             bitrate=None, extra_args=None, metadata=None, extra_anim=None,
             savefig_kwargs=None, *, progress_callback=None):
        """
        Save the animation as a movie file by drawing every frame.

        Parameters
        ----------
        filename : str
            The output filename, e.g., :file:`mymovie.mp4`.

        writer : `MovieWriter` or str, default: :rc:`animation.writer`
            A `MovieWriter` instance to use or a key that identifies a
            class to use, such as 'ffmpeg'.

```

### lib/matplotlib/patches.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/patches.py:Patch.update_from`
- Function: `Patch.update_from`
- Lines: 235-252
- Signature: `def update_from(self, other)`
- Parent class: `Patch`
- Module: `lib.matplotlib.patches`
- Relationships: calls update_from; calls set_linewidth; calls set_transform; calls is_transform_set; calls get_data_transform; calls super
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 6, "dense": 1055, "graph": 48, "path": null, "symbol": 2161, "test": null}
```python
    def update_from(self, other):
        # docstring inherited.
        super().update_from(other)
        # For some properties we don't need or don't want to go through the
        # getters/setters, so we just copy them directly.
        self._edgecolor = other._edgecolor
        self._facecolor = other._facecolor
        self._original_edgecolor = other._original_edgecolor
        self._original_facecolor = other._original_facecolor
        self._fill = other._fill
        self._hatch = other._hatch
        self._hatch_color = other._hatch_color
        self._unscaled_dash_pattern = other
```

### lib/matplotlib/text.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/text.py:Text._preprocess_math`
- Function: `Text._preprocess_math`
- Lines: 1248-1270
- Signature: `def _preprocess_math(self, s)`
- Parent class: `Text`
- Module: `lib.matplotlib.text`
- Relationships: calls get_usetex; calls get_parse_math; calls is_math_text; calls replace
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 14, "dense": 84, "graph": 2488, "path": null, "symbol": 269, "test": null}
```python
    def _preprocess_math(self, s):
        """
        Return the string *s* after mathtext preprocessing, and the kind of
        mathtext support needed.

        - If *self* is configured to use TeX, return *s* unchanged except that
          a single space gets escaped, and the flag "TeX".
        - Otherwise, if *s* is mathtext (has an even number of unescaped dollar
          signs) and ``parse_math`` is not set to False, return *s* and the
          flag True.
        - Otherwise, return *s* with dollar signs unescaped, and the flag
          False.
        """
        if self.get_usete
```

### lib/matplotlib/backend_bases.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/backend_bases.py:GraphicsContextBase.set_antialiased`
- Function: `GraphicsContextBase.set_antialiased`
- Lines: 910-913
- Signature: `def set_antialiased(self, b)`
- Parent class: `GraphicsContextBase`
- Module: `lib.matplotlib.backend_bases`
- Relationships: calls int; calls bool
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 3, "dense": 3226, "graph": 1091, "path": null, "symbol": 42, "test": null}
```python
    def set_antialiased(self, b):
        """Set whether object should be drawn with antialiased rendering."""
        # Use ints to make life easier on extension code trying to read the gc.
        self._antialiased = int(bool(b))
```

### lib/matplotlib/pyplot.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/pyplot.py:_get_backend_mod`
- Function: `_get_backend_mod`
- Lines: 243-254
- Signature: `def _get_backend_mod()`
- Module: `lib.matplotlib.pyplot`
- Relationships: calls switch_backend; calls _get
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 2, "dense": 5153, "graph": 99, "path": null, "symbol": 142, "test": null}
```python
def _get_backend_mod():
    """
    Ensure that a backend is selected and return it.

    This is currently private, but may be made public in the future.
    """
    if _backend_mod is None:
        # Use rcParams._get("backend") to avoid going through the fallback
        # logic (which will (re)import pyplot and then call switch_backend if
        # we need to resolve the auto sentinel)
        switch_backend(rcParams._get("backend"))
    return _backend_mod
```

### lib/matplotlib/__init__.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/__init__.py:RcParams._get`
- Function: `RcParams._get`
- Lines: 690-709
- Signature: `def _get(self, key)`
- Parent class: `RcParams`
- Module: `lib.matplotlib.__init__`
- Relationships: calls __getitem__
- Why relevant: symbol name or call matches the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 5, "dense": 5803, "graph": 157, "path": null, "symbol": 184, "test": null}
```python
    def _get(self, key):
        """
        Directly read data bypassing deprecation, backend and validation
        logic.

        Notes
        -----
        As end user or downstream library you almost always should use
        ``val = rcParams[key]`` and not ``_get()``.

        There are only very few special cases that need direct data access.
        These cases previously used ``dict.__getitem__(rcParams, key, val)``,
        which is now deprecated and replaced by ``rcParams._get(key)``.

        Even though private, we guarantee API stability for ``rcParams._get``,
        i.e. it 
```

### lib/matplotlib/text.py
- Evidence ID: `matplotlib/matplotlib@26224d96066b5c60882296c551f54ca7732c0af0:lib/matplotlib/text.py:Text.set_clip_on`
- Function: `Text.set_clip_on`
- Lines: 565-568
- Signature: `def set_clip_on(self, b)`
- Parent class: `Text`
- Module: `lib.matplotlib.text`
- Relationships: calls set_clip_on; calls _update_clip_properties; calls super
- Why relevant: symbol name or call matches the issue; module/path terms match the issue; reached through invocation or co-location graph expansion
- Signal ranks: {"bm25": 2261, "dense": 15, "graph": 956, "path": null, "symbol": 28, "test": null}
```python
    def set_clip_on(self, b):
        # docstring inherited.
        super().set_clip_on(b)
        self._update_clip_properties()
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
Previous patch files: lib/matplotlib/mpl-data/images/back-symbolic.svg, lib/matplotlib/mpl-data/images/filesave-symbolic.svg, lib/matplotlib/mpl-data/images/forward-symbolic.svg, lib/matplotlib/mpl-data/images/help-symbolic.svg, lib/matplotlib/mpl-data/images/home-symbolic.svg, lib/matplotlib/mpl-data/images/move-symbolic.svg, lib/matplotlib/mpl-data/images/subplots-symbolic.svg, lib/matplotlib/mpl-data/images/zoom_to_rect-symbolic.svg
Revise only the source patch and retain the supplied evidence.

## D+ execution budget
Target a complete minimal patch within 480 seconds, before the 480-second soft budget and 600-second hard timeout. Save the best working source patch first. Spend any remaining time on a focused check, then stop. Do not produce a narrative report or temporary files.