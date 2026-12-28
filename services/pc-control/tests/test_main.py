import socket
from pathlib import Path

import pytest

from pc_control.__main__ import REPO, data_home, serve


def test_a_second_copy_fails_instead_of_sharing_the_port():
    async def app(scope, receive, send): ...

    with socket.socket() as first:
        first.bind(("127.0.0.1", 0))
        first.listen()
        with pytest.raises(SystemExit):
            serve(app, first.getsockname()[1])


def test_the_data_is_in_this_checkout_unless_the_desktop_app_names_another():
    assert data_home({}) == REPO
    assert data_home({"NANO_DATA_HOME": ""}) == REPO
    assert data_home({"NANO_DATA_HOME": "D:/elsewhere"}) == Path("D:/elsewhere")
