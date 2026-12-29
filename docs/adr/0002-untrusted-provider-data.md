# ADR 0002: Provider data is untrusted input

Status: accepted (2026-11-05)

Job titles, locations and URLs come from third parties and end up in Markdown that may be posted to chat tools. They are treated like user input: control and format characters are removed, length is capped, Markdown metacharacters are escaped, and only plain `https` URLs are rendered (parentheses and angle brackets are percent-encoded so a link cannot terminate early). Parsers use defensive accessors instead of trusting shapes. Unpaired surrogates are neutralised at parse time (replaced in text, escaped in ids, and a URL containing one is dropped), so they cannot make output encoding fail. Characters that stdout's encoding cannot represent (an emoji on cp1252) are printed as backslash escapes. State is still saved before printing, so another write failure (closed pipe, full disk) can lose a report. Config tokens are restricted to a safe character set so they can only select a board, never alter the request path or host. The transport refuses non-HTTPS URLs, applies a timeout and caps the response size.

Trade-off: legitimate titles with Markdown characters show with backslashes in raw Markdown. Rendering is conservative on purpose.
