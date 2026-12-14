// Layout of the poster: a 48 x 36 in landscape page with a title band across
// the top and the body in four columns. Quarto passes the document's metadata
// to poster() through typst-show.typ.
//
// The university logo sits at the right of the title band, above the course
// details. Mason's brand guide calls for the reversed (inverse) logo on dark
// backgrounds, and the logo file carries its own clear space.
//
// GMU's Research Poster Printing service prints a single-page PDF exactly as
// submitted, with one side at most 36 in, so the page is set to the final
// print size here. Content stays 1 in inside the edge of the sheet, clear of
// any white border the printer leaves.

#let poster-green = rgb("#006633")
#let poster-gold = rgb("#ffcc33")
#let poster-ink = rgb("#1f1f1f")
#let poster-muted = rgb("#52514e")
#let poster-wash = rgb("#eef5f0")

// A shaded box for a key point or a worked example.
#let poster-box(body) = block(
  width: 100%,
  fill: poster-wash,
  radius: 0.15in,
  inset: (x: 0.35in, y: 0.3in),
  above: 1em,
  below: 1em,
  body,
)

#let poster(
  title: none,
  subtitle: none,
  authors: (),
  emails: (),
  affiliations: (),
  course: none,
  professor: none,
  event: none,
  logo: none,
  logo-height: 2.6in,
  font: ("Avenir Next", "Helvetica Neue", "Arial"),
  fontsize: 29pt,
  width: 48in,
  height: 36in,
  margin: 1in,
  ncols: 4,
  gutter: 0.9in,
  doc,
) = {
  set page(width: width, height: height, margin: margin, numbering: none)
  set text(font: font, size: fontsize, fill: poster-ink, lang: "en", hyphenate: false)
  set par(justify: false, leading: 0.55em, spacing: 0.95em)
  set list(indent: 0.2em, body-indent: 0.45em, spacing: 0.65em,
           marker: text(fill: poster-green)[•])
  set enum(indent: 0.2em, body-indent: 0.45em, spacing: 0.65em)
  show link: set text(fill: poster-green)
  show math.equation: set text(font: ("New Computer Modern Math",))

  show heading: set text(fill: poster-green, weight: "bold")
  show heading.where(level: 1): it => block(width: 100%, above: 1.3em, below: 0.75em, {
    text(size: 1.5em, it.body)
    v(-0.45em)
    line(length: 100%, stroke: 6pt + poster-gold)
  })
  show heading.where(level: 2): it => block(above: 1.05em, below: 0.55em,
    text(size: 1.12em, it.body))

  set figure(gap: 0.5em)
  show figure: set block(above: 1em, below: 1.1em)
  show figure.caption: set text(size: 0.78em, fill: poster-muted)
  show figure.caption: set align(left)
  show figure.caption: set par(leading: 0.45em)

  set table(stroke: none, inset: (x: 0.3em, y: 0.28em))
  show table: set text(size: 0.84em)
  show table.cell.where(y: 0): set text(weight: "bold", fill: poster-green)

  // The title band.
  block(width: 100%, fill: poster-green, radius: 0.25in,
        inset: (x: 0.9in, top: 0.6in, bottom: 0.65in), below: 0.75in, {
    set text(fill: white)
    grid(
      columns: (1fr, auto),
      column-gutter: 1.2in,
      align: (left + horizon, right + horizon),
      {
        set par(leading: 0.3em)
        text(size: 2.75em, weight: "bold", title)
        if subtitle != none {
          linebreak()
          text(size: 1.7em, subtitle)
        }
        v(0.35em)
        text(size: 1.3em, weight: "medium",
             authors.join(", ", last: if authors.len() > 2 { ", and " } else { " and " }))
        linebreak()
        text(size: 1.05em, fill: poster-gold, affiliations.join("; "))
        if emails.len() > 0 {
          linebreak()
          // Pandoc escapes the @ of each address.
          let emails = emails.map(e => e.replace("\\@", "@"))
          text(size: 0.85em, emails.map(e => link("mailto:" + e, text(fill: white, e))).join("   ·   "))
        }
      },
      {
        set par(leading: 0.45em)
        set text(size: 1.05em)
        if logo != none {
          image(logo, height: logo-height)
          v(0.1em)
        }
        if course != none { course; linebreak() }
        if professor != none { professor; linebreak() }
        if event != none { text(fill: poster-gold, event) }
      },
    )
  })

  columns(ncols, gutter: gutter, doc)
}
