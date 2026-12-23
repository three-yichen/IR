```mermaid
flowchart TD
  T[Text.set_antialiased] --> TS[Text._antialiased]
  T --> D[Text.draw]
  D --> GC[GraphicsContextBase.set_antialiased/get_antialiased]
  GC --> RA[RendererAgg.draw_text]
  GC --> RC[RendererCairo.draw_text]
  RC --> FO[cairo.FontOptions.set_antialias]
  RA --> FG[font.draw_glyphs_to_bitmap]
```

该图依据 Base 检索记录、workspace 源码与调用日志整理；仅表示可观察的调用关系，
不表示每条被检索到的候选都必然触发最终修改。
