"""A provider's delivery, from an HDX link to a checked specification.

Design: docs/superpowers/specs/2026-12-08-automatic-processing-design.md. The modules, in the
order a delivery passes through them: ``hdx`` (the link to a verified local file), ``facts``
(what is in the file), ``proposals`` (what the reader proposes and refuses), ``reading`` (the
three put together) and ``specification`` (the provider's answers, checked against the reading).
"""
