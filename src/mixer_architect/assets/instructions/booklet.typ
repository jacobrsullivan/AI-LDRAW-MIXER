// Building-instruction booklet. All content comes from data.json, written by booklet.py.
#let d = json("data.json")
#let ink = rgb("#1B1F23")
#let quiet = rgb("#5B646C")
#let accent = rgb(d.accent)
#let paper = if d.theme == "screen" { rgb("#E4E8EB") } else { white }
#let panel = white
#let rule-color = rgb("#8A949C")
#let footer-mm = 13
#let body-mm = d.page_mm.at(1) - d.margin_mm - footer-mm
#let sub-head-mm = 20
#let sub-inset-mm = 3.5

#set document(title: d.title + " building instructions", author: "AI-LDRAW-MIXER", date: none)
#set text(font: "Source Sans 3", size: 10pt, fill: ink, lang: "en")
#set par(leading: 0.5em)

#let progress(done) = box(width: 100%, height: 2.4mm, {
  place(left + horizon, rect(width: 100%, height: 1.1mm, fill: rgb("#C3CACF"), radius: 0.6mm))
  place(left + horizon, rect(width: calc.max(done, 0.5%) , height: 1.1mm, fill: accent, radius: 0.6mm))
})

#set page(
  width: d.page_mm.at(0) * 1mm,
  height: d.page_mm.at(1) * 1mm,
  margin: (x: d.margin_mm * 1mm, top: d.margin_mm * 1mm, bottom: footer-mm * 1mm),
  fill: paper,
  footer-descent: 3mm,
)

#show heading: it => it.body
#let bookmark(body, level: 1) = heading(level: level, body)
// A bookmark and a heading for screen readers that takes no room on the page.
#let quiet-bookmark(label, level) = place(top + left, bookmark(level: level, hide(text(size: 1pt, label))))

// --- Pieces ---------------------------------------------------------------------------------------------

#let quantity(n) = text(size: 13pt, weight: 600)[#n#sym.times]

#let swatch(hex) = box(width: 4.2mm, height: 4.2mm, fill: rgb(hex), stroke: 0.4pt + ink, radius: 0.6mm, baseline: 20%)

#let length-badge(n) = box(
  inset: (x: 1.2mm, y: 0.4mm), radius: 2mm, stroke: 0.7pt + ink, fill: white,
  text(size: 8.5pt, weight: 600)[#n],
)

#let part-cell(lot) = box(inset: (right: 3mm, bottom: 1mm), stack(
  dir: ttb,
  spacing: 1mm,
  image(lot.image, width: lot.width_mm * 1mm, alt: lot.alt),
  box({
    quantity(lot.quantity)
    if lot.length_studs != none { h(1.5mm); length-badge(lot.length_studs) }
  }),
))

#let parts-box(lots, width) = box(
  width: width, inset: 2.5mm, radius: 1.5mm, fill: panel, stroke: 0.8pt + rule-color,
  grid(
    columns: lots.map(_ => auto), align: bottom, column-gutter: 1mm,
    ..lots.map(part-cell),
  ),
)

// Our own sign: a brick between two arrows that go round it.
#let turn-over-icon(size: 13mm) = box(width: size, height: size, {
  let s = size
  place(circle(radius: s / 2, fill: white, stroke: 1.2pt + accent))
  place(dx: s * 0.33, dy: s * 0.42, rect(width: s * 0.34, height: s * 0.17, fill: accent, stroke: none))
  let arrow = {
    place(curve(
      stroke: (paint: accent, thickness: 1.6pt, cap: "round"),
      curve.move((s * 0.2, s * 0.44)),
      curve.cubic((s * 0.22, s * 0.16), (s * 0.66, s * 0.1), (s * 0.77, s * 0.32)),
    ))
    place(polygon(fill: accent, stroke: none, (s * 0.67, s * 0.34), (s * 0.87, s * 0.28), (s * 0.81, s * 0.47)))
  }
  place(arrow)
  place(rotate(180deg, origin: center, box(width: s, height: s, arrow)))
})

#let step-body(item, width) = {
  let height = item.height_mm * 1mm
  block(width: width, height: 100%, {
    quiet-bookmark(item.label, 3)
    grid(
      columns: (auto, 1fr), column-gutter: 4mm,
      if item.lots.len() > 0 { parts-box(item.lots, auto) }
      else if item.attach != none {
        box(inset: 2.5mm, radius: 1.5mm, fill: panel, stroke: 1.6pt + accent, stack(
          dir: ttb, spacing: 1mm,
          image(item.attach.image, height: 24mm, alt: item.attach.alt),
          quantity(1),
        ))
      },
      align(right, if item.turn_over { turn-over-icon() }),
    )
    v(1.5mm)
    text(size: 25pt, weight: 400, number-type: "lining")[#item.number]
    v(1fr)
    align(center, image(item.image, width: item.width_mm * 1mm, height: height, alt: item.alt))
  })
}

#let column-layout(items, height) = {
  if items.at(0).layout == "one_up" {
    block(height: height, width: 100%, step-body(items.at(0), 100%))
  } else {
    let half = d.gap_mm * 0.5mm
    grid(
      columns: (1fr, half, half, 1fr), rows: height,
      step-body(items.at(0), 100%), none,
      ..if items.len() > 1 { (grid.vline(stroke: 0.5pt + rule-color), none, step-body(items.at(1), 100%)) },
    )
  }
}

#let step-page(p) = page(footer: grid(
  columns: (if p.stage == none { 12mm } else { 28mm }, 1fr), align: horizon,
  text(size: 9pt, fill: quiet)[#box(width: 10mm, context counter(page).display())#p.stage],
  progress(p.progress * 100%),
), {
  if p.new_stage { quiet-bookmark(p.stage, 2) }
  if p.sub == none {
    column-layout(p.items, body-mm * 1mm)
  } else {
    block(width: 100%, height: body-mm * 1mm, stroke: 1.6pt + accent, radius: 2.5mm, inset: sub-inset-mm * 1mm, spacing: 0pt, {
      set block(spacing: 0pt)
      if p.sub.first {
        quiet-bookmark(p.sub.title, 3)
      }
      grid(
        columns: (auto, auto, 1fr), column-gutter: 5mm, align: horizon,
        image(p.sub.image, height: sub-head-mm * 1mm, alt: p.sub.alt),
        if p.sub.repeat > 1 { text(size: 22pt, weight: 600)[#p.sub.repeat#sym.times] },
        align(right, text(size: 11pt, fill: quiet)[#p.sub.title]),
      )
      column-layout(p.items, (body-mm - 2 * sub-inset-mm - sub-head-mm) * 1mm)
    })
  }
})

#let parts-table(rows, columns: 3) = grid(
  columns: (1fr,) * columns, column-gutter: 6mm, row-gutter: 2.5mm,
  ..rows.map(r => block(breakable: false, width: 100%, inset: (bottom: 1.5mm), stroke: (bottom: 0.4pt + rule-color), grid(
    columns: (30mm, 1fr), column-gutter: 3mm, align: horizon,
    align(center, image(r.image, width: calc.min(r.width_mm, 30) * 1mm, alt: r.alt)),
    {
      text(size: 13pt, weight: 600)[#r.quantity#sym.times]
      if r.length_studs != none { h(2mm); length-badge(r.length_studs) }
      linebreak()
      text(size: 9pt)[#r.name]
      linebreak()
      swatch(r.color_hex); h(1.2mm); text(size: 9pt)[#r.color_name]
      linebreak()
      text(size: 8pt, fill: quiet)[#r.numbers]
      if r.owned_note != none { linebreak(); text(size: 8pt, weight: 600)[#r.owned_note] }
    },
  ))),
)

#let plain-footer = context text(size: 9pt, fill: quiet)[#counter(page).display()]

// --- Booklet --------------------------------------------------------------------------------------------

#page(footer: none, {
  bookmark[#text(size: 30pt, weight: 600)[#d.title]]
  v(-4mm)
  text(size: 13pt, fill: quiet)[Building instructions #sym.dot.c #d.total_parts pieces #sym.dot.c #d.step_count steps]
  v(1fr)
  align(center, image(d.cover.image, width: d.cover.width_mm * 1mm, height: d.cover.height_mm * 1mm, alt: d.cover.alt))
  v(1fr)
  text(size: 10pt)[Digitally checked. Not physically built.]
})

#page(footer: plain-footer, {
  bookmark[#text(size: 20pt, weight: 600)[Before you start]]
  v(4mm)
  grid(columns: (1fr, 1fr), column-gutter: 12mm,
    {
      text(size: 12pt, weight: 600)[How to build]
      v(1mm)
      set text(size: 11pt)
      list(spacing: 2.6mm, ..d.how_to)
      v(3mm)
      grid(columns: (auto, 1fr), column-gutter: 4mm, align: horizon, turn-over-icon(), [Turn the model over. The next picture shows it upside down.])
    },
    {
      let color-table(items, sz: 10.5pt, gap: 2mm) = grid(
        columns: (auto, 1fr, auto), column-gutter: 2.5mm, row-gutter: gap, align: horizon,
        ..items.map(c => (swatch(c.hex), text(size: sz)[#c.name], text(size: sz, weight: 600)[#c.quantity])).flatten(),
      )
      text(size: 12pt, weight: 600)[What you need]
      v(1mm)
      text(size: 11pt)[#d.total_parts pieces in #d.lot_count kinds. The full list with pictures is at the back.]
      v(3mm)
      if d.colors.len() <= 12 {
        color-table(d.colors)
      } else {
        let mid = calc.ceil(d.colors.len() / 2)
        grid(
          columns: (1fr, 1fr), column-gutter: 6mm,
          color-table(d.colors.slice(0, mid), sz: 9.5pt, gap: 1.7mm),
          color-table(d.colors.slice(mid), sz: 9.5pt, gap: 1.7mm),
        )
      }
      v(3mm)
      text(size: 9.5pt, fill: quiet)[#d.color_note]
    },
  )
})

#for p in d.pages { step-page(p) }

#page(footer: plain-footer, {
  bookmark[#text(size: 20pt, weight: 600)[Finished model]]
  v(1fr)
  align(center, image(d.cover.image, width: d.cover.width_mm * 1mm, height: d.cover.height_mm * 1mm, alt: d.cover.alt))
  v(1fr)
})

#set page(footer: plain-footer)
#bookmark[#text(size: 20pt, weight: 600)[Parts list]]
#h(4mm)
#text(size: 11pt, fill: quiet)[#d.total_parts pieces, #d.lot_count kinds]
#v(3mm)
#parts-table(d.parts)

#pagebreak()
#bookmark[#text(size: 20pt, weight: 600)[About this booklet]]
#v(3mm)
#block(width: 75%, {
  set text(size: 10.5pt)
  set par(spacing: 3mm)
  for line in d.about { par(line) }
})
