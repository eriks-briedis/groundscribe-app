"""Importing a pack of sources into a project, from a program rather than a person.

A program (a writer's coding assistant) gathers files and records and hands
them over in two steps: a *preview* that says what committing would do to each
item, and a *commit* that does exactly that. Between the two the batch is
staged here, so what is committed is what was previewed and not anything sent
again. Nothing here reads a source's text, calls a model or touches the
article; adding and replacing go through :mod:`groundscribe.sources`, so the
limits, the reading job and the claims that rest on a changed source behave as
they do in the web app.
"""
