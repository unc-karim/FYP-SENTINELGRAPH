Leen's additions to the SentinelGraph report: Section 3.2.2 expansion and new Section 5.7.

OPTION 1: preview as its own Overleaf project
  Overleaf > New Project > Upload Project > choose the zip. It compiles as is
  (pdfLaTeX + BibTeX). Numbering matches the full report: Table 3.3,
  Figure 3.3, Section 5.7, Tables 5.9 and 5.10.

OPTION 2: merge into the full report project
  1. Upload part_A_section_3_2_2.tex and part_B_chapter_5.tex to the report project.
  2. In 6_ProposedSolution.tex, after the existing Table 3.2 and before
     \subsection{Protected Resources and Policies}, add:   \input{part_A_section_3_2_2}
  3. At the end of 8_ProgressDescription.tex (after Section 5.6.1), add:
     \input{part_B_chapter_5}
  4. Do NOT copy references.bib: every key already exists in 13_ref.bib.
  No preamble change is needed (tikz arrows.meta/positioning, tabularx,
  booktabs, enumitem and xcolor are already loaded). New text is red via
  \LeenNew; if Review/RedMarkup has its own red macro, redefine \LeenNew to it.
