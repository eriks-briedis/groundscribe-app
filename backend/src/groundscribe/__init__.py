"""groundscribe — write with every claim checked against your sources.

The backend package: storage, the model-client layer, provenance, the job queue
and the HTTP and command-line front doors built over them.
"""

from importlib.metadata import version

#: Read from the installed package's metadata, so ``pyproject.toml`` is the one
#: place the version is written.
__version__ = version("groundscribe")
