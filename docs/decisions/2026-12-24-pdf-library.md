# Library for reading PDFs

Date: 2026-12-24. Decided by Claude Code under Likhit's overnight approval. Partner has not replied. Easy to reverse.

## Choice
`pypdf`, moved from a test-only library to a normal one.

## Options considered
- **pypdf (chosen):** permissive BSD licence. Already used by our tests. With the partner's parser changed to use it, all 81 facts in the sample answer key were found on the stated page.
- **PyMuPDF (in pull request 3):** strong text extraction, but AGPL licensed, which puts conditions on anyone who runs or shares the project.

## Limits
Tried only on our simple sample PDFs. If real layouts read badly, revisit.
