// Characterization fixture. Each probe sits in its own paragraph so the
// extracted text maps back to its input line unambiguously.
// R08 is written \<- because a bare <- opens a Typst label and fails to
// compile with `unclosed label`. That is a hard error, not a silent
// transform, so it cannot reach a PDF unnoticed. The content path below
// carries the bare form, since YAML values are not parsed as markup.
#set page(margin: 0.5in, paper: "us-letter")
#set text(font: "New Computer Modern", size: 10pt)

R01 --

R02 ---

R03 ...

R04 "straight double"

R05 'straight single'

R06 don't

R07 ->

R08 \<-

R09 !=

R10 a~b

R11 5~7

R12 1st

R13 profile

R14 workflow

R15 efficient

R16 final

R17 flag --user here

R18 x -- y
