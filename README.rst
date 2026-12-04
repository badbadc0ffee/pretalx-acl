pretalx-acl
===========

After installing or updating the plugin, run ``python -m pretalx migrate``.
Each extra team role grants ``event.orga_access_event`` for team events with
the plugin enabled.
The session data role also grants read access to submissions and their comments.
The speaker profile role grants read access to profiles.
The arrival role allows marking speakers arrived.
The team limit filters its members' results across events to accepted and
confirmed proposals and their speakers.

Development
-----------

Use Python 3.14, uv, and just. Run the checks::

    just fmt-check
    just test
    just check-manifest
    uv run --locked --extra=dev python -m build
    uv run --locked --extra=dev python -m twine check dist/*

Write and run a failing test before each behaviour change. Follow SOLID
principles and use Simplified Technical English.

Releases
--------

Before the first release, set up a PyPI trusted publisher for the GitHub
repository, workflow ``publish.yml``, and environment ``pypi``.

Set the version in ``pretalx_acl/__init__.py`` and create a matching tag with
the optional ``v`` prefix. Publish a GitHub release for the tag to start the
PyPI workflow.

License
-------

Copyright 2026 Florian Mösch. Released under the Apache License 2.0.
