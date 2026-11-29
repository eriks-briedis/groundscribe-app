"""The protocol surface through which a program adds sources to a project.

A writer's coding assistant speaks the Model Context Protocol (MCP) to the
``/mcp`` endpoint, authenticated by an access key (:mod:`groundscribe.accounts.access_keys`).
The tools are thin: each reads who the key acts for, runs the same domain code
a route would in a transaction of the runtime, and answers with a typed result
or one sentence saying what to change. Nothing here calls a model, drafts or
publishes.
"""
