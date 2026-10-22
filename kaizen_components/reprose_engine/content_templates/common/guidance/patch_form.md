GUIDANCE: the form of a patch

A replacement is one line with no leading or trailing whitespace, holds only printable ASCII plus
the characters the source part already uses, and is never empty. A part the contract marks
allow_unchanged may stay as it is only while its complete unit is substantively rewritten; every
other part must change. A patch that repeats the source text, adds a tab or a line break, or
replaces a source character with an HTML entity is refused before any other check.

  source part: are renamed to
  refused:     are renamed to            (unchanged where change is required)
  refused:     " are now renamed to"     (leading whitespace)
  accepted:    now carry the names
