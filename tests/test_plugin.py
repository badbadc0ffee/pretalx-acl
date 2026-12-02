from pretalx.common.plugins import get_all_plugins


def test_pretalx_discovers_plugin():
    assert "pretalx_acl" in {plugin.module for plugin in get_all_plugins()}
