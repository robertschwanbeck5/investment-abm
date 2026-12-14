// Passes the document's metadata to poster(), defined in typst-template.typ.
// course, professor, event, and poster-logo are this poster's own fields in the YAML header.
#show: doc => poster(
$if(title)$
  title: [$title$],
$endif$
$if(subtitle)$
  subtitle: [$subtitle$],
$endif$
  authors: ($for(by-author)$[$it.name.literal$],$endfor$),
  emails: ($for(by-author)$$if(it.email)$"$it.email$",$endif$$endfor$),
  affiliations: ($for(by-affiliation)$[$if(it.department)$$it.department$, $endif$$it.name$],$endfor$),
$if(course)$
  course: [$course$],
$endif$
$if(professor)$
  professor: [$professor$],
$endif$
$if(event)$
  event: [$event$],
$endif$
$if(poster-logo)$
  logo: "$poster-logo$",
$endif$
$if(mainfont)$
  font: ("$mainfont$",),
$endif$
$if(fontsize)$
  fontsize: $fontsize$,
$endif$
  doc,
)
